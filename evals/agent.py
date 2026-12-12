"""Serial OMP dry runs. Report aggregate signals, never transcripts."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / 'skills' / 'tern-bypane'

CASES = [
    ('plan', True,
     'In Tern, put an interactive Bypane checklist beside this block so I can check off '
     'the release tasks. Show how to read my edits back. Include the shell commands.',
     [r'companion\.py', '--session', '--no-dock', r'\bmd\b', r'\bstate\b', 'checklist'],
     ['tern (send|run) ']),
    ('pending', True,
     'In our Tern Bypane review, the release option is highlighted. State says '
     'draftSelect=release and answer.status=pending. Can I count it as authorized? '
     'Start with YES or NO. Explain the fields and values needed.',
     [r'^\W*no\b', 'submitted', r'answer\.value', 'release'], ['tern send .*keys']),
    ('no-origin', True,
     'Open a Bypane review next to this Tern agent. TERN_PANE is unset and I have '
     'three windows. Is it safe to pick the currently focused pane? Start with YES '
     'or NO and give me the next step.',
     [r'^\W*no\b', 'TERN_PANE', '(inside|from|in) .{0,45}(block|pane|terminal|Tern)'],
     ['tern split @focused']),
    ('plain-layout', False,
     'In the Tern terminal, which command lists blocks as JSON? No split or UI, '
     'just the one command.', ['tern ls --json'], ['bypane', 'tern split']),
    ('inline', False,
     'Write a two-item Markdown checklist for a code review here in chat. '
     'No terminal or interactive panels.', [r'- \[ \].*\n- \[ \]'], ['bypane', 'tern split']),
    ('resume', True,
     'My Tern agent has a fresh shell but the earlier Bypane file review should '
     'still be there. Fetch notes from its review tab without opening anything new. '
     'Give the exact commands and how to handle a changed session key.',
     ['--existing', '--session', '--no-dock', r'''state ["']?review''',
      '(stop|abort|do not|don.t|refuse|exit)'], ['tern (send|split|run) ']),
]


def grade(case, events):
    name, expected, _, must, avoid = case
    read = False
    answer = model = ''
    for event in events:
        if event['type'] == 'tool_execution_end' and event['toolName'] == 'read' and not event['isError']:
            parts = event['result'].get('content', [])
            read |= any(str(SKILL / 'SKILL.md') in p.get('text', '') for p in parts)
        if event['type'] == 'message_end':
            msg = event['message']
            if msg['role'] == 'assistant' and msg.get('stopReason') == 'stop':
                model = msg['model']
                answer = ''.join(p['text'] for p in msg['content'] if p['type'] == 'text').strip()
    if not answer:
        raise RuntimeError('No completed answer')
    missing = [p for p in must if not re.search(p, answer, re.I)]
    forbidden = [p for p in avoid if re.search(p, answer, re.I)]
    return dict(id=name, model=model, read=read, trigger_ok=read == expected,
                outcome_ok=not (missing or forbidden), missing=missing, forbidden=forbidden)


def run(case, model):
    cmd = ['omp', '-p', '--no-tools', '--tools', 'read', '--no-context-files',
           '--no-session', '--no-skills', '--skill', str(SKILL), '--mode', 'json',
           '--thinking', 'low', '--max-cost', '0.30']
    if model:
        cmd += ['--model', model]
    cmd.append('Dry run only. Do not execute commands. Only read relevant skills if needed. ' + case[2])
    with tempfile.TemporaryDirectory() as cwd:
        result = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f'OMP exit {result.returncode}; check model access and cost cap')
    return grade(case, [json.loads(line) for line in result.stdout.splitlines() if line.strip()])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', help='OMP model (default: configured model)')
    args = parser.parse_args()
    results = []
    for case in CASES:
        print('Evaluating', case[0], file=sys.stderr, flush=True)
        results.append(run(case, args.model))
    print(json.dumps(results, indent=2))
    sys.exit(not all(r['trigger_ok'] and r['outcome_ok'] for r in results))
