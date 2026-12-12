"""Real CLI evals in a private temp directory. No input is sent to any terminal."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import pty
import secrets
import subprocess
import sys
import tempfile
import termios
from threading import Thread
import time

HELPER = Path(__file__).resolve().parents[1] / 'skills/tern-bypane/scripts/companion.py'


def check(ok, what):
    if not ok:
        raise RuntimeError(what)
    print('PASS', what)


@contextmanager
def child(args, env, cwd, **streams):
    with subprocess.Popen(args, cwd=cwd, env=env, **streams) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(4)
                except subprocess.TimeoutExpired:
                    proc.kill()


def ready(proc, predicate):
    for _ in range(50):
        if proc.poll() is not None:
            raise RuntimeError(f'{proc.args[0]} exited early')
        if predicate():
            return
        time.sleep(0.1)
    raise RuntimeError('Startup timed out')


def drain(master):
    # Discard TUI redraws so the PTY buffer cannot fill during slower CI runs.
    try:
        while os.read(master, 65536):
            pass
    except OSError:
        pass  # Linux reports EIO after the last slave closes.


class Fixture:
    def __init__(self, root):
        self.root = root
        self.socket = root / 'daemon.sock'
        # Do not inherit live pane, mux, socket, config or agent variables.
        self.env = dict(PATH=os.environ['PATH'], HOME=str(root), TMPDIR=str(root),
                        LANG='C.UTF-8', SHELL='/bin/sh', TERM='xterm-256color',
                        TERN_CONFIG_DIR=str(root / 'config'), TERN_DAEMON_SOCKET=str(self.socket))

    def call(self, *args, data='', origin=None):
        env = self.env.copy()
        if origin:
            env['TERN_PANE'] = origin
        proc = subprocess.run(args, cwd=self.root, env=env, text=True, input=data,
                              capture_output=True, timeout=30)
        if proc.returncode:
            raise RuntimeError(f'{args[0]} failed: {proc.stderr[:350]}')
        return proc.stdout.strip()

    def bp(self, session, *args, data=''):
        return json.loads(self.call('bypane', '--session', session, '--no-dock', *args, data=data))

    def surfaces(self, session):
        def bp(*args, **kwargs):
            return self.bp(session, *args, **kwargs)

        bp('md', '--id', 'plan', data='# Review\n- [ ] Read\n- [x] Build\n')
        doc = bp('state', 'plan')
        check(doc['kind'] == 'markdown' and [i['checked'] for i in doc['checklist']] == [False, True],
              'Markdown checklist round trip')
        bp('md', '--id', 'plan', data='Updated')
        check(len(bp('list')['surfaces']) == 1 and bp('state', 'plan')['content'] == 'Updated',
              'same ID updates in place')
        (self.root / 'sample.py').write_text('a = 1\nb = 2\nc = 3\n')
        bp('show', 'sample.py:2-3', '--id', 'review')
        file = bp('state', 'review')
        check(file['kind'] == 'file' and (file['highlightStart'], file['highlightEnd']) == (2, 3),
              'file range')
        bp('table', '--id', 'timings', data='variant,ms\nA,42\nB,31\n')
        check(bp('state', 'timings')['rowCount'] == 2, 'CSV table')
        bp('ask', '--id', 'gate', '--prompt', 'Release?', '--option', 'hold',
           '--option', 'release', '--no-wait')
        gate = bp('state', 'gate')
        check(gate['draftSelect'] == 'hold' and gate['answer'] == {'status': 'pending'},
              'highlight is not a submitted answer')
        bp('close', 'plan')
        check({s['id'] for s in bp('list')['surfaces']} == {'review', 'timings', 'gate'}
              and 'error' in bp('state', 'plan'), 'close targets only one tab; absent state is JSON error')

    def standalone(self):
        session = 'eval-' + secrets.token_hex(8)
        master, slave = pty.openpty()
        reader = Thread(target=drain, args=(master,), daemon=True)
        reader.start()
        try:
            termios.tcsetwinsize(slave, (28, 100))
            with child(['bypane', '--session', session, '--no-dock'], self.env, self.root,
                       stdin=slave, stdout=slave, stderr=slave) as proc:
                ready(proc, lambda: any(self.root.glob('bypane-*/*.sock')))
                self.surfaces(session)
        finally:
            os.close(slave)
            reader.join(2)
            os.close(master)

    def tern(self):
        def sessions():
            return json.loads(self.call('tern', 'ls', '--json'))['sessions']

        def open_for(origin, *flags):
            return self.call(sys.executable, HELPER, *flags, origin=origin)

        name = 'eval-' + secrets.token_hex(8)
        with child(['tern', 'daemon', '--socket', str(self.socket)], self.env, self.root) as proc:
            ready(proc, self.socket.is_socket)
            check(not sessions(), 'empty private daemon')
            origin = self.call('tern', 'new', 'session', name, '--', 'sleep', '90')
            try:
                with ThreadPoolExecutor(2) as pool:
                    one, two = pool.map(open_for, [origin, origin])
                tab = sessions()[0]['tabs'][0]
                check(one == two and len(tab['blocks']) == 2 and tab['splits']['Split']['axis'] == 'Row',
                      'two concurrent opens create one right split')
                check(open_for(origin, '--existing') == one, 'existing-only lookup')
                self.surfaces(one)
                other = self.call('tern', 'new', 'tab', name, '--', 'sleep', '90')
                separate = open_for(other, '--direction', 'down')
                check(separate != one and not self.bp(separate, 'list')['surfaces']
                      and self.bp(one, 'state', 'gate')['answer']['status'] == 'pending',
                      'same working directory, separate origin sessions')
                check(sessions()[0]['tabs'][1]['splits']['Split']['axis'] == 'Column', 'down split')
            finally:
                self.call('tern', 'kill', 'session', name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tern', action='store_true', help='exercise a private Tern daemon instead of a PTY')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        test = Fixture(Path(tmp))
        if args.tern:
            test.tern()
        else:
            test.standalone()
