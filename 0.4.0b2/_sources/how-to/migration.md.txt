# Check workspace migration

Use a disposable rootless Podman test account with no personal configuration,
logins or running sessions. From a checkout containing the history before profile
sharing, build the current image with the same launcher used by the test.
Build the previous image under a unique tag. Only the first session uses
that trusted local image by ID without requiring a version label. All
later sessions check the current image version.

```bash
bash <<'MIGRATION'
set -euo pipefail
uv run --locked t3-pod build
old=$(mktemp -d)
tag="localhost/t3-pod:migration-${old##*.}"
trap 'rm -rf "$old"' EXIT
git archive 7487cf6b6e6169efa957e5b9f57ca33ba120e488 src/t3_pod/image |
    tar -x -C "$old"
podman build -t "$tag" "$old/src/t3_pod/image"
trap 'rm -rf "$old"; podman untag "$tag" "$tag"' EXIT
uv run --locked python -m tests.migration "$tag"
MIGRATION
```

Builds may download dependencies. The test runs the current launcher with
both images, an empty destination allowlist and loopback model fixtures.
It creates two temporary Git projects, separate T3 volumes and disposable
provider homes. It checks the old Codex Auto thread, worktree branch and
uncommitted edit after recreation. The earlier temporary provider home
disappears. New shared provider histories follow the profile across projects.
Switching to a named or isolated profile keeps the project's T3 thread and
worktree. The test compares history filenames without reading their contents.

The Codex prompt runs through T3. Claude Code runs directly in Auto mode.
Both images pin T3 0.1.16. This exercises the change in provider storage.
It leaves live inference, Claude through T3, old launcher state and database
version changes for the following checks.

## Manual release checklist

Use only approved disposable test infrastructure and synthetic projects.
Skip unavailable checks and record the gap. Report versions, modes and pass
or fail only. Keep transcripts, credentials and environment contents private.

- [ ] On each target system (including RHEL with SELinux enforcing), confirm
  rootless UID mapping, writable worktrees and provider mounts, browser
  pairing and reopening. Run `t3-pod verify` under the site proxy and DNS
  policy. Check denied destinations with the built-in controls. Leave
  network isolation enabled and avoid live devices.
- [ ] On a separate test host with approved test access, start fresh T3
  threads for Codex and Claude with GitHub auth disabled. Confirm each
  defaults to Auto. Ask each to create a distinct file in its own worktree
  and run a local test. Check the diff, test outcome and unchanged main
  checkout. Record unexpected prompts or denials without escalating permissions.
- [ ] Seed a disposable workspace with the actual previous launcher and
  image. Record the thread mode, branch and synthetic edit. Stop it, upgrade
  in place and reopen the same absolute project path. Check the old thread,
  mode, continued turn, edit and test after another restart. Repeat across
  supported T3 schema changes and any supported legacy ownership transition.
  Record unsupported paths separately. Never run a privileged container.
- [ ] Confirm a missing profile `.env` stays absent, a synthetic one appears
  read-only automatically, and `--no-env-file` hides it. Check an explicit
  override with `--isolated`. Reopen with a named profile and then a second
  project to distinguish shared provider history from per-project T3 state.
  Remove only the disposable test resources.
