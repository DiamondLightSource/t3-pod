# Build and install from source

Most people should [install the published release](../tutorials/install.md) and
let the first launch download its image. Build the image yourself for
a development version or if the download fails.

You need Linux with rootless Podman, iproute2 and uv, and network access for
the build's dependencies.

## Build the image

With t3-pod installed, run this on the host:

```bash
t3-pod build
```

The build downloads T3 Code, Codex and Claude Code for the machine's
architecture and checks their SHA-256 digests.

## Install from a checkout or wheel

Keep the installed launcher outside writable projects. From a trusted
checkout:

```bash
git clone https://github.com/DiamondLightSource/t3-pod.git
cd t3-pod
uv tool install .
t3-pod build
```

For a trusted wheel, use its path instead:

```bash
uv tool install /path/to/t3_pod-VERSION-py3-none-any.whl
t3-pod build
```

A wheel of a released version can skip the build, as the first launch
downloads the image.

(upgrade-from-source)=
## Upgrade

Stop running sessions with `t3-pod stop`. Update the checkout and run
`uv tool install --force .`, or run
`uv tool install --force /path/to/new.whl`. Then repeat `t3-pod build`.
Rebuild after editing image files, even if the version hasn't changed.

For the published release, see [](upgrade.md).

(arm64-status)=
## ARM64 status

ARM64 is experimental. On native ARM64 and x86-64 runners, CI builds the
image, checks the tool versions, starts the T3 server, runs a Claude Code
turn against a local fixture and loads a page in the sandboxed preview
browser.

These are untested on ARM64:

- launching a workspace with t3-pod and Podman, including its hardening,
  brokers and `t3-pod verify`
- the T3 window on an ARM64 desktop
- a Codex turn, or any provider login

Project devcontainers are supported [only on x86-64](devcontainer.md).
