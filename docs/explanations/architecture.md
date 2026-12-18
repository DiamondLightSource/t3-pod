# How it hangs together

Each project folder gets its own rootless Podman container running T3 Code,
Claude Code and Codex. The container has loopback only: its only ways out are
brokers that the launcher runs on the host.

![The host runs the launcher, the desktop keyring, the confined Chromium window and four brokers: the HTTPS proxy, the GitHub and GitLab brokers and the TCP relay. The container holds the T3 server, Claude Code, Codex, the project folder, the provider profile and the T3 state volume. Its only connections out are local relays to the brokers, which reach public hosts, GitHub and GitLab, and granted private devices.](../_static/diagrams/how-it-fits.svg)

- In the container, `127.0.0.1:8181`, `8182` and `8183` relay to the HTTPS,
  GitHub and GitLab brokers' sockets in `/egress`. The TCP relay instead adds
  granted addresses to the container's loopback and redirects them to a
  listener the host holds. See [](security-model.md).
- Tokens stay in the host keyring and the brokers add them to each request
  ([GitHub](../how-to/github-access.md), [GitLab](../how-to/gitlab-access.md)).
  The exception is a GitHub `readonly` token you choose to share with the pod.
- The window runs in its own network namespace. Its only connection into the
  container is T3's port, through `podman exec` into the inspected container.
- The launcher checks the container's configuration and mounts before every
  start. [`t3-pod status`](#project-status) lists what is in force.
