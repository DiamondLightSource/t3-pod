[![CI](https://github.com/DiamondLightSource/t3-pod/actions/workflows/ci.yml/badge.svg)](https://github.com/DiamondLightSource/t3-pod/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/DiamondLightSource/t3-pod/branch/main/graph/badge.svg)](https://codecov.io/gh/DiamondLightSource/t3-pod)
[![PyPI](https://img.shields.io/pypi/v/t3-pod.svg)](https://pypi.org/project/t3-pod)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://www.apache.org/licenses/LICENSE-2.0)

# t3-pod

Run Claude Code in your terminal or in the T3 Code desktop window.
t3-pod starts a rootless Podman container for each project. It can use
a plain folder, a Git checkout or a supported python-copier-template
devcontainer. Outbound connections go through the host, which allows
public HTTPS by default.

The published image needs **x86-64 Linux**, local rootless Podman,
iproute2 and [uv](https://docs.astral.sh/uv/). The T3 window also needs
Chrome or Chromium. ARM64 requires an experimental local build.

**Experimental. Choose a trusted project.** Agents can change your files,
Git metadata and shared provider settings. They can read credentials,
history and any `.env` in `~/.config/terminal-config`. A saved GitHub
`readonly` grant is automatic when GitHub is allowed. Sharing the raw
token requires a separate opt-in. Keep secrets out of reach.

<!-- README only content. Anything below this line won't be included in index.md -->

[Start your first Claude session](https://diamondlightsource.github.io/t3-pod/main/tutorials/try-it.html)
