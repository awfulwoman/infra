# Tailscale Edge Isolation: public01

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking. Do the
> phases in order. Phase 1 removes every dependency on tailnet egress from
> `public01`. Phase 3 is the cutover that makes the guarantee true. Do not apply
> the policy before Phase 1 is complete, or the egress dependencies break.
>
> **Status:** Plan only. Nothing here has been implemented.
>
> **Tracking:** `awfulwoman/meta#40` — "Tailscale ACL: replace default allow-all
> with scoped grants" (moved from `awfulwoman/infra#275` on 2026-12-06).

**Goal:** If `vps-hetzner-public01` is compromised — root on the host, every
container, every secret it holds — the attacker cannot initiate a connection to
any other device on the tailnet, cannot reach the home LAN through the exit
node or a subnet route, and holds no credential that grants access elsewhere.
The rest of the tailnet keeps working: Ansible, Gatus, DNS, log shipping that
remains, user access, and the nightly Semaphore runs.

**Source:** `awfulwoman/meta#40`; inventory taken from this repository on
2026-12-06.
The live policy was last recorded in the issue as a single catch-all:

```json
{ "grants": [{ "src": ["*"], "dst": ["*"], "ip": ["*"] }] }
```

**Tech stack:** Tailscale grants (HuJSON policy file), Tailscale API, Ansible,
Semaphore, Docker, `iptables`/`nftables`.

---

## Why meta#40 is on the critical path

Tailscale grants are additive: a packet is allowed if *any* grant allows it.
There is no deny rule. You cannot add "public01 may not reach X" beside the
catch-all. To exclude one node, the catch-all has to go, and everything that
currently relies on it has to be enumerated. That is meta#40.

The same change gives the estate its first real internal boundary. The
acceptance criteria in meta#40 (inventory first, `tag:infra` for infra-only
services, fetch-and-diff before every push) are the prerequisites for this
plan, not a separate project.

## Threat model

**Assumed attacker:** root on `public01`, control of `tailscaled` there, every
secret in its filesystem and container environment, and the ability to run any
client tool. They cannot forge another node's WireGuard identity: the node key
is bound to `100.80.2.1`.

**In scope:**

- Tailnet-initiated connections from `public01` to any other tailnet device.
- The exit-node path: `public01` selecting `albion` and reaching `192.168.1.0/24`
  through it.
- Subnet routes: none are advertised today; the policy must keep it that way.
- Credentials on `public01` that grant access elsewhere (SSH keys, GitHub
  tokens, the internal wildcard TLS key, OAuth/auth keys, shared passwords).
- Taildrop and Tailscale SSH as side channels.
- Supply chain: a token on `public01` that can write a repository whose CI or
  Semaphore run deploys to the estate.

**Out of scope:**

- Compromise of the Tailscale control plane, a WireGuard or `tailscaled` zero-day,
  or a user device. Those defeat any ACL.
- Internet egress and exfiltration. `public01` is a public host; it can always
  talk to the internet directly. This plan only removes paths *back into the
  tailnet and LAN*.
- Application-layer exploits in services that trusted hosts connect *to* on
  `public01`. Inbound monitoring is a deliberate, limited surface.

## What public01 actually needs

Taken from the playbook and host vars at
`playbooks/hosts/vps-hetzner-public01/core.yaml` and
`inventory/host_vars/vps-hetzner-public01/core.yaml`. Verify the live state in
Phase 0; this table is the candidate list, not proof.

| # | Direction | Flow | Evidence | Decision |
|---|---|---|---|---|
| 1 | in | members → `public01:22` (admin SSH) | plain SSH; `ansible_host: awfulwoman.com` means Ansible uses the public IP anyway | keep, inbound only |
| 2 | in | members/infra → `public01:443` (public sites, Gatus, zfs-api) | `composition-reverseproxy` binds `443:443`; Gatus checks `https://<name>.<infra>` from storage | keep, inbound only |
| 3 | out | `public01` → bertha/deedee `:53` | Tailscale claims `~.` on every enrolled host (`docs/networking.md`); `tailscale_args` is unset here | **remove**: `--accept-dns=false`; netplan already has Hetzner resolvers |
| 4 | out | `public01` → storage `:443` | `composition-logtide-agent` (`logtide.<domain>:443`) | **remove** (D2) |
| 5 | out | `public01` → storage `:514/udp` | `system-logtide-syslog` (`logtide.<domain>:514`) | **remove** (D2) |
| 6 | out | `public01` → homebrain `:1883` | `system-zfs-policy` with `system_zfs_policy_mqtt_enabled: true` (`mqtt.<domain>`) | **remove**, poll instead (D3) |
| 7 | out | `public01` → homebrain `:443` | `composition_webmention_server_ha_webhook_url` from 1Password | **remove**, poll instead (D4) |
| 8 | out | `public01` → itself `:443` | `gts.awfulwoman.com`, `indie.awfulwoman.com`, `webmention.awfulwoman.com` resolving to `100.80.2.1` | keep: `edge → edge` |
| 9 | out | `public01` → internet | GitHub, GHCR, federation, Let's Encrypt is off here, healthchecks.io, apt | not tailnet traffic; unaffected |

Non-dependencies confirmed while writing this plan:

- `client-nfs` is in the playbook but `nfs_mounts` is unset — no NFS client.
- No backup role pulls from `public01`; its ZFS datasets are local to the
  Hetzner volume.
- No Hetzner API token: ACME is off and `infra-public-resources` runs on
  deedee, not here.
- `preflight-onepassword` runs `delegate_to: localhost`; the Connect token is
  not written to the host.
- No Tailscale OAuth client or static auth key is stored on the host.

## Decisions this plan assumes

| # | Decision | Assumed answer | Affects |
|---|---|---|---|
| D1 | Tag model | Add `tag:edge` to `public01`; add `tag:infra` to every other managed host; keep `tag:auto-generated` until re-enrolment | Phases 2, 3 |
| D2 | Edge logs | Strict: stop shipping logs; journal/Docker logs stay local and are pulled on demand. A pull collector is a follow-up | Phase 1.2 |
| D3 | ZFS/MQTT | Disable MQTT on `public01`; Home Assistant polls `zfs-api-vps-hetzner-public01.<infra>` (inbound) | Phase 1.3 |
| D4 | HA webhook | Unset the webmention → HA webhook; HA polls the webmention admin API (inbound) | Phase 1.4 |
| D5 | DNS | `--accept-dns=false` on `public01`; use the netplan resolvers | Phase 1.1 |
| D6 | Application | Manual utility play + reviewed diff; never a nightly auto-apply | Phase 0.4, 3.2 |
| D7 | Internal wildcard | `public01` should not hold the estate's internal wildcard key (related finding, below) | Phase 4.2 |

Change a decision before starting; the affected tasks change with it.

## Target policy

Sketch, not the final file. `public01` has no grant as a source except to
itself. Its normal internet traffic is unaffected: `autogroup:internet` only
governs traffic *through an exit node*, not the host's own default route.

```jsonc
{
  "hosts": {
    "bertha": "100.80.1.1",
    "storage": "100.80.1.116",
    "homebrain": "100.80.1.130",
    "albion": "100.80.2.2",
    "canary-public": "198.51.100.8"
  },
  "tagOwners": {
    "tag:auto-generated": ["awfulwoman@github"],
    "tag:infra": ["awfulwoman@github"],
    "tag:edge": ["awfulwoman@github"]
  },
  "grants": [
    { "src": ["autogroup:member"], "dst": ["tag:infra"], "ip": ["*"] },
    { "src": ["tag:infra"], "dst": ["tag:infra"], "ip": ["*"] },
    { "src": ["autogroup:member", "tag:infra"], "dst": ["autogroup:internet"], "ip": ["*"] },
    { "src": ["autogroup:member", "tag:infra"], "dst": ["tag:edge"], "ip": ["tcp:22", "tcp:443"] },
    { "src": ["tag:edge"], "dst": ["tag:edge"], "ip": ["*"] }
  ],
  "ssh": [
    {
      "action": "check",
      "src": ["autogroup:member"],
      "dst": ["autogroup:self"],
      "users": ["autogroup:nonroot", "root"]
    }
  ],
  "tests": [
    {
      "src": "tag:edge",
      "accept": ["100.80.2.1:*"],
      "deny": [
        "bertha:53", "storage:443", "storage:514",
        "homebrain:1883", "homebrain:443",
        "albion:22", "canary-public:443"
      ]
    },
    { "src": "autogroup:member", "accept": ["tag:infra:*", "tag:edge:*"] },
    { "src": "tag:infra", "accept": ["tag:infra:*", "tag:edge:*"] }
  ]
}
```

Notes:

- The `tests` block is the point. `deny` on `canary-public` proves `public01`
  cannot select an exit node: any public destination would make one available.
  `deny` on `bertha:53` and `storage:443` proves the removed egress stays
  removed after a future edit.
- Verify that `tests` accept tag and `hosts` aliases; if the engine rejects
  them, replace each with the literal `100.80.x.y:port` from that table.
- `autogroup:member` → `tag:infra` keeps user devices working. It also means a
  compromised phone is still game over — that is the next boundary, not this
  one.
- `tag:infra` → `autogroup:internet` keeps exit-node use where it exists today.
  It is deliberately not granted to `tag:edge`.
- `tag:edge` → `tag:edge` covers `public01` reaching its own tailnet address.
  With one edge host it is a self-grant; if a second edge host ever exists,
  review it.
- Tagging also excludes `public01` from Taildrop. Taildrop bypasses ACLs but
  cannot send to or from tagged nodes (Tailscale docs). Do not leave
  `public01` user-owned.

## Phase 0: Baseline and tooling

**Purpose:** Make the change reviewable, testable and reversible.

- [ ] **0.1 Capture the live policy.** Read it via the API
  (`GET /api/v2/tailnet/-/acl`) and commit the exact bytes as
  `tailscale/policy.before.hujson`. Diff it against the issue's 2026-08-07
  snapshot; record any drift. Do not edit live yet.
- [ ] **0.2 Capture the device set.** `GET /api/v2/tailnet/-/devices`, plus
  `tailscale status --json` on `public01`, bertha, storage and camina. Record
  each device's tags and owning user. Confirm in particular whether
  `apple-macmini-m4-16gb-malcolm` and `raspberry-pi4-2gb-pikvm` are tagged or
  user-owned; they were enrolled differently from the OAuth flow.
- [ ] **0.3 Capture egress.** On `public01`: `ss -tnp`, `ss -unp`, `resolvectl
  status`, `tailscale status --json`, `tailscale serve status`, `tailscale
  funnel status`, and the effective `tailscale debug prefs`. Save under
  `docs/snapshots/` if it contains no secrets.
- [ ] **0.4 Add the policy tool.** A new role `network-tailscale-acl` plus
  `playbooks/utility/tailscale-acl.yaml`, run from the control node: read
  `tailscale/policy.hujson`, fetch live, print a diff, run
  `POST /api/v2/tailnet/-/acl/preview` and the policy `tests`, and apply only
  with `-e tailscale_acl_apply=true`. Reuse `network-tailscale-token` for the
  OAuth exchange. Do not add it to any host `core.yaml`; the nightly run must
  never rewrite the policy unreviewed.
- [ ] **0.5 Pin the canaries.** Confirm the current addresses of bertha,
  storage, homebrain and albion in `hosts`; record the public canary used for
  the exit-node test.

**Exit criteria:** A committed before-policy, a device/tag inventory, a live
egress baseline, and a tool that can diff and preview without applying.

## Phase 1: Remove every outbound tailnet dependency

**Purpose:** By the end, `public01` has no reason to initiate a tailnet
connection. Do this while the catch-all is still in place, so an app change
cannot be confused with an ACL change.

- [ ] **1.1 Turn off Tailscale DNS.** Add `tailscale_args: "--accept-dns=false"`
  to `inventory/host_vars/vps-hetzner-public01/core.yaml`. Re-run
  `bootstrap-ubuntu-server` (or `tailscale set --accept-dns=false`) and verify
  `resolvectl status` no longer shows the `~.` Tailscale domain, and that
  `getent hosts logtide.<infra>` still answers from the public zone. Keep the
  netplan resolvers `185.12.64.1/2`.
- [ ] **1.2 Stop the log push.** Remove `composition-logtide-agent` and
  `system-logtide-syslog` from `playbooks/hosts/vps-hetzner-public01/core.yaml`
  (or set their state absent), remove them from `compositions:`, and deploy.
  Verify: no new rows from `public01` in logtide; `journalctl` and
  `docker logs` still work locally. Record the visibility gap in the issue.
  A pull-based collector (storage connects *in* to `public01`) is a follow-up,
  not part of this cutover.
- [ ] **1.3 Stop the MQTT publish.** Set `system_zfs_policy_mqtt_enabled: false`
  for `public01` and deploy. Confirm the timer no longer calls
  `mosquitto_pub` and that the retained discovery/state topics expire or are
  removed. Add the replacement check: Home Assistant polls
  `https://zfs-api-vps-hetzner-public01.<infra>/snapshots` (inbound; no token
  today) and
  exposes the same stale/healthy signal. Gatus already checks that endpoint.
- [ ] **1.4 Stop the Home Assistant webhook.** Unset
  `composition_webmention_server_ha_webhook_url` (make it empty for this host)
  and deploy webmention-server. Add the replacement: HA polls the webmention
  admin API with the existing read token from homebrain (inbound). If the
  polling automation is not ready, accept the temporary loss of "new mention"
  notifications; do not leave the push in place.
- [ ] **1.5 Re-run the Phase 0.3 capture.** Compare. Any remaining outbound
  connection from `public01` to a `100.64.0.0/10` address is a blocker for
  Phase 3. Investigate before proceeding; do not assume it is harmless.

**Exit criteria:** `ss -tnp`/`ss -unp` on `public01` show no established or
listening-side connection to another tailnet device. Logs and ZFS health have
a replacement (or a documented, accepted gap). All services still healthy.

## Phase 2: Tag the estate

**Purpose:** Give the policy something to refer to. With the catch-all still in
place, tag changes cannot change reachability; they only change identity.

- [ ] **2.1 Add the tags to the policy without removing the catch-all.** Add
  `tag:infra` and `tag:edge` to `tagOwners` (owners: `awfulwoman@github`, the
  same as `tag:auto-generated`). Apply via 0.4 and verify the diff is only
  `tagOwners`.
- [ ] **2.2 Tag the infra hosts.** Apply `tag:infra` to every managed host
  except `public01`, keeping `tag:auto-generated`. Use the API
  (`POST /api/v2/device/{id}/tags`) or the admin console. After each:
  - `tailscale status` still shows the device online;
  - Ansible reaches it;
  - Gatus stays green;
  - Semaphore's nightly run is not due.
  Tagging does not normally force re-authentication, but it removes any
  user-based identity. Record the before/after tags per device.
- [ ] **2.3 Tag public01 as the edge.** Set its tags to `["tag:edge"]` only.
  Verify:
  - plain SSH over the public IP still works (Ansible uses `awfulwoman.com`);
  - user devices can still reach `public01:22/443`;
  - `tailscale file cp` from `public01` is refused (tagged nodes cannot use
    Taildrop);
  - `gts`, `indie`, `webmention` and `awfulwoman.com` still serve.
- [ ] **2.4 Make future enrolments match.** In
  `inventory/group_vars/infra/core.yaml`, set
  `tailscale_node_tags: [tag:auto-generated, tag:infra]`; override
  `tailscale_node_tags: [tag:edge]` in `public01`'s host vars. Mint a test key
  for each tag set and confirm the OAuth client may apply it. The tag-owner
  rules for OAuth clients are strict: the requested tag must match the key's
  tags or be owned by one of the authenticating entity's tags. If `tag:edge`
  cannot be minted, add `tag:auto-generated` as an owner of `tag:edge` or tag
  the device through the API instead; do not weaken the tag boundary.

**Exit criteria:** Every server has `tag:infra` (plus `tag:auto-generated`),
`public01` has only `tag:edge`, and a re-enrolment test produces the same tags.
No connectivity change yet.

## Phase 3: Cut over the policy

**Purpose:** The moment the guarantee becomes true.

- [ ] **3.1 Write the final policy.** `tailscale/policy.hujson` from the sketch
  above, with the real `hosts` values and tests. Include the live `ssh` block
  unchanged. Run the diff and preview:
  - all tests pass;
  - `tag:edge → tag:infra` denied on every port;
  - `tag:edge → canary-public` denied (no exit node);
  - `autogroup:member` and `tag:infra` retain their current reach.
- [ ] **3.2 Apply in a quiet window.** Capture `policy.before.hujson` in the
  same run. Apply only the reviewed file. The admin console must run the
  policy `tests` before it saves; if the API path does not, save through the
  console or run the preview first and refuse on any failure.
- [ ] **3.3 Negative verification from public01.** All of these must fail
  (timeout/refused), not merely be slow:
  ```bash
  nc -zvw3 100.80.1.1 53        # bertha DNS
  nc -zvw3 100.80.1.116 443    # logtide
  nc -zvw3 100.80.1.116 514    # syslog (UDP: nc -u)
  nc -zvw3 100.80.1.130 1883   # MQTT
  nc -zvw3 100.80.1.130 443    # HA
  nc -zvw3 100.80.1.116 22     # storage SSH
  nc -zvw3 100.80.2.2 22       # albion
  nc -zvw3 188.245.37.81 22    # public01's own public IP is not a tailnet path
  ```
  Then the exit node and LAN:
  ```bash
  tailscale up --exit-node=raspberry-pi4-4gb-albion   # must not provide internet
  curl --max-time 5 https://ifconfig.me               # must not go through albion
  curl --max-time 5 http://192.168.1.1                # must fail
  tailscale up --exit-node=                            # restore
  ```
  Confirm with `tailscale netcheck`/`tailscale status` that the client is back
  on its own path.
- [ ] **3.4 Positive verification from trusted places.**
  - From storage: `ssh public01`, `curl -k
    https://zfs-api-vps-hetzner-public01.<infra>/snapshots`, Gatus service
    checks green.
  - From the phone/laptop: SSH and HTTPS to `public01` still work.
  - From camina: a full `playbooks/hosts/vps-hetzner-public01/core.yaml` run
    (or a Semaphore `core (local)` run) succeeds. Ansible uses the public IP,
    so this tests the host, not the ACL; still do it.
  - `tag:infra ↔ tag:infra` spot checks: bertha DNS from storage, NFS mount,
    backups, Semaphore.
- [ ] **3.5 Rollback.** Re-apply `policy.before.hujson` if any of 3.3–3.4
  fails. Keep the file and the command in the issue. Do not "fix forward"
  under time pressure.

**Exit criteria:** `public01` cannot initiate to any other tailnet device or
the exit node; trusted paths still work; the tests are in the committed policy.

## Phase 4: Credentials and trust, so the ACL cannot be walked around

**Purpose:** The ACL only constrains the tailnet. These are the non-network
paths that would otherwise survive it.

- [ ] **4.1 Audit the host.** On `public01`, look for anything that grants
  access elsewhere: private keys (`find / -name 'id_*' -o -name '*.key'`),
  `tskey-`, `op_`, `TAILSCALE_`, GitHub tokens, `known_hosts` with agent
  forwarding enabled, and `sshd -T`. Expected: no other host's private SSH
  key, no Tailscale OAuth credential, no Ansible vault password. Record the
  result.
- [ ] **4.2 Remove the estate's internal wildcard from the edge.** `public01`
  holds `/etc/ssl/internal-wildcard` (the key for `*.<infra>`) only to serve
  `traefik-vps-hetzner-public01` and `zfs-api-vps-hetzner-public01`. Replace
  that with a dedicated
  certificate for the two names it actually serves, or stop serving internal
  names from the edge. If the key has ever been reachable, treat it as
  compromised and reissue (it was served unauthenticated on bertha :8420 from
  2026-08-07; `#287` removed the service, not the copies).
- [ ] **4.3 Bound the GitHub token.** Confirm the `micropub-server` token is a
  fine-grained token limited to the site repository with `contents: write`;
  it must not write `awfulwoman/infra` or any repository whose CI can deploy to
  the estate. Rotate it if its scope is unknown. The site deploy key is
  inbound-only and should be restricted to the deploy user/command.
- [ ] **4.4 Rotate the secrets whose flows were removed.** MQTT (if it had
  credentials), logtide API key, HA webhook URL/token. They no longer need to
  exist on `public01`; remove them from its env files, not just from the
  templates.
- [ ] **4.5 Remove shared credentials.** `vault_server_password` is shared
  (see #34). A password on `public01` must not open another host even if a
  future policy mistake re-opens port 22. Rotate to per-host credentials, or
  confirm key-only SSH everywhere.
- [ ] **4.6 Treat inbound connections as untrusted.** Ansible must not enable
  agent forwarding to `public01`; the site deploy key should be restricted;
  the Gatus storage key may run only the checks it needs. A compromised
  `public01` can attack the *client* of an inbound connection even with a
  perfect egress ACL.
- [ ] **4.7 Close container → tailnet.** Add a `DOCKER-USER` rule on
  `public01` dropping forwarded traffic from Docker bridge networks to
  `100.64.0.0/10` (`iptables -I DOCKER-USER -d 100.64.0.0/10 -j DROP`, persisted
  the same way as the existing host rules). This is the webmention SSRF
  backstop in `meta/specs/webmention-server/06-security.md:45-48`; it matters
  *before* host root, when only a container is compromised.
- [ ] **4.8 Verify from a container.** `docker run --rm alpine` (or the
  webmention image) must not reach `100.80.1.1:53` or `100.80.1.116:443`.
  The host itself still may (until Phase 3 removes it).

**Exit criteria:** No credential on `public01` grants access to another host
or to the tailnet control plane; containers cannot reach the tailnet; the
internal wildcard is no longer on the edge.

## Phase 5: Prove it stays true

- [ ] **5.1 Add a canary.** A systemd timer on `public01` runs the 3.3
  negative checks and writes a pass/fail file. A timer on storage reads it
  over SSH (inbound) and pings healthchecks.io with the result; Gatus alerts
  if the ping stops. A compromised host can forge the file; the canary is for
  configuration drift, not for detecting a determined attacker. Do not give
  the canary an outbound path to report.
- [ ] **5.2 Drift check.** The 0.4 tool's `diff` mode in a weekly manual
  review (or a Semaphore job that only reports, never applies) fails when the
  live policy differs from `tailscale/policy.hujson`. The policy `tests` are
  the second line of defence.
- [ ] **5.3 Network flow logs.** If the tailnet has flow logging enabled,
  review accepted flows from `100.80.2.1` for a week. Expect only inbound
  replies and edge self-traffic.
- [ ] **5.4 Documentation.** Add a "public01 is an edge host" section to
  `docs/networking.md`: the tag, the guarantee, the test commands, and what to
  do on compromise. Comment on meta#40 with the before/after policy and the
  verification output.

## Compromise runbook (write this down before it is needed)

1. **Revoke the node.** Remove `public01` from the tailnet (admin console or
   `DELETE /api/v2/device/{id}` with an admin token from a trusted host). This
   is the switch that makes the ACL moot for the compromised identity.
2. **Assume the credentials are gone.** Rotate: the internal wildcard (if
   4.2 has not landed), the personal-domain certificates `public01` serves,
   the GitHub micropub token and site deploy key, MQTT/logtide/HA secrets, and
   any SSH key material. Rebuild the VPS rather than cleaning it.
3. **Check the paths the ACL does not cover.** GitHub pushes, Semaphore runs,
   DNS changes (there should be no Hetzner token on the host), and the user's
   inbound sessions.
4. **Review.** Gatus, logtide (for hosts that still ship), Hetzner console,
   and the tailnet flow logs for the compromise window.

## Related finding: internal names on the public listener

Found while inventorying, not caused by the ACL work, and worth its own issue:

`composition-reverseproxy` binds `443:443` on all interfaces. On `public01`
the `zfs-api-vps-hetzner-public01.<infra>` and
`traefik-vps-hetzner-public01.<infra>` routers are on that same listener,
with no source restriction, and `public01`'s firewall must allow 443 for the
public sites. Traefik routes by `Host`/SNI, so an internet client can send
`Host: zfs-api-vps-hetzner-public01.<infra>` (with a forged DNS entry or
`curl --resolve`) and reach the router. `zfs-api` has no
authentication; the Traefik dashboard/API likewise has no authentication.
Verify from an external vantage with the real infra FQDN before fixing.
Recommended fix: an `ipAllowList` middleware for `100.64.0.0/10` on every
internal-only router, or a separate entrypoint bound to
`100.80.2.1` for internal names. This is also why 4.2 matters: the internal
wildcard's private key is on the same host.

## Definition of done

- `public01` is tagged `tag:edge` and has no grant as a source except to
  itself.
- The policy has tests that fail if `tag:edge` can reach `tag:infra`, DNS,
  logtide, MQTT, HA, the exit node, or a public canary.
- `public01` cannot select an exit node or reach `192.168.1.0/24`.
- No outbound tailnet connection appears in `ss` on `public01`.
- No credential on `public01` grants access to another host; the internal
  wildcard is gone from the edge.
- Containers on `public01` cannot reach `100.64.0.0/10`.
- Gatus, Ansible/Semaphore, user SSH/HTTPS and the public sites still work.
- `docs/networking.md` records the boundary and the runbook.

## Risks

| Risk | Mitigation |
|---|---|
| The policy locks out management | Ansible uses `awfulwoman.com` (public IP), and `tag:infra`/members keep SSH; keep a Hetzner console session open during 3.2 |
| A stateful-filter assumption is wrong, so replies to inbound monitoring are dropped | Test with storage → Gatus before walking away; if replies fail, add the narrow reverse grant as a documented exception, not a general one |
| A host is user-owned, not tagged, and drops out of `tag:infra` | Phase 0.2 records the real owners; tag it or add an explicit grant before 3.2 |
| Re-tagging breaks Tailscale SSH or Taildrop expectations | Tailscale SSH is not used (plain sshd); Taildrop must not be usable from a tagged edge — that is desired |
| The nightly Semaphore run reverts a playbook/app change | Develop on a branch, test with `core (local)`, merge, let the nightly confirm; pause `public01`'s schedule for the cutover window |
| The log visibility gap hides the compromise | Keep local journal/Docker logs; pull on demand; treat a compromised host's logs as untrusted anyway |
| The HA polling replacement is not ready | Accept lost notifications for a short window; do not keep the push path |
| A future policy edit re-adds a public destination and silently re-enables the exit node | The `tests` block denies a public canary; review diffs |
| The internal-services exposure is forgotten | File it as its own security issue now; do not fold it into the ACL change |

## Out of scope

- Scoping `autogroup:member` (the user's phone/laptop) to a narrower set.
  That is the next boundary; it does not change the `public01` guarantee.
- Tailscale SSH adoption, Tailnet Lock, and device posture.
- Internet egress filtering or egress logs on `public01`.
- Hardening the other hosts, Docker network segmentation, and the Docker API
  binding (separate plan: `2026-12-03-docker-network-segmentation.md`).
- Rebuilding DNS or moving services off `public01`.
