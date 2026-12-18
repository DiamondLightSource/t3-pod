# Release acceptance tests and results

## Run on the host

Use a disposable, unprivileged account without credentials on an x86-64
Linux host outside any sandbox. Install local rootless Podman, Git, uv,
nsenter, ip and nft. Check that `podman unshare true` works. Run from
the root of a trusted checkout on a writable, executable filesystem.
Building the workspace image needs registry, package and tool downloads.
The tests also need GHCR for the devcontainer, npm for the pinned
devcontainer CLI and PyPI for the verifier.

```bash
uv run --locked t3-pod build
podman pull ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute
mkdir -p build/acceptance
T3_POD_TEST_HOST=1 uv run --locked python -m pytest -o addopts='' -v tests/host_acceptance.py \
  --junitxml="build/acceptance/$(git describe --always --dirty --tags).xml"
```

This file is opt-in. Normal pytest runs do not start the host suite.
It uses temporary projects, launcher state and synthetic provider files.
It makes no GitHub grants or paid model calls. It starts T3 via the foreground
launcher and uses control sockets and attached commands. It removes its
test workspaces and thread volumes on normal teardown. Image layers,
download caches and build tags can remain. No desktop is required.

The default host run covers 16 cases. Export either variable below before
running pytest to include the extra checks in the same report.

- `T3_POD_TEST_APT=1` installs cowsay inside a disposable devcontainer and
  checks that it survives a restart.
- `T3_POD_TEST_LAN=1` runs the [TCP smoke test](run-tests.md) in both
  devcontainer profiles. Use a trusted, isolated test network. It opens
  temporary unauthenticated listeners on the workstation's LAN address and
  substitutes that address for a device in the test process. The devcontainer
  must have ssh, telnet and nc. This checks client connectivity to fixtures,
  not authentication or routing to a real DLS device.

Review failure output for sensitive details before sharing reports.
Archive each XML report with the release's test artifacts. The suite records
the launcher version, checkout commit, image ID and Podman version. Compare
cases by name and profile on the same host. Investigate a previous pass
becoming a failure. Mark a missing or skipped case as unverified. Add a
dated section below for each release, including any manual results. Keep
raw logs, tokens, sign-in links and account names out of this page.

## 0.2.1 — 17 December 2026

Manual check of the prebuilt image on RHEL 8 before release. It passed in
default and strict modes. The automated host suite was not repeated for 0.2.0
or 0.2.1.

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| Preview browser in the dedicated image | Pass | On an earlier build, the panel opened, reopened, took typing and loaded a workspace server and `https://example.com`. Chrome ran as uid 1000 with its sandbox on. Downloads worked in the release. |
| GitHub broker against browser requests | Pass | On the earlier build, `gh` and Git reads worked and requests with a browser's `Origin` header were refused. |
| Preview browser in devcontainers | Unverified | Not supported yet, see [issue 66](https://github.com/DiamondLightSource/t3-pod/issues/66). |
| `glab-auth --internal` with a real private GitLab | Unverified | Tested only with mocked DNS and keyring. |

The record doesn't list which other 0.2.0 and 0.2.1 features were tried by
hand.

## 0.1.2 — 17 December 2026

Manual checks for tag `0.1.2` (`0cfe6cc`) on a DLS RHEL 8 workstation with
enforcing SELinux. The automated host suite was not repeated for this release.

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| Upgrade from 0.1.1 | Pass | The container was recreated and threads survived. `readonly` and the remembered extra profile were granted again. |
| Launch with `SSL_CERT_FILE` unset | Pass | GitHub reads worked. The launcher listed the access changes, asked first and said why it recreated the container. |
| Close the window, then `t3-pod window` | Pass | The session kept running, with `t3-pod shell` attached. |
| Copy and paste with a host terminal | Pass | Both directions. |
| `t3-pod verify`, `--dedicated` | Pass | 28 of 28 checks. |
| `t3-pod verify`, `--dedicated --strict` | Pass | 32 of 32 checks, as uid 1000 with no capabilities. `apt-get install` was refused and the container was removed at exit. |
| `t3-pod verify`, `--dedicated --isolated --no-gh-auth` | Pass | 28 of 28 checks. No GitHub profiles, host logins, history or settings. |
| Withdraw and restore GitHub grants | Pass | API requests got a 403 after `--remove` and worked again after `--grant`, without a relaunch. Whether T3 kept showing cached data was not recorded. |
| Decline extra GitHub grants | Pass | Only `readonly` was granted, T3 loaded issues and PRs, and the extra profile was offered again at relaunch. |
| Withdraw and restore HTTPS | Pass | New connections got a 403 during `--deny-all`. After `--reset` agents replied again. Connections already open were not tested. |
| Agents writing to GitHub | Pass | With only `readonly`, Claude and Codex posted nothing and asked for write access, but neither gave the host command. With a write grant, each posted exactly one comment. |
| Claude and Codex delegating to each other | Pass | A Claude thread started a Codex child, which started a Claude child, in Auto mode with no approval prompts or blocked commands. |
| Chart in a T3 thread | Pass | Rendered in the window. |
| Shared appearance | Pass | Two dedicated projects and a devcontainer followed the shared defaults. A project's own theme took priority until removed. The record doesn't give the version for the devcontainer check. |
| Embedded preview browser | Unverified | Unavailable in this version. |
| First run by a new user | Unverified | Not yet done. |

## 0.1.1 — 17 December 2026

First automated host run, for tag `0.1.1` (`9a9896e`) with the published
workspace image, Podman 4.9.4 on RHEL 8. All 12 default cases passed.
The b8 desktop and live account checks below were not repeated.

| Repeatable check | Result | Notes |
| --- | --- | --- |
| 12 default cases | Pass | Includes `test_verify` in all four profiles. |
| `test_apt` | Pass | Passed on a rerun by itself. The first attempt timed out after 300 seconds, cause not established. |
| `test_lan` | Unverified | Skipped in both profiles. Needs an isolated test network. |

### EPICS with host Phoebus

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| Channel Access over `t3-pod forward` | Pass | Phoebus in the ec-phoebus container on the host read and wrote PVs from a soft IOC in a dedicated workspace, following the [TCP steps](#epics-ca-tcp). Revoking the forward disconnected both PVs. The IOC kept running. |
| PV Access, CA gateway, multiple IOCs | Unverified | See [issue 33](https://github.com/DiamondLightSource/t3-pod/issues/33). |

### RHEL 8 with enforcing SELinux

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| `tests.deployment --require-selinux` | Pass | SELinux enabled in Podman and enforcing. File ownership, isolated network, proxy loss and the confined headless browser passed, with the project on local scratch storage. |
| GitHub profiles in the host keyring | Fail | `gh-auth --saved`, `gh-auth --add readonly` and the automatic `readonly` grant fail with the libsecret 0.18 in RHEL 8. `--grant` works. Fixed in 0.1.2 by [PR 92](https://github.com/DiamondLightSource/t3-pod/pull/92). |
| SELinux audit denials | Pass | 16 distinct denials were logged that day, nearly all from snapd. None came from t3-pod, Podman or the browser. |
| SSH to another workstation | Partial | Over `t3-pod tcp --grant`, the banner arrived, the host key matched and the login stage was reached. Ungranted ports and a neighbouring address were refused. Revoking dropped the open connection. No full login was tried. |
| Telnet | Unverified | Neither Telnet nor the automated `test_lan` has been run on site. |
| Site GitLab | Pass | `tests/gitlab_smoke.py` refused reads before the grant, passed all its checks during it, including refusing an ungranted profile, and refused reads again after removal. Unlike the [DLS guide](dls.md), this used a personal read-only token, the everyday host account and an existing project. |

## 0.1.0b8 — 16 December 2026

Manual desktop baseline for tag `0.1.0b8` (`93f3dba`), with T3 0.1.16.
These were interactive checks on one workstation before the automated
suite existed. The test names identify the closest repeatable checks.
A pass here does not establish coverage on another OS or architecture.

| Repeatable check | Result | Observed on b8 |
| --- | --- | --- |
| `test_verify` | Pass | Dedicated and devcontainer workspaces in default and strict modes. Strict devcontainer ran as uid 1000 and could edit the project. |
| `test_build_approval` | Pass | Changed Dockerfile or untracked context file blocked unattended launch. Ordinary source edits outside the context did not. Dockerfile change recreated the kept container. |
| `test_siblings` | Pass | Sibling readable, write refused, explicit writable parent allowed the edit, removing it restored protection. |
| `test_stop` | Pass | Duplicate launch refused, shell attached, explicit stop ended window and shell. Relaunch reused the container. |
| `test_reset` | Pass | Rebuild removed installed software. T3 retained terminal history. |
| `test_apt` | Pass | Installed cowsay in default devcontainer and used it after relaunch. |
| `test_forward` | Pass | Host reached a service in the pod and access stopped after withdrawal. |
| `test_reverse` | Pass | Refused before grant, HTTP 200 during grant, open connection ended and new connection refused after revoke. Host service still answered locally. |
| `test_policy_isolation` | Pass | Agents-only allowed fresh agent replies. Denying HTTPS in one workspace left another working. Reset restored access. |
| `test_provider_profiles` | Pass | Named profiles persisted independently. Deliberate sharing reused CLI logins with separate project files and history. The automated test uses synthetic profiles. |
| `test_lan` | Unverified | SSH connected but closed before a server banner arrived. Telnet was not tested. Loopback forwarding exercises a different path. |

### Desktop and live accounts

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| Desktop lifetime | Pass | Closing the window kept an attached host shell alive. Exiting the last shell ended the session. |
| External links | Pass | PR and issue panels, host handoff, terminal and sign-in links, Linked Items right-click. |
| Claude and Codex login | Partial | Individual sign-ins worked. Cancelling one Claude attempt left the other usable. With overlapping Codex attempts the first failed and the second succeeded. Cause unknown. |
| GitHub | Partial | Native issue and PR reads worked. Withdrawal blocked new shim token lookups. Native reads continued until a restart without grants. Live re-grant worked. Settings still reported GitHub unavailable. |
| Embedded preview | Unverified | [Issue 66](https://github.com/DiamondLightSource/t3-pod/issues/66) was open. The external browser is separate. Fixed in 0.2.1 for the prebuilt image, not for devcontainers. |
| DLS deployment | Unverified | Not tested on b8. See the 0.1.1 site results above. |
