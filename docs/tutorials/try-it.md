# Start your first Claude session

You'll install t3-pod, open T3 Code in a container, sign in to Claude, run
a prompt and check the container's isolation.

You need:

- an x86-64 or [experimental ARM64](arm64-status) Linux desktop with rootless
  Podman, iproute2 and [uv](https://docs.astral.sh/uv/). At DLS, see
  [Use t3-pod at DLS](../how-to/use-at-dls.md) first
- Chrome or Chromium
- a Claude account
- a project folder you trust, not your home directory

Run every command below in a **host terminal**, an ordinary terminal
outside the container, in that project folder.

## Install

```bash
uv tool install t3-pod
t3-pod --version
```

If the command isn't found, run `uv tool update-shell` and reopen your
terminal in the project folder.

(first-launch)=
## Open T3 Code

```bash
t3-pod
```

The first launch downloads the workspace image. Then answer the questions:

1. If asked about a devcontainer, type `n` to use the dedicated image. You can
   [switch to the devcontainer](../how-to/devcontainer.md) later.
2. Read the access summary, then type `y` to start. Pressing Enter cancels.
3. If t3-pod offers extra GitHub profiles, type `n` for now, because pressing
   Enter grants them. It uses a saved `readonly` profile without asking.

Saying yes lets agents:

- change this folder, including its Git metadata
- reach public websites over HTTPS
- read and change almost everything in `~/.config/terminal-config`, including
  agent logins and shell history. An existing `.env` at the top of that folder
  is [read-only](../how-to/provider-profiles.md)

To keep that folder out, cancel and run
`t3-pod --isolated --no-gh-auth` instead.

A T3 Code window opens and pairs with the container by itself. If it doesn't
open, the error is in the terminal.

## Sign in to Claude

1. In the window, go to **Settings → Providers** and sign in to Claude Code.
   Skip this if it already shows your account.
2. In your usual browser, check you're using the right account, then approve
   the sign-in. If the browser doesn't open, choose **Copy sign-in link** and
   open the link yourself.
3. Paste the code back into T3.

Keep sign-in links and codes private.

Don't log in to any site in T3's [preview panel](../how-to/preview-browser.md),
because agents can read its cookies.

## Run a prompt

Start a new thread, select Claude and send:

> Run `pwd` and list the top-level files. Don't change anything.

The reply should show `/workspaces/<folder name>` and your files. New threads
use Auto mode, so agents can run commands without asking you.

## Check the isolation

Leave the window open. In the host terminal, run:

```bash
t3-pod verify
```

Every check should pass. If one fails, stop the session with `t3-pod stop`
and see [Verify a running workspace](../how-to/verify-workspace.md).

## Finish and reopen

**Closing the T3 window ends the session**, along with anything still running
in it. Wait for agents to finish first.

To reopen, run the same command in the same folder:

```bash
t3-pod
```

Your files and threads are still there. t3-pod remembers your answers. It asks
again only if the access has changed or there are extra GitHub profiles to grant.

To close the window without ending the session, first run `t3-pod shell` in a
host terminal and leave it open. Then `t3-pod window` brings the window back.

## Next steps

- [Use Claude or Codex in a terminal](../how-to/terminal.md) instead of T3,
  with `t3-pod claude` or `t3-pod codex`
- [Give a workspace GitHub access](../how-to/github-access.md)
- [Reach devices and internal hosts](../how-to/tcp-relay.md) or
  [limit HTTPS](../how-to/https-policy.md)
- [Fix a problem](../how-to/troubleshooting.md) or
  [look up a command](../reference/commands.md)
