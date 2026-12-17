# Reach devices over TCP

By default the workspace reaches nothing but the HTTPS broker. To let it use
TCP to an approved device or internal host, such as `ssh` and `telnet` to a
motion controller or an IOC's asyn and StreamDevice ports, grant its
address. Clients and IOC startup scripts work unchanged: they connect to the
device's real address or name, and the host makes the connection.

## Forward a workspace server to the host

From a host terminal in the project, publish a preview listening on the
workspace's `127.0.0.1:8000`, list forwards and withdraw it:

```bash
t3-pod forward 8000:18000
t3-pod forward
t3-pod forward --revoke 8000:18000
```

Open `http://127.0.0.1:18000` on the host. Omit `:18000` to use port
8000 on both sides. For a remembered launch option, use
`--forward 8000:18000` (repeatable). Nothing is discovered automatically.
Any local process on the host can connect. Any workspace process can take
over the port if the server exits. Revoke the forward when finished.

Use a separate browser profile for previews you don't trust. Cookies for
`127.0.0.1` can be sent to servers on other ports, including your preview.
Keep the client write side open while waiting for a reply. The forward's
socat process can exit shortly after a half-close.

## Grant a host service to the workspace

Use the same port on both sides. For example, to reach a local model server:

```bash
t3-pod tcp --grant 127.0.0.1:11434
t3-pod tcp --revoke 127.0.0.1:11434
```

At launch use `--allow-ip 127.0.0.1:11434`. Only the literal address with
one explicit port per grant works. All workspace processes can use whatever
listens there, even if the host service changes. Avoid privileged APIs,
including container engines on custom ports.

Both directions bind IPv4 loopback only. A busy listening port fails.
Ports 2375, 2376 (container APIs), 3773 (T3), 8181, 8182 and 8183 (brokers)
are reserved. A reverse grant cannot overlap either end of a forward.
Revoking closes existing connections. See [saved launch options](remember-launch-options.md)
for which changes survive a restart.

## Grant a private address at launch

Give `--allow-ip` once per grant. Each grant is a private IPv4 address, a
CIDR range or a host name, optionally followed by a comma-separated list of
TCP ports. Without ports, every TCP port at that address is granted.

```bash
t3-pod --allow-ip pmac-01 --allow-ip 172.23.10.0/24:22,23
```

The host resolves names and checks grants on every launch. The summary
lists grants, resolved addresses and port forwards on first launch, when
access changes or with `--show-access`. A plain relaunch reuses saved
grants even if a name resolves to a different allowed address.

Live changes last for the desktop session. Foreground
launches can [save changes at exit](remember-launch-options.md).

## Grant and revoke during a session

From a **host** terminal, list, add or withdraw grants for the running
project with the same syntax:

```bash
t3-pod tcp --project "$project"
t3-pod tcp --project "$project" --grant pmac-02:22,23
t3-pod tcp --project "$project" --revoke 172.23.10.0/24:22,23
```

Revoke a grant exactly as it is listed (ports in any order). Revoking closes
the grant's open connections at once, unless another grant still covers
them.

## In the workspace

```bash
ssh pmac-01
telnet 172.23.10.5
```

- A host name is resolved on the host when it is granted, and written to the
  workspace's `/etc/hosts`; there is no DNS in the workspace. Use the name as
  granted: `pmac-01` does not also grant `pmac-01.diamond.ac.uk`. Re-grant a
  name to pick up a new address.
- Each granted address answers inside the workspace. An ungranted port on a
  granted address refuses the connection; an ungranted address has no
  route.
- The connection leaves from the host with the host's network identity, so
  the device sees the workstation's address.
- HTTPS clients use the broker by default, which refuses private addresses.
  Bypass it for a granted device, for example
  `curl --noproxy pmac-01 https://pmac-01` or `NO_PROXY=pmac-01 <command>`.
- Up to 64 connections are relayed at once; more are closed at once. After
  a client closes or half-closes its side, the device has 30 seconds to
  finish its reply.
- Only TCP over IPv4. UDP searches and beacons do not cross the relay.

(epics-ca-tcp)=
## Read an EPICS Channel Access PV over TCP

Use a disposable IOC with a known PV (here `T3:TEST`) and a free, fixed
TCP port. The IOC must accept CA searches over TCP and serve the PV on
the same endpoint. **The relay allows writes** if the server does. Enforce
read-only access and PV restrictions at the IOC or CA gateway before
sharing it. Any local host process can use a forward and any workspace
process can use a grant.

For either direction, start the test IOC in a separate shell with these
settings so it listens on loopback and sends no beacons to site addresses.

```bash
export EPICS_CAS_INTF_ADDR_LIST=127.0.0.1 EPICS_CAS_SERVER_PORT=15064
export EPICS_CAS_AUTO_BEACON_ADDR_LIST=NO EPICS_CAS_BEACON_ADDR_LIST=''
export EPICS_CA_AUTO_ADDR_LIST=NO EPICS_CA_ADDR_LIST=''
```

For a host client, run the IOC inside the workspace. Run these commands
on the host in the project directory.

```bash
t3-pod forward 15064
EPICS_CA_AUTO_ADDR_LIST=NO EPICS_CA_ADDR_LIST='' \
  EPICS_CA_NAME_SERVERS=127.0.0.1:15064 caget -w 10 T3:TEST
t3-pod forward --revoke 15064
```

For Phoebus on the host, put the forwarded endpoint in the `settings.ini`
passed with `-settings`, then restart Phoebus. A Phoebus container needs
host networking to reach the host's loopback.

```ini
org.phoebus.pv.ca/name_servers=127.0.0.1:15064
```

Phoebus still broadcasts searches on the host's networks, so it could find
and write to a real PV with the same name. Use PV names unique to the test.

For the opposite direction, run the IOC on host loopback instead. On the
host run `t3-pod tcp --grant 127.0.0.1:15064`, run the same `caget` command
with all three variables **inside the workspace**, then run
`t3-pod tcp --revoke 127.0.0.1:15064` on the host.

The [EPICS client settings](https://docs.epics-controls.org/en/latest/ca-ref/configuration.html)
used with `caget` disable automatic and explicit UDP search destinations and select TCP
name servers. Clients that rely on broadcast will not work.
[CA search](https://docs.epics-controls.org/en/latest/internal/ca_protocol.html)
returns a server address and port. The client opens or reuses a TCP circuit
to that endpoint. The relay does not rewrite search replies.

- Keep the same port on both sides. Check the actual IOC port, since a
  second IOC may get a dynamic one. A host forward cannot make an advertised
  private workspace address reachable. For multiple IOCs consider a CA
  gateway that serves the PVs itself on one forwarded loopback endpoint.
- For a workspace client using an approved private name server, grant its
  TCP port **and** each distinct returned IOC address and TCP port with
  `t3-pod tcp --grant`. A name server alone grants no additional access.

To repeat the local check from the source tree:

```bash
T3_TEST_EPICS=1 uv run --locked --with aioca python -m pytest tests/test_epics.py
```

This reads a synthetic PV through both relay directions using an EPICS
Base soft IOC and aioca (libca). Two loopback addresses stand in for
Podman namespaces. It does not test `caget`, the launcher CLI, a gateway, private
networks or Phoebus. PV Access and X11 remain outside this example
([t3-pod#33](https://github.com/DiamondLightSource/t3-pod/issues/33)).

## How it works

The workspace has loopback only and no network capabilities. For each private grant
the launcher, from outside and through Podman's own user namespace
(`podman unshare nsenter`), adds the approved addresses to the container's
loopback interface and an nftables redirect that sends TCP for them to one
listener. The host created that listener in the container's network
namespace and keeps it: no process in the workspace relays the traffic. For
each connection the host reads the original destination, checks it against
the current grants and connects. The rules are set again at every start of a
kept container.

The host needs `nsenter`, `ip` and `nft`, as on RHEL 8 and most
distributions.

## Risks

Any process in the workspace can exchange arbitrary bytes with every granted
address and port. A proxy, jump host or other forwarding service at a
granted address could give wider access. Grant the narrowest addresses and
ports that the work needs.

For private devices, the following restrictions apply. Every address of a grant, or
that its name resolves to, must lie in a private (`10.0.0.0/8`,
`172.16.0.0/12`, `192.168.0.0/16`), shared (`100.64.0.0/10`), IETF
(`192.0.0.0/24`), benchmarking (`198.18.0.0/15`) or documentation range.
Public, loopback, link-local, multicast and reserved addresses are refused;
public hosts stay with the [HTTPS allowlist](https-policy.md).

Private grants exclude the workstation's own services: a single address or name
that is one of the host's interface addresses is refused, and a granted range
that contains the host still never connects to the host's own addresses,
checked again for each connection, including addresses gained later such as
from a VPN. These grants are separate from the HTTPS allowlist: they do not
open the broker to private addresses, and HTTPS rules do not open TCP
grants. See
[](../explanations/security-model.md).
