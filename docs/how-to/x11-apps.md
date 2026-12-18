# Run X11 applications

Programs in the workspace, such as Phoebus, EDM or a Qt or Tk tool, can show
their windows on your desktop. The workspace never gets your desktop's X
server. It has its own virtual display, run by an
[Xpra](https://xpra.org) server, and the xpra client on your host shows each
of its windows as an ordinary window. Pixels, keyboard and mouse cross, and
the client tells the server about your screens and desktop settings.

This needs the dedicated image. Devcontainers are not supported.

## Install xpra on the host

Install the xpra client from
[xpra.org's packages](https://github.com/Xpra-org/xpra/wiki/Download). The
workspace runs Xpra 6.5. Older distribution packages, such as Ubuntu's
xpra 3, may not connect. A host client of xpra 4.4 has been tested.

## Show the workspace's display

In a host terminal in the project folder, with a session running:

```bash
t3-pod display
```

This starts the workspace's display if it is not running, then opens the
xpra client. Leave it running. In the workspace, start programs as usual:

```bash
xeyes &
```

`DISPLAY` is already set to `:100`. Programs keep running when you close
the client, and `t3-pod display` shows them again. To start the display from
the workspace without the host client, run `t3-display` there.

`xeyes` is in the `x11-apps` package, which the default profile can install
with `apt-get update && apt-get install x11-apps`.

## Limits

- The dedicated image only. Devcontainers are not supported.
- The host needs its own xpra client.
- Clipboard, file transfer, opening URLs, printing, notifications, audio and
  webcam are turned off on both sides. Copy and paste do not work between
  the workspace and your desktop.
- While the client runs, other local users on the host can reach its
  forwarded loopback port. They also need the display's random password,
  which only you and the workspace can read.
- The display stops with the session.
- A window from the workspace can grab your keyboard, so keep the display
  open only while you use it.

See the [security model](workspace-display)
for what this exposes.
