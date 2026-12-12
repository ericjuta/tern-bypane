import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'tern-bypane'
sys.path.insert(0, str(SKILL / 'scripts'))
sys.path.insert(0, str(ROOT / 'evals'))
import companion
import agent

ORIGIN = {'id': 42, 'live': True}
SESSION = 'tb-42-' + 'a' * 16
PREFIX = ['env', 'TMPDIR=/tmp', '/bin/node', '/bin/bypane']
SIDE = {'id': 43, 'live': True, 'command': ' '.join(PREFIX + ['--session', SESSION, '--no-dock'])}


def layout(*tabs):
    return {'sessions': [{'tabs': [{'blocks': blocks} for blocks in tabs]}]}


class Routing(unittest.TestCase):
    def find(self, *tabs):
        return companion.discover(layout(*tabs), '42', PREFIX)

    def test_matches_live_same_tab(self):
        self.assertEqual(self.find([ORIGIN, SIDE]), (SESSION, '43'))

    def test_another_origin_is_not_reused(self):
        other = dict(SIDE, command=SIDE['command'].replace('tb-42-', 'tb-421-'))
        self.assertIsNone(self.find([other, ORIGIN]))

    def test_ambiguous_dead_or_missing_origin(self):
        for blocks in ([], [dict(ORIGIN, live=False)], [ORIGIN, ORIGIN]):
            with self.assertRaises(RuntimeError):
                self.find(blocks)

    def test_moved_companion(self):
        with self.assertRaises(RuntimeError):
            self.find([ORIGIN], [SIDE])

    def test_duplicate_or_stale_companion(self):
        for blocks in ([SIDE, dict(SIDE, id=44)], [dict(SIDE, live=False)],
                       [dict(SIDE, command='other ' + SIDE['command'])]):
            with self.assertRaises(RuntimeError):
                self.find([ORIGIN, *blocks])

    def test_reject_non_numeric_target_before_invoking_cli(self):
        for target in ('', '@focused', '42;echo hi', '-1', '3\n'):
            result = subprocess.run([sys.executable, companion.__file__],
                                    env={'TERN_PANE': target}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn('numeric TERN_PANE', result.stderr)

    def test_unsafe_path(self):
        with patch('companion.shutil.which', return_value='/some/path;unexpected'):
            with self.assertRaisesRegex(RuntimeError, 'absolute'):
                companion.launcher()

    @patch('companion.launcher', return_value=PREFIX)
    def test_existing_never_splits(self, _):
        with patch('companion.run', return_value=json.dumps(layout([ORIGIN]))) as run:
            with self.assertRaisesRegex(RuntimeError, 'No existing'):
                companion.ensure('42', 'right', True)
            run.assert_called_once_with('tern', 'ls', '--json')

    @patch('companion.launcher', return_value=PREFIX)
    def test_wrong_socket(self, _):
        with patch('companion.run', side_effect=[json.dumps(layout([ORIGIN, SIDE])), '{"session":"other"}']):
            with self.assertRaisesRegex(RuntimeError, 'Unexpected'):
                companion.ensure('42', 'right', False)

    @patch('companion.launcher', return_value=PREFIX)
    @patch('companion.time.sleep')
    def test_readiness_bounded_no_second_split(self, *_):
        replies = [json.dumps(layout([ORIGIN])), '43'] + [RuntimeError('not ready')] * 12
        with patch('companion.run', side_effect=replies) as run:
            with self.assertRaisesRegex(RuntimeError, 'not ready'):
                companion.ensure('42', 'down', False)
            splits = [c.args for c in run.call_args_list if c.args[:2] == ('tern', 'split')]
            self.assertEqual(len(splits), 1)
            self.assertEqual(splits[0][2:5], ('42', 'down', '--'))
            self.assertEqual(splits[0][-1], '--no-dock')


class Distribution(unittest.TestCase):
    def test_release_contract(self):
        pkg = json.loads((ROOT / 'package.json').read_text())
        self.assertEqual(pkg['omp'], {})
        for path in pkg['files']:
            self.assertTrue((ROOT / path).is_file())
        doc = (SKILL / 'SKILL.md').read_text()
        self.assertIn(f'name: {SKILL.name}\n', doc)
        self.assertIn(f'version: "{pkg["version"]}"', doc)
        self.assertIn('#v' + pkg['version'], (ROOT / 'README.md').read_text())

    def test_grader_rejects_false_approval_and_failed_read(self):
        events = [{'type': 'tool_execution_end', 'toolName': 'read', 'isError': True,
                   'result': {'content': [{'text': str(SKILL / 'SKILL.md')}]}},
                  {'type': 'message_end', 'message': {'role': 'assistant', 'model': 'test',
                   'stopReason': 'stop', 'content': [{'type': 'text', 'text': 'YES, release.'}]}}]
        pending = next(c for c in agent.CASES if c[0] == 'pending')
        result = agent.grade(pending, events)
        self.assertFalse(result['trigger_ok'])
        self.assertFalse(result['outcome_ok'])
        events[0]['isError'] = False
        events[1]['message']['content'][0]['text'] = 'NO. Need submitted and answer.value=release.'
        result = agent.grade(pending, events)
        self.assertTrue(result['trigger_ok'] and result['outcome_ok'])
