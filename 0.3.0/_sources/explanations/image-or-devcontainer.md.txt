# Dedicated image or devcontainer

t3-pod runs either its own image or the project's devcontainer, inside the
same sandbox.

![Both the dedicated image and the project's devcontainer sit inside the same sandbox: loopback only, host brokers, no-new-privileges, seccomp, no devices and approved mounts, checked before every start. The dedicated image holds T3, Claude Code, Codex, uv, gh and glab. A devcontainer uses the project's own image and gets t3-pod's tools from the t3-pod image mounted read-only at /t3pod; its initializeCommand and image build run on the host after approval. Either runs in the default profile, root with six capabilities, a writable root and a kept container, or with --strict, uid 1000 with no capabilities, a read-only root and removal at exit.](../_static/diagrams/image-or-devcontainer.svg)

- Only python-copier-template devcontainers on x86-64 are supported. See
  [](../how-to/devcontainer.md) for what is kept, replaced or refused.
- A devcontainer's host-side commands and build run unsandboxed, with network
  access, as in VS Code. Approve only projects you trust.
- Root and uid 1000 are both your host account.
  [](security-model.md) compares the two profiles.
