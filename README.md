[![CI](https://github.com/DiamondLightSource/t3-pod/actions/workflows/ci.yml/badge.svg)](https://github.com/DiamondLightSource/t3-pod/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/DiamondLightSource/t3-pod/branch/main/graph/badge.svg)](https://codecov.io/gh/DiamondLightSource/t3-pod)
[![PyPI](https://img.shields.io/pypi/v/t3-pod.svg)](https://pypi.org/project/t3-pod)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://www.apache.org/licenses/LICENSE-2.0)

# t3-pod

Run T3 Code in a dedicated rootless Podman workspace on Linux

t3-pod runs T3 Code, Codex and Claude Code in a rootless Podman container
with loopback-only networking and the project mounted at
`/workspaces/<folder name>`. Agents can `apt install` in a container that is
kept per project, or `--strict` gives a read-only system that is removed at
exit. Outbound HTTPS goes through a host broker with a live
hostname policy, and the host keyring holds GitHub and GitLab tokens. Each
project's launch options are remembered. Plain `t3-pod` opens a confined
Chromium window without a published host port and returns the host prompt.
When GitHub is allowed, a saved `readonly` profile is granted automatically.
Sharing its raw PAT with workspace processes requires a separate host opt-in.
Interactive sessions ask about additional GitHub grants.
Use `t3-pod glab-auth --grant NAME` for session-only GitLab access.
In a project with a
python-copier-template devcontainer, t3-pod can launch that devcontainer
with the same hardening.
`t3-pod claude`, `t3-pod codex`, `t3-pod shell` and `t3-pod exec -- CMD`
run in the project's pod from any terminal, starting it if needed.

**Experimental.** The mounted folder, Git metadata, terminals, T3 state
and shared provider files are accessible to the agent, by default
including credentials, history, settings and any `.env` in
`~/.config/terminal-config`. Start with a disposable, trusted project and
`--isolated --no-gh-auth` for a first test without those integrations.
Do not use this to isolate untrusted code on a sensitive workstation.

What            | Where
:---:           | :---:
Source          | <https://github.com/DiamondLightSource/t3-pod>
PyPI            | `uv tool install t3-pod`
Image           | `ghcr.io/diamondlightsource/t3-pod`, pulled at first launch
Documentation   | <https://diamondlightsource.github.io/t3-pod>
Releases        | <https://github.com/DiamondLightSource/t3-pod/releases>

Install the launcher, then launch in a disposable project. The first
launch pulls the workspace image for its version; `t3-pod build` builds
it locally instead:

```bash
uv tool install t3-pod
cd "$(mktemp -d)" && git init
t3-pod --isolated --no-gh-auth
```

<!-- README only content. Anything below this line won't be included in index.md -->

See https://diamondlightsource.github.io/t3-pod for more detailed documentation.
