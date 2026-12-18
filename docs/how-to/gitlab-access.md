# Give a workspace GitLab access

Use the same [desktop keyring prerequisites](github-access.md) as GitHub.
From the project directory on the host, save a short-lived `glpat-` token
at the hidden prompt, then grant it to the running session. The default
host is `gitlab.com`. Saving checks the format offline. GitLab checks
permissions on use.

```bash
t3-pod glab-auth --add readonly
t3-pod glab-auth --saved
t3-pod glab-auth --grant readonly
t3-pod glab-auth --list
```

**Every workspace process can use every grant.** Limit the token to the
projects and operations needed. Use `read_api` and `read_repository` for
reads. The broker blocks pushes for the exact name `readonly`. For pushes,
grant a separate profile such as `edit` with `write_repository`.

Inside the pod, use the bundled `glab` client with HTTPS remotes.

```bash
glab list
glab api projects/group%2Fsubgroup%2Frepo/merge_requests
glab api projects/123/issues/7
glab git fetch origin
glab --profile edit git push origin HEAD
```

Use a project ID or encoded path to read its `issues`, `merge_requests`
and `pipelines` collections or individual items. The broker refuses project
details because GitLab can include a runner registration token in the
response. Lists return the first page. Git requests must fit within 32 MiB.
The host adds credentials after checking the destination and follows no
redirects. Native T3 integrations use their own authentication.

(self-managed-gitlab)=
## Self-managed GitLab

Specify the exact DNS name on each host command and use `--hostname` in
the pod. The [live HTTPS policy](https-policy.md) must permit the name.
Public destinations use the usual public IPv4 and route checks. For a
private instance, add `--internal` when granting access. Replace the example
name below.

```bash
t3-pod glab-auth --host git.example.org --add readonly
t3-pod glab-auth --host git.example.org --grant readonly --internal
# In the pod
glab --hostname git.example.org api projects/123/issues
```

`--internal` looks the name up on the host, then prints and pins its address.
It needs a single RFC 1918 IPv4 address, and refuses a public one because that
needs no pin. This trusts the host's DNS when you grant. To be stricter, confirm
the address independently and replace `--internal` with
`--internal-ip 10.20.30.40`, using your own address.

Every IPv4 answer must match the pinned address on every request. If the
address changes, requests fail until you grant again.
The pin permits a private network route but excludes the host's own
addresses and individual /32 routes. The host must trust the certificate
for the DNS name on port 443. This grants no general CONNECT or TCP access.

## Withdraw access

On the host, include the same `--host` for a self-managed instance.

```bash
t3-pod glab-auth --remove readonly
t3-pod glab-auth --delete readonly
```

Removal closes the grant's connections. All grants expire at session end.
Deleting a keyring entry is separate. Saving the same host and profile again
asks first, then replaces its token for all active grants. Press Enter to keep
the saved token. Revoke the token separately in GitLab.
