# Reach devices over TCP

By default the workspace reaches nothing but the HTTPS broker. To let it use
TCP to an approved device or internal host, such as `ssh` and `telnet` to a
motion controller or an IOC's asyn and StreamDevice ports, grant its
address. Clients and IOC startup scripts work unchanged: they connect to the
device's real address or name, and the host makes the connection.

## Grant at launch

Give `--allow-ip` once per grant. Each grant is an IPv4 address, a CIDR
range or a host name, optionally followed by a comma-separated list of TCP
ports. Without ports, every TCP port at that address is granted.

```bash
t3-pod --allow-ip pmac-01 --allow-ip 172.23.10.0/24:22,23
```

The launch summary lists each grant before you approve the launch, with the
addresses that a host name resolved to on the host. Grants last for the
session; the next launch has only the grants you give it.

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
- Only TCP over IPv4. UDP, including EPICS Channel Access name searches, is
  not covered ([t3-pod#33](https://github.com/DiamondLightSource/t3-pod/issues/33)).

## How it works

The workspace has loopback only and no network capabilities. For each grant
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

The host refuses its own interface addresses, loopback, link-local,
multicast, reserved and `0.0.0.0/8` destinations, and any range or host name
that overlaps them, so a grant cannot expose the workstation's own services.
Own addresses are checked when a grant is made: an address the host gains
later, such as from a VPN, is not refused for existing grants. These grants are separate
from the [HTTPS allowlist](https-policy.md): they do not open the broker to
private addresses, and HTTPS rules do not open TCP grants. See
[](../explanations/security-model.md).
