# Run the DLS site tests

For maintainers checking t3-pod on a DLS test workstation. To use t3-pod at
DLS, see [](use-at-dls.md).

Run only with site approval on an isolated test network without equipment.
Keep a private [deployment record](deployment.md) per run.
Mark each stage **PASS** for all expected results, **SKIP** with the
missing prerequisite, or **FAIL** for any unexpected result. Stop on
failure and clean up. A skip leaves acceptance pending.

## RHEL and network preflight

Follow the deployment setup as a disposable ordinary user
on the target RHEL release. Have the network owner review internal prefixes,
VPN and default routes, DNS and shared hosting against the
egress requirements in that guide.
The proxy fixtures exercise route and tenant limits offline. They cannot
prove firewall coverage. Set `scratch` to an existing directory on each
proposed filesystem.

```bash
getenforce
podman unshare true
uv run --offline --locked pytest tests/test_proxy.py tests/test_gitlab.py
uv run --offline --locked python -m tests.deployment --require-selinux --project-parent "$scratch"
```

Require Enforcing, successful ownership, isolation, proxy loss and browser
checks, desktop confirmation and site review of SELinux audit denials
during the run. Record the container's disabled labelling exception.

## Synthetic SSH and Telnet

Only proceed on an isolated RFC 1918 LAN with permission to bind three
temporary listeners. Use an executable checkout. Before isolating the
network, stage both the image specified in `tests/relay_smoke.py` and
`~/.cache/t3-pod/devcontainer-cli-0.92.0.tgz` for the account running
the test. If the archive is missing, the launcher contacts npm even
when uv runs offline.

```bash
uv run --offline --locked python -m tests.relay_smoke devcontainer default
```

Require all checks including SSH banner recognition, Telnet echo,
ungranted port refusal and live revocation. The fixture temporarily mocks
the host-address guard inside the test. This checks neither SSH login nor
equipment compatibility. Confirm the test exits and the listeners close.

## Private GitLab

Use a fresh disposable host account with a desktop keyring, no saved
profiles and a private fixture repository with HEAD, issues enabled and
zero issues. Install t3-pod and prepare its matching image under that
account. Rootless Podman images are per user. Copy only `tests/gitlab_smoke.py` into an empty project.
Use the same project directory in two host terminals. Set `host` to the
approved lowercase GitLab DNS name in both. In the first start
`t3-pod shell --allow "$host"`. In the pod set `host` again and set
`repo` to the fixture path (e.g. `group/fixture`).

1. In the pod run `python3 -I gitlab_smoke.py denied "$host" "$repo"`.
2. In the second terminal follow [self-managed GitLab](gitlab-access.md)
   to add and grant only `readonly` for that host. Use `--internal-ip` with
   the independently confirmed private address and a short-lived
   fixture-only token with `read_api` and `read_repository`. Enter it only at the hidden host prompt.
3. In the pod run `python3 -I gitlab_smoke.py granted "$host" "$repo"`.
   Require the ungranted profile to receive HTTP 403 and both reads to pass.
4. On the host run `t3-pod glab-auth --host "$host" --remove readonly`.
   Repeat step 1 in the same pod. Require no grants and HTTP 403 again.

Even on failure, withdraw any grant, exit the shell, delete the saved test
profile and revoke the token in GitLab. Record only the phase and check
outcomes. Keep tokens, command traces, site addresses and responses out of
reports.
