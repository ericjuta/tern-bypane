# tern-bypane

Review a plan, a file or a table next to your coding agent in [Tern](https://build.stencil.so/tern). The agent reads your checkboxes, notes and decisions back from [Bypane](https://github.com/vladzima/bypane) instead of typing into your terminal.

> “Show the release checklist beside this Tern block. Let me mark it up in Bypane, then read back my changes before we proceed.”

## Install v0.1.0

On the Tern host, use Python 3.10+, Node.js 24+ and the npm Bypane CLI. Install the CLI if needed; the upstream setup wizard, hooks and MCP server aren't required.

```sh
npm install -g @bypane/cli@0.6.0
omp plugin install 'git+https://github.com/ericjuta/tern-bypane#v0.1.0'
```

Start a fresh agent session inside Tern. For other Agent Skills clients, copy the whole [skills/tern-bypane](skills/tern-bypane) directory from the tagged release into your skills directory. Keep `scripts/` alongside `SKILL.md`. The package installs a skill, not a Tern plugin or a replacement for Bypane.

## Try it without an agent

In a POSIX shell inside Tern, from a checkout of this repository:

```sh
helper=skills/tern-bypane/scripts/companion.py
s=$(python3 "$helper") && printf '%s\n' '# Review' '- [ ] Check the diff' '- [ ] Run tests' |
  bypane --session "$s" --no-dock md --id plan --title Plan
```

Toggle an item in the companion. Back in the original shell, read its new value:

```sh
bypane --session "$s" --no-dock state plan
```

The [skill](skills/tern-bypane/SKILL.md) includes examples of file ranges, CSV tables, decisions and cleanup. Only the human submits decisions. A pending answer or highlighted default isn't consent.

## How it works

- One companion per originating `TERN_PANE`, even when two agents share a directory. Run the helper again to reuse it, `--direction down` for a new lower split, or `--existing` to forbid creation. Stdout is the session key; diagnostics go to stderr.
- A launch uses a fresh random suffix. The helper rediscovers the exact launch command in the same tab, verifies the live block and queries the Bypane socket. A local advisory lock at `~/.cache/tern-bypane/open.lock` serializes opens. No transcript or registry is saved by the helper.
- This bridges two CLIs, not native Tern auto-dock or feedback injection. Use the same host, user, temp directory and executable paths throughout. Session keys route local traffic; they aren't authentication. Avoid sensitive content and nested multiplexers that might route feedback elsewhere.
- Tested on Linux with Tern 0.9.45 and `@bypane/cli` 0.6.0. Use absolute PATH entries for Node and Bypane and simple paths without spaces or shell metacharacters. The helper expects the npm JavaScript executable, not a native binary. Windows is unsupported.
- If the block moved, exited, changed command or won't answer, inspect `tern ls --json` locally. Resolve the stale split manually rather than guessing another target. Quit the companion with `q` when done. A new companion does not restore an old decision.

[Tests, evals and results](evals/README.md) · [MIT license](LICENSE) · Independent integration, not affiliated with either upstream project.

### Release checks

v0.1.0 passed 12 offline tests and 11 checks against a private Tern daemon. In six OMP dry runs the skill was read or skipped as expected every time. Five answers met the rubric; the plain Tern listing control missed the requested command. See [case results](evals/v0.1.0.json).
