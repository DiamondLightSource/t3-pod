# Control outbound HTTPS

The container has loopback only. Applications that support `HTTPS_PROXY`
can request a tunnel to a public IPv4 destination on port 443 by default. To narrow
this to specific DNS names at launch, use an allowlist. Loopback is in
`NO_PROXY`, so local servers such as T3's own are reached directly.

```bash
t3-pod shell --project "$project" \
  --allow github.com pypi.org files.pythonhosted.org
```

Quote wildcard entries such as `'*.example.org'`. They cover subdomains
only. Add any domains required by your provider. The example above
does not allow agent APIs.

To grant a different port use an exact name, for example
`--allow example.org example.org:8443`. This permits both 443 and 8443.
A bare name or wildcard covers only 443. A port-qualified name covers
only that port. Ports 22 and 23 remain blocked. Each tunnel still requires
public IPv4 answers and passes the same route checks. CONNECT carries
arbitrary bytes, so grant only trusted services. Plain HTTP proxy requests
are refused.

## Change the policy of a running workspace

From another host terminal, inspect or change a running workspace without
restarting T3. Each command prints the resulting policy.

```bash
t3-pod https --project "$project" --list
t3-pod https --project "$project" --set github.com api.github.com '*.example.org' dev.example.org:8443
t3-pod https --project "$project" --remove '*.example.org'
t3-pod https --project "$project" --deny-all
t3-pod https --project "$project" --reset
```

`--set` replaces the entire list and can widen access. Use ASCII DNS names.
Matching ignores case. A wildcard matches one or more complete labels
below its suffix, excluding the suffix itself. `--remove` requires existing
entries and removes whole rules. Another matching wildcard still grants
access. To narrow unrestricted access, first use `--set` or `--deny-all`.
Removing the last rule denies all destinations. Invalid changes leave
the previous policy in force. `--reset` restores the launch list, including
unrestricted public IPv4 if launched without `--allow`.

Live changes last for the desktop session. Foreground launches can
[save changes at exit](remember-launch-options.md). The
control socket lives outside the container mounts. CONNECT and GitHub
share the policy. Withdrawal
shuts down affected upstream sockets, including
open tunnels. Interrupted GitHub downloads may be partial even when the
response began with a success status. Already sent data and completed
actions cannot be recalled.
In-progress DNS lookups or connection attempts may finish. Changes leave
GitHub grants intact, so restoring access can reactivate their use.
Use the host `verify` command for the current PyPI expectation. Running
`verify-sandbox` directly inside the container uses the launch expectation.

See [](../explanations/security-model.md) for how the broker checks
destinations and what an allowlist cannot prevent.
