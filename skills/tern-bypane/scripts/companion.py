"""Print a ready Bypane session for the calling Tern block. Diagnostics go to stderr."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time


def run(*args, timeout=5):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{Path(args[0]).name} {args[1]} failed: {result.stderr.strip()[:240]}")
    return result.stdout.strip()


def launcher():
    node, cli = shutil.which('node'), shutil.which('bypane')
    if not node or not cli:
        raise RuntimeError('Need Node.js 24+ and @bypane/cli on PATH')
    # Tern renders launch arguments as a command for the login shell. Only
    # pass simple absolute paths; never embed user content or a shell snippet.
    tmp = os.environ.get('TMPDIR') or os.environ.get('TMP') or os.environ.get('TEMP') or '/tmp'
    for path in (node, cli, tmp):
        if not re.fullmatch(r'/[A-Za-z0-9_./+@-]+', path):
            raise RuntimeError('Use absolute node, bypane and temp paths without spaces or shell punctuation')
    if int(run(node, '--version').lstrip('v').split('.')[0]) < 24:
        raise RuntimeError('Need Node.js 24+')
    return ['env', 'TMPDIR=' + tmp, node, cli]


def discover(layout, origin, prefix):
    tabs = [tab for session in layout['sessions'] for tab in session['tabs']]
    owners = [tab for tab in tabs for b in tab['blocks']
              if str(b['id']) == origin and b['live']]
    if len(owners) != 1:
        raise RuntimeError('No unique live TERN_PANE in this window; check tern ls --json')
    marker = rf' --session (tb-{origin}-[0-9a-f]{{16}}) --no-dock$'
    matches = []
    for tab in tabs:
        for block in tab['blocks']:
            command = block.get('command') or ''
            match = re.search(marker, command)
            if not match:
                continue
            session = match[1]
            expected = ' '.join([*prefix, '--session', session, '--no-dock'])
            if tab is not owners[0] or not block['live'] or command != expected:
                raise RuntimeError('Companion moved, exited or changed; inspect tern ls --json before retrying')
            matches.append((session, str(block['id'])))
    if len(matches) > 1:
        raise RuntimeError('Multiple companions; inspect tern ls --json before retrying')
    return matches[0] if matches else None


def ensure(origin, direction, existing):
    prefix = launcher()
    layout = json.loads(run('tern', 'ls', '--json'))
    found = discover(layout, origin, prefix)
    if found:
        session, block = found
    elif existing:
        raise RuntimeError('No existing companion for this block')
    else:
        session = f'tb-{origin}-{secrets.token_hex(8)}'
        block = run('tern', 'split', origin, direction, '--', *prefix,
                    '--session', session, '--no-dock')
        if not block.isdecimal():
            raise RuntimeError('Uncertain split result; inspect tern ls --json')

    # The split can return before the new Unix socket accepts connections.
    for attempt in range(12):
        try:
            data = json.loads(run(*prefix[2:], '--session', session, '--no-dock', 'list', timeout=2))
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError):
            time.sleep(0.15)
            continue
        if data.get('session') != session:
            raise RuntimeError('Unexpected Bypane session')
        if discover(json.loads(run('tern', 'ls', '--json')), origin, prefix) != (session, block):
            raise RuntimeError('Cannot confirm companion placement; inspect tern ls --json')
        print('Reused' if found else 'Opened', 'block', block, file=sys.stderr)
        return session
    raise RuntimeError(f'Block {block} not ready; inspect it, do not split again blindly')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--direction', choices=['right', 'down'], default='right')
    parser.add_argument('--existing', action='store_true', help='never create a split')
    args = parser.parse_args()
    origin = os.environ.get('TERN_PANE', '')
    if not re.fullmatch('[0-9]{1,20}', origin):
        parser.error('Run inside the intended Tern block (numeric TERN_PANE required)')
    # Serialize concurrent first opens. No session registry or terminal transcript.
    cache = Path.home() / '.cache' / 'tern-bypane'
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (cache / 'open.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(ensure(origin, args.direction, args.existing))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, KeyError, TypeError) as exc:
        sys.exit(f'tern-bypane: {exc}')
