# Share provider profiles

For trusted projects, launch normally with `t3-pod`. The default profile
is `~/.config/terminal-config`. The launcher creates missing provider
directories and a minimal Claude settings file. It mounts only these
entries from the profile.

| Host entry | In the workspace | Access |
| --- | --- | --- |
| `.codex/` | `/root/.codex` | Read/write |
| `.claude/` | `/root/.claude` | Read/write |
| `.claude.json` | `/root/.claude.json` | Read/write |
| `.env` if present | `/user-terminal-config/.env` | Read-only |

Existing provider logins, transcripts, hooks and skills are shared across
projects using this profile. The home directories on two different
machines are independent unless your site shares them. T3 threads and
worktrees remain in a separate volume per project.

The optional file is also available at `~/.env` and
`~/.config/terminal-config/.env` in the pod. Its contents are neither
sourced nor exported by the launcher. The host's top-level `~/.env` is
never selected automatically. A missing profile `.env` is left absent.
Restart after replacing a mounted file on the host.

```bash
t3-pod                         # shared provider profile
t3-pod --no-env-file           # share providers without the profile .env
t3-pod --env-file ~/.env       # explicitly select another read-only file
t3-pod --config-profile work   # ~/.config/t3-pod/profiles/work
t3-pod --isolated --no-gh-auth # temporary provider homes, no automatic PAT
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

`--isolated` affects provider files only. It does not erase the project,
T3 volume or browser profile. Data already copied into those locations
may still be visible. Use a fresh project path for a clean test.
