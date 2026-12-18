[![CI](https://github.com/DiamondLightSource/t3-pod/actions/workflows/ci.yml/badge.svg)](https://github.com/DiamondLightSource/t3-pod/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/DiamondLightSource/t3-pod/branch/main/graph/badge.svg)](https://codecov.io/gh/DiamondLightSource/t3-pod)
[![PyPI](https://img.shields.io/pypi/v/t3-pod.svg)](https://pypi.org/project/t3-pod)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://www.apache.org/licenses/LICENSE-2.0)

# t3-pod

Run Claude Code or Codex in a rootless Podman container for each project.

What            | Where
:---:           | :---:
Source          | <https://github.com/DiamondLightSource/t3-pod>
PyPI            | `uv tool install t3-pod`
Image           | `ghcr.io/diamondlightsource/t3-pod`, pulled at first launch
Documentation   | <https://diamondlightsource.github.io/t3-pod>
Releases        | <https://github.com/DiamondLightSource/t3-pod/releases>

- **Terminal** — Run `t3-pod claude`, `t3-pod codex`, `t3-pod shell` or
  `t3-pod exec -- COMMAND` from your project folder.
- **Desktop** — Run `t3-pod` to open the T3 Code window.
- **Sessions** — Closing the T3 window ends the session, unless a host command
  such as `t3-pod shell` is attached. Files and threads persist.
- **Projects** — Use a plain folder, a Git checkout or a supported
  python-copier-template devcontainer. t3-pod remembers launch options
  for each project.
- **Packages** — By default, agents can use `apt`. Packages stay installed
  until the container is recreated or reset. Switching to `--strict`
  removes the saved container and uses a read-only system.
- **Network** — The host controls outbound connections and allows public
  HTTPS by default.
- **GitHub** — When GitHub is allowed, t3-pod automatically grants a saved
  `readonly` profile. Sharing the raw token requires a separate opt-in.

The published image needs **x86-64 or ARM64 Linux**, local rootless Podman,
iproute2 and [uv](https://docs.astral.sh/uv/). The T3 window also needs
Chrome or Chromium. ARM64 is experimental: CI tests the image, but nobody
has tested the launcher or the T3 window there.

**Choose a trusted project.** Agents can change your files,
Git metadata and shared provider settings. They can read credentials,
history and everything else in `~/.config/terminal-config`. Keep secrets out of reach.

<!-- README only content. Anything below this line won't be included in index.md -->

[Install t3-pod](https://diamondlightsource.github.io/t3-pod/main/tutorials/install.html), then [start your first Claude session](https://diamondlightsource.github.io/t3-pod/main/tutorials/try-it.html)
