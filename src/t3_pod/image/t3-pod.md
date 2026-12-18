---
name: t3-pod
description: How to work inside a t3-pod sandbox. Covers what the pod can't do, T3's file viewer and worktrees, launching agents, waiting on CI and shell traps. Use in T3 Code in a t3-pod before delegating, making a worktree, launching a thread or asking the user to run something on the host.
---

The pod has no Podman or Docker, and sees only its mounted workspace of
the host's files. It can't run host commands. Anything that needs a real launch is a test for the user to run
on the host. Give them host paths, not the pod's `/workspaces` ones.

Network access is HTTPS through the pod's proxy, with no SSH. For GitHub and
GitLab, read the gh-auth skill.

A running pod keeps the t3-pod version it was launched with. Don't assume
a fix from a newer release is present. Never restart or stop T3 or the pod:
every running thread goes with it.

## Files and worktrees

T3's file viewer and diff pane cover only the thread's workspace and its
project's tracked folders. Other files open read-only and their diffs don't
show. Changing a project's tracked folders needs a full-access thread, so
ask the user.

Use T3 worktrees, not shell ones. The diff pane can't see a worktree made in
the shell, and moving the thread later with `t3_worktree_handoff` leaves the
shell worktree behind as a duplicate.

T3 fetches `origin` over SSH when it makes a worktree from origin, which
fails here. Run `gh-auth NAME git fetch origin` first, then pass
`startFromOrigin: false` and `baseRef: origin/main`.

T3 worktrees live in the `/root/.t3` volume, so the user can't open them
on the host. Their branches and commits show in the host clone, as a
worktree shares its repository's `.git`.

## Agents

- For review or read-only work, use `delegate_task` with shared isolation.
  Give the absolute path and say not to edit.
- For implementation in one repository that is its own T3 project, use
  `t3_thread_launch` with its `projectId`, `workspaceStrategy` type
  `worktree` and `notifyOnCompletion: true`. Local `main` is often stale, so
  tell the agent to fetch and fast-forward first.
- `delegate_task` with `isolation: "worktree"` fails in a project that
  tracks more than 8 repositories. It also refuses another `projectId`.
- A launched thread sees none of this conversation. Put the rules in its
  brief, such as whether it may push, which files other agents own, and
  what to report.

## Waiting on CI

CI on `main` or a tag has no PR to watch. Use a background Bash loop that
exits when the run completes, then `t3_background_wait` with its task id.

## Python and uv

The dedicated image's uv and `UV_PROJECT_ENVIRONMENT=.venv-pod` need
nothing extra.

In a devcontainer pod, the devcontainer's own uv and
`UV_PROJECT_ENVIRONMENT` are meant for the project it was launched from.
Use them as they are for that project. For another repository in the
workspace, they may be too old or install into the launch project's
environment, so use the pod's uv and a pod-only environment:
`UV_PROJECT_ENVIRONMENT=.venv-pod /t3pod/opt/uv/uv run pytest`.

## Shell traps

- Ubuntu 26.04's separate `test` program reports files on read-only mounts
  as writable when run as root. Use the shell's own:
  `sh -c 'test ! -w FILE'`.
- Avoid `rm` in scripts, especially with variables: a safety check blocks
  the whole command. Use `mktemp -d` and leave the folder.
- If a heredoc's content contains an `EOF` line, pick another delimiter.
  The rest runs as shell commands otherwise.
- The working directory can change between calls. Use absolute paths, or
  `cd` at the start of each command.
