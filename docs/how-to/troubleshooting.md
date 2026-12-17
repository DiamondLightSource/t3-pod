# Troubleshooting

Problems people have hit, and their fixes. Run `t3-pod` commands in a host
terminal in the project folder.

## `t3-pod window` says there is no running session

```text
No running session recorded for this project
```

The session ended when you closed the T3 window, because no host command was
attached. Run `t3-pod` to start it again. Your files and threads are still
there.

To close and reopen the window within one session, keep `t3-pod shell` open
in another host terminal.

## GitHub returns 403

```text
GitHub broker returned HTTP 403
```

The grant is usually missing or withdrawn. See what is granted, then
grant a saved profile:

```bash
t3-pod gh-auth --list
t3-pod gh-auth --saved
t3-pod gh-auth --grant NAME
```

It takes effect at once. `readonly` can never write, so grant another profile
for pushes, comments and pull requests. If the grant is there, check that the
token covers the repository and that `t3-pod https --list` allows GitHub.
The broker also returns 403 for
[operations it doesn't support](github-broker-operations).

## A new project opens in T3's white theme

T3's appearance settings are separate for each project. Set
[shared defaults](appearance.md) in `~/.config/t3-pod/appearance.toml` on the
host, then close and reopen the window.

## Accented text garbles the prompt

In 0.1.2 and earlier, accented or other non-ASCII text makes the standard
image's terminals draw the prompt wrongly. Commands still run correctly. This
is fixed for the next release. Until then, run this in the terminal:

```bash
export LANG=C.UTF-8
```

## Saved GitHub profiles are missing on RHEL 8

In 0.1.1 and earlier, `t3-pod gh-auth --saved` fails and `readonly` isn't
granted at launch. [Upgrade](upgrade.md) to 0.1.2 or later.

## A devcontainer mount overlaps Podman's storage

```text
Devcontainer mount '/run/user/UID/...' overlaps Podman's storage or configuration
```

Some hosts, including DLS RHEL 8 workstations, keep Podman's files directly in
`/run/user/UID`, so t3-pod refuses every devcontainer mount from there. A
[fix](https://github.com/DiamondLightSource/t3-pod/pull/99) is in review. Until
it is released, use the standard image with `t3-pod --dedicated`.

## An agent can't open the preview browser

T3's built-in preview browser is unavailable in t3-pod
([issue 66](https://github.com/DiamondLightSource/t3-pod/issues/66)). To see a
web server running in the workspace, [forward its port](tcp-relay.md) and
open it in your own browser.
