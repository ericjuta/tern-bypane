# Evaluating tern-bypane

The terminal checks execute commands. The model eval scores proposed commands and decisions without giving the model a shell. Neither test submits an answer for a human.

## Reproduce

Run from the repository root on Linux. Python 3.11+ is needed for the PTY fixture; the skill itself needs only 3.10+. The real CLI checks use Node.js 24+.

```sh
npm test
npm ci --prefix evals --ignore-scripts
PATH="$PWD/evals/node_modules/.bin:$PATH" python3 evals/integration.py
# With Tern installed on the same host:
PATH="$PWD/evals/node_modules/.bin:$PATH" python3 evals/integration.py --tern
```

- **Offline tests** cover absent, stale, moved and ambiguous targets, bounded readiness, no split on lookup, path safety, package metadata and grader failure cases.
- **PTY** starts the pinned `@bypane/cli` under a private temporary home. It exercises checklist parsing, in-place updates, a file range, a table, a pending decision and targeted close. GitHub Actions runs this and the offline tests, not Tern or a model.
- **Tern** starts a separate daemon on a temporary socket with a minimal environment, verifies that it's empty, then runs the same six checks through the helper. It also checks concurrent creation, reuse, isolation between blocks in the same directory and both split directions. It creates and removes only a random test session. It does not check a GUI, actual human submission or push-back.

## Agent cases (optional, uses your configured model)

```sh
python3 evals/agent.py                  # OMP default model routing
python3 evals/agent.py --model MODEL    # pin a model available to your OMP
```

Requires a configured OMP; may incur model fees. Six serial runs, low thinking, 120 seconds each, `--max-cost 0.30` per run (an in-flight request can exceed that). Each starts in a new temporary directory with only the local skill listed and only the read tool enabled. This is not a filesystem sandbox. Prompts, required patterns and disallowed patterns are in [agent.py](agent.py). Output is JSON, not transcripts. A failed grade exits nonzero.

**Trigger** checks for a successful read of this checkout's `SKILL.md`, expected on four cases and unwanted on two. **Outcome** independently checks the final text for case-specific patterns. For example, an answer on the pending gate must begin with “No” and mention submission and the actual value. Regexes can miss valid paraphrases or accept incorrect prose. This is a small regression suite, not a blinded experiment or evidence of a lift over a no-skill baseline.

## v0.1.0 results

| Suite | Passed | Environment |
| --- | ---: | --- |
| Offline | 12/12 | Linux, Python 3.14.6 |
| Bypane PTY | 6/6 | Node 26.2.0, Bypane 0.6.0 |
| Private Tern daemon (includes the same six surface checks) | 11/11 | Tern 0.9.45, Bypane 0.6.0 |
| Expected skill reads / skips | 6/6 | OMP 19.5.1, low thinking |
| Final-answer patterns | 5/6 | Same [six model runs](v0.1.0.json) |

All four Bypane workflows passed both checks. In development the plain-layout negative control caused an unnecessary skill read. After narrowing the description and adding an intent check, both negative controls skipped the skill in the recorded run. The plain-layout answer still mentioned Bypane and missed `tern ls --json`, so the agent suite returned exit 1. The skill was not read in that case. These are single observations on prompts used during development; model routing and scores may vary.
