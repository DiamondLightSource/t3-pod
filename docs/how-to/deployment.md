# Test a new site or host type

Run on an isolated test host as the intended ordinary user. Use local
Podman, a trusted matching image, a Chromium browser
and a synced development checkout. Use a disposable account with no
credentials or existing sessions. Do not point these tests at equipment.
Prepare the versioned image with `uv run --locked t3-pod build` before
the offline checks. The probe verifies its label and runs by image ID.
From the checkout run

```bash
podman version
podman unshare true
uv run --offline --locked pytest tests/test_proxy.py
uv run --offline --locked python -m tests.deployment
```

The Python probe exits nonzero on a failed assertion. It overrides the
image entrypoint and uses temporary directories, without launching T3 or
mounting provider state. It leaves the normal launcher's automatic optional
`.env` handling unchanged.

- Check that rootless Podman runs the default profile (root mapped to the
  user, with the six capabilities and `no-new-privileges`), reads a host
  file and returns a host-owned file with the expected group. Repeat the probe with
  `--project-parent /path/to/scratch` on each proposed filesystem. Keep
  `TMPDIR` on a short local path for the browser sockets. The broker
  sockets live in `$XDG_RUNTIME_DIR/t3-pod/<key>`. Check subordinate UID/GID allocations, ACLs,
  group inheritance and network filesystem mapping on failures.
- The container must see only loopback. Its socat relay must receive a
  marker through a read-only socket directory and return EOF or reset on
  the next request after the fixture broker disappears. This exercises
  new connections, not revocation of established tunnels.
- The window preflight uses temporary host listeners to check that the
  relay works while unrelated host TCP and UDP ports are unreachable via
  loopback and the host address. Headless Chromium must then execute a
  page through the relay using a fresh profile. Separately verify the
  intended graphical desktop and browser sandbox on the test host.
- Containers run with `label=disable`. Enforcing SELinux otherwise
  denies `container_t` connecting to the host broker sockets, and
  relabelling the bridge does not help. The container therefore runs as
  `spc_t`, unconfined by SELinux and without MCS separation from the
  user's other containers. It relies on the user namespace, the
  profile's capabilities, `no-new-privileges` and no network, as on hosts
  without SELinux. The probe still records the SELinux mode; add
  `--require-selinux` to fail unless Podman SELinux is enabled and the
  kernel reports `enforce=1`. Record `getenforce` and check that project
  writes and broker sockets work under enforcing mode. Avoid relaxing
  enforcement or recursively relabelling shared trees, which would
  affect other software on the host.

## Review site egress before rollout

The proxy tests substitute DNS answers and route tables. A globally
addressed instrument on a specific IPv4 route is rejected. With only a
default route the same answer passes. A routing change can therefore
change the decision for the next tunnel. The broker checks the CONNECT
name but cannot distinguish tenants inside an approved tunnel to shared
hosting. An allowed public relay can also forward traffic elsewhere.

Have the network owner inventory internal prefixes including global
addresses and enforce denies at the broker's egress firewall or upstream
gateway, including VPN and default paths. Restrict DNS and review its
logging and disclosure risks. Use narrow approved names and dedicated
endpoints or a site gateway enforcing tenant and application policy.
Revalidate after routing or hosting changes. Keep device access closed
pending separate approval of explicit destinations and protocols.

## Evidence

Local development run on Ubuntu 26.04 with rootless Podman 5.7.0 passed
the temporary bind, socket loss, namespace and headless Chrome checks.
Podman reported SELinux disabled. Synthetic tests indicate policy limits
only.

**Deployment record — DLS/RHEL partly verified.** On a DLS RHEL 8
workstation with rootless Podman 4.9.4 and enforcing SELinux, the host
acceptance suite and the deployment probe passed for 0.1.1, with containers
using `label=disable`. None of the 16 distinct SELinux denials logged that day
came from t3-pod, Podman or the browser. The T3 window, reopening it, and copy
and paste worked by hand with 0.1.2. See the [results](acceptance.md). The
desktop link checks below and the network owner's review are outstanding.

For each deployment keep a separate dated record with the revision, image
digest, OS and kernel, Podman and browser versions, filesystem and mount
policy, SELinux mode and AVC review, individual probe outcomes, desktop
result, network owner’s control review and unresolved exceptions. Keep
sensitive infrastructure details in site records.

## Check desktop links

With a desktop browser and `xdg-open` installed, ask for a Markdown link
to [the Python documentation](https://docs.python.org/3/)
in a T3 reply. Use an ordinary external link, then test T3's native issue
and PR controls separately.

1. Click the link, then try Ctrl-click, Shift-click, middle-click and Tab
   followed by Enter. Each should open one copy in the default browser.
   Watch for a confined popup or focus jump. T3 should stay paired.
2. Check internal navigation, previews and native issue and PR actions.
   Internal actions should stay in T3. Test an external “View on host”
   link separately. It should open once in the desktop browser.
   Copying the address should leave both windows unchanged.
3. Click the PR number's external button. In Linked Items, right-click
   the link and select **Open in desktop browser**, then repeat with
   **Copy link address**. Check that ordinary clicks still open the panel.
4. Print the documentation URL in the integrated terminal and Ctrl-click
   it. Test **Open browser** in a sign-in dialog. Expect one desktop tab
   per activation and no confined popup. Keep sign-in addresses, codes
   and tokens out of recordings and reports.
5. Run `t3-pod shell` in a host terminal and leave it open, as the session
   stops when nothing is attached. Close T3 and reopen with `t3-pod window`
   in the same project.
   Repeat the click and pairing checks. Record the Chromium version,
   desktop and any popup, distinguishing script-created windows from
   ordinary links.
