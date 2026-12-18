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
t3-pod status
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

In 0.1.2 and earlier, accented or other non-ASCII text makes the dedicated
image's terminals draw the prompt wrongly. Commands still run correctly.
[Upgrade](upgrade.md) to 0.2.0 or later.

## Saved GitHub profiles are missing on RHEL 8

In 0.1.1 and earlier, `t3-pod gh-auth --saved` fails and `readonly` isn't
granted at launch. [Upgrade](upgrade.md) to 0.1.2 or later.

## A devcontainer mount overlaps Podman's storage

```text
Devcontainer mount '/run/user/UID/...' overlaps Podman's storage or configuration
```

Some hosts, including DLS RHEL 8 workstations, keep Podman's files directly in
`/run/user/UID`. In 0.1.2 and earlier, t3-pod refused every devcontainer mount
from there. [Upgrade](upgrade.md) to 0.2.0 or later. t3-pod still refuses the
[folders Podman itself uses](devcontainer-refused).

## The preview browser doesn't open

The [preview browser](preview-browser.md) needs t3-pod 0.2.1 or later and the
dedicated image. In a devcontainer, [forward the port](tcp-relay.md) and use
your own browser.
