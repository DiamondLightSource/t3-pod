# Work from the terminal

Run Claude Code, Codex, a shell or any command in a project's pod from a
host terminal. Every command runs in `/workspaces/<name>`, as the profile's
user (root by default, uid 1000 with `--strict`), with the devcontainer's
environment when the project uses one. Arguments pass through unchanged.

```bash
t3-pod claude              # Claude Code, e.g. t3-pod claude --resume
t3-pod codex               # Codex, e.g. t3-pod codex resume
t3-pod shell               # bash, tagged [t3-pod <name>]
t3-pod exec -- tox -p      # any command
```

Claude Code starts in its normal permission mode and Codex in its normal
sandboxed mode. The default profile sets `IS_SANDBOX=1`, so
`t3-pod claude --dangerously-skip-permissions` works if you pass it.

`t3-pod shell` shows a `[t3-pod <name>]` tag before the prompt. Its
settings depend on the mode:

- **Devcontainer:** your `bashrc` and per-project shell history from
  terminal-config, as the devcontainer's own terminals have them (see
  [](devcontainer.md)).
- **Dedicated image:** the image's root `.bashrc`, which the agent can
  change, and no shared history.
- **`--strict` dedicated image:** only the image's `/etc/bash.bashrc`.

T3 threads and `t3-pod claude` share the same Claude Code history, but the
`t3-pod claude --resume` picker lists only terminal sessions: T3 runs Claude
Code through the Agent SDK, and the picker leaves those sessions out. Resume
one by its session ID instead, `t3-pod claude --resume <session-id>`. The IDs
are the file names in `~/.claude/projects/-workspaces-<name>/` in the pod.

## Sessions

If a session is running for the project, the command attaches to its
container. Any number of terminals can attach, and their exit never stops
the session.

If none is running, the command starts one first, with the usual summary,
approval and prompts, then runs in the foreground. T3 starts too, without a
window: `t3-pod window` opens it. The session uses the project's saved
launch options, as plain `t3-pod` does. Launch options such as `--strict`
or `--allow` go before the command, for example
`t3-pod --strict claude --model opus`. They apply only when starting a
session; t3-pod refuses them while one is running.

The terminal that started the session owns it. When its command exits, the
session stops: the container is stopped, or removed under `--strict`, and
attached terminals are cut off. If other terminals are attached, t3-pod
first asks:

```text
Stopping the session cuts off 1 attached terminal(s). Stop now? [y/N]
```

Answer `n` to keep the session up until they exit; Ctrl-C then stops it at
once. A closed owner terminal stops the session without asking.

Plain `t3-pod` still opens the window and a launch shell that owns the
session.
