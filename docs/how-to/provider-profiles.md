# Share provider profiles

For trusted projects, launch normally with `t3-pod`. The default profile
is `~/.config/terminal-config`. The launcher creates missing provider
directories and a minimal Claude settings file. The dedicated image
mounts the whole profile folder, as do devcontainers whose project mounts
terminal-config. [Other devcontainers](devcontainer.md) get only the provider
files and `.env`.

| Host entry | In the workspace | Access |
| --- | --- | --- |
| The whole folder | `/user-terminal-config` | Read/write |
| `bashrc`, `zshrc`, `inputrc` if present | `/user-terminal-config/` | Read-only |
| `.codex/` | `/root/.codex` | Read/write |
| `.claude/` | `/root/.claude` | Read/write |
| `.claude.json` | `/root/.claude.json` | Read/write |
| `.env` if present | `/user-terminal-config/.env` | Read-only |

In the dedicated image, `/user-terminal-config` is a link to
`/root/.user-terminal-config`, the path that `t3-pod status` shows. In a
devcontainer it is the path the project chose, and `/root` is `/home/ubuntu`
with `--strict`.

**Agents can read and change everything else in the folder**, including
[shell history](shell-settings), files you
add later and any of the three shell files or `.env` that didn't exist at
launch. The read-only files guard against accidental edits, not against a
hostile agent. Keep unrelated files elsewhere.

Existing provider logins, transcripts, hooks and skills are shared across
projects using this profile. The home directories on two different
machines are independent unless your site shares them. T3 threads and
worktrees remain in a separate volume per project.

The optional file is also available at `~/.env` and
`~/.config/terminal-config/.env` in the pod. Its contents are neither
sourced nor exported by the launcher. The host's top-level `~/.env` is
never selected automatically. A missing profile `.env` is left absent.
An `--env-file` is then available at `~/.env`. If it is another file in the
profile folder, it is also read-only at its own path there.

Restart after replacing a mounted file on the host. Many editors replace a
file when they save it. In a running session, that makes a shell file
or `.env` writable, and shows a `.env` hidden by `--no-env-file`.

```bash
t3-pod                         # shared provider profile
t3-pod --no-env-file           # share providers without the profile .env
t3-pod --env-file ~/.env       # explicitly select another read-only file
t3-pod --config-profile work   # ~/.config/t3-pod/profiles/work
t3-pod --isolated --no-gh-auth # temporary provider homes, no startup GitHub grants
```

**Trust every project that uses the same profile.** Agents can read
and copy all mounted secrets, including read-only files. They can edit
shared settings, hooks, scripts, skills and Git metadata that can run
code on the host or in another project. Use separate profiles for
unrelated projects. Profile paths and mounted entries must not be symlinks.

The shared `.claude.json` includes login and MCP settings. Linux prevents
atomic replacement of an individually mounted file. The bundled Claude
version falls back to writing in place. Concurrent saves can lose updates
or corrupt the file. Avoid simultaneous settings changes and restart all
sharing sessions after a host-side file replacement.

`--isolated` leaves out the shared provider files, the profile `.env`, your
shell settings and shared history. It does not erase the project, T3 volume or browser profile. Data
already copied into those locations may still be visible. Use a fresh project
path for a clean test.

## Sign in from the confined window

In **Settings → Providers**, start sign-in and use your
normal browser. If the button does nothing, use **Copy sign-in link**
where available. Check the destination and account before approving.

- **Claude Code** — Paste the code Claude shows into the same T3 window.
- **Codex** — Choose ChatGPT and enter T3's device code on the provider's
  verification page. Device authorization must be enabled for your account
  and permitted by your workspace. If unavailable, cancel and check with
  your administrator or use an existing signed-in profile.
- **Direct ChatGPT**, where offered — Copy the complete final localhost URL
  from the browser address bar into T3's redirect field and choose
  **Connect**. The localhost page can fail to load. No port forwarding
  is needed. Skip **Use T3 desktop for automatic return** in the pod.

Treat links, codes and redirects as secrets. Keep them out of chat,
terminal commands, screenshots and logs. Use separate browser profiles for
different accounts. Cancel in T3 to abandon an attempt. After cancellation, expiry
or failure, start again with the new link and code.

To check concurrent sign-ins, use two fresh project directories with
different `--config-profile` names. Start both before finishing either.
Cancel one and check the other can finish. Let a retry expire, then start
again. Verify the expected account in each window, start a provider
thread in each and check both after reopening. Projects sharing a provider
profile still share CLI logins.
