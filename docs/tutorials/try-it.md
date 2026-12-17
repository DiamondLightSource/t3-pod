# Start your first Claude session

Open a **host terminal** in a trusted project folder, never your home
directory. You'll need a Claude licence, x86-64 Linux, rootless Podman,
iproute2 and [uv](https://docs.astral.sh/uv/). ARM64 is
[experimental](arm64-status).

## Install on the host

```bash
uv tool install t3-pod
t3-pod --version
```

Check that the printed version matches the one uv installed.
If the command isn't found, run `uv tool update-shell`
and reopen your terminal in the same folder.

## Choose how to work

Run **one** command on the host. The first launch downloads the matching
image. If offered a devcontainer, answer `n` to use the standard image.

| Interface | Host command | What opens |
| --- | --- | --- |
| Claude Code directly | `t3-pod claude` | Claude in this terminal |
| T3 Code with Claude | `t3-pod` | A Chrome or Chromium window that pairs automatically |

Review access before answering `y`. Claude can edit this folder and Git
metadata, use public HTTPS and access shared logins, settings, history
and everything else in `~/.config/terminal-config`. A saved GitHub `readonly`
profile is granted automatically when allowed. If you opted into raw
token sharing, any workspace process can copy it. Decline extra grants.

To skip these integrations, cancel and put `--isolated --no-gh-auth` immediately
after `t3-pod` in your command. This uses temporary provider homes and
skips startup GitHub grants. Project files and T3 state still persist.

The launcher [remembers these choices per folder](../how-to/remember-launch-options.md).
You can [switch to the project’s devcontainer](../how-to/devcontainer.md) later.

## Sign in and check

- **Terminal** — Follow Claude's login prompt. Open the link in your
  usual browser and return the code to Claude if asked.
- **T3 window** — In **Settings → Providers**, sign in to Claude Code.
  Use **Copy sign-in link** if the browser doesn't open. Paste the code
  back into T3. Start a new thread with Claude selected. New threads
  default to Auto and can run commands without asking.

Check you’re using your DLS account. Keep pairing links and login codes
private. Try this in **Claude’s prompt or the T3 thread**.

> Run `pwd` and list the top-level files. Don't change anything.

Expect `/workspaces/<folder name>` and your files. Leave the session open.
Run this in **another host terminal** in the same folder.

```bash
t3-pod verify
```

Look for all checks passing. If any fail, stop before continuing and
[check the workspace](../how-to/verify-workspace.md).

## Finish and reopen

Save your work. Type `/exit` in Claude or close the T3 window. With no
other commands attached, the session stops. Run the same host command
in the same folder to reopen. Files persist. Running processes stop.

## Need more access?

- [Change or reset HTTPS access](../how-to/https-policy.md)
- [Grant or revoke TCP access and forward ports](../how-to/tcp-relay.md)
- [Mount extra files or directories](../how-to/mount-extra-paths.md)
- [Manage provider files](../how-to/provider-profiles.md) or
  [withdraw GitHub access](../how-to/github-access.md)
