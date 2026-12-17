# ZFS Architecture

ZFS is the file system for important, non-operating-system data. Ansible roles configure all ZFS storage.

## Defining ZFS configuration

Each host stores its ZFS configuration in a `zfs` dictionary item. This item defines both pools and datasets.

Example:

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: low
  slowpool:
    datasets:
      shared:
        datasets:
          syncthing:
    encrypteddataset:
      policy: critical
      properties:
        encryption: aes-256-gcm
        keylocation: "{{ vault_zfs_default_encryption_passphrase_path }}"
        keyformat: passphrase
```

The items directly below the `zfs` key are always pool names.

Define a pool's datasets below the pool, with the `datasets` key.

A dataset can have child datasets. Child datasets also use the `datasets` key.

## Policy-driven snapshots and replication

This infrastructure uses policies to drive ZFS snapshots and replication. You define a policy, then apply it to a dataset. The `policy` key assigns a policy to a dataset.

One policy answers three questions: how long the host keeps the snapshots, whether the backup server pulls the dataset, and whether the dataset goes off-site.

| Policy     | Snapshots | Backup server | Off-site |
| ---------- | --------- | ------------- | -------- |
| `none`     | No        | No            | No       |
| `low`      | Yes       | No            | No       |
| `high`     | Yes       | Yes           | No       |
| `critical` | Yes       | Yes           | Yes      |

A dataset with `policy: none` has no snapshots. As a result, the backup server cannot replicate it.

Each composition must state its own policy. See [ADR-0001](adr/0001-policy-is-the-single-backup-flag.md).

### Tuning retention without leaving the replication ladder

A `retention:` key on a dataset overrides individual counts of its policy. It does not change the policy, so it does not change where the dataset sits on the replication ladder:

```yaml
gotosocial:
  policy: critical        # still pulled to the backup server and sent off-site
  retention:
    hourly: 6             # instead of the 36 `critical` grants
    daily: 7              # instead of 30
```

Counts you do not name keep the policy's value. Use this when a dataset's write pattern makes the policy's snapshot frequency expensive. The GoToSocial SQLite database rewrites almost all of itself every day, so ZFS cannot share blocks between its snapshots and each one costs a near-full copy of the file. At the `critical` counts that reached 14 GB on a 19.5 GB pool. Reducing the local counts frees the space while `policy: critical` keeps the database on the backup server and off-site, which is what actually protects the signing keys it holds.

Relevant roles:

- `system-zfs`: configures ZFS on a host by reading the `zfs` dictionary variable and creating the defined pools and datasets.
- `system-zfs-policy`: configures a host's ZFS snapshots through the policy system.
- `backups-zfs-server`: configures a host that replicates snapshots to itself via a pull mechanism. At least one host with this role is critical for backup operations.
- `backups-zfs-client`: configures a host so that a `backups-zfs-server` host can pull its dataset snapshots.
- `backups-zfs-archive-offsite`: configures a host so that a `backups-zfs-server` host can push dataset snapshots to it.

## Advanced Dataset Policy Management

ZFS policy management has two features for dataset policy at scale: **policy inheritance** and **runtime child discovery**. These features solve different, but related, problems.

### Policy Inheritance with `children_inherit_policy`

Policy inheritance is a **configuration-time** feature. A parent dataset can automatically pass its policy value to child datasets that you declare in Ansible inventory.

#### How It Works

When a dataset has `children_inherit_policy: true`, all its child datasets automatically inherit the parent's policy level **unless** they explicitly define their own policy. This inheritance happens during Ansible's configuration processing, before any scripts run.

#### Use Case: Media Libraries

A parent dataset can hold many children that share one backup level. A media library is the usual example. The parent sets the level once, and each child inherits it.

```yaml
zfs:
  slowpool:
    datasets:
      media:
        policy: low
        children_inherit_policy: true
        datasets:
          music:
            policy: critical    # Explicit override
          shows:                # Inherits 'low'
          movies:               # Inherits 'low'
```

**What happens:**

- `slowpool/media` is `low`, with `children_inherit_policy: true`.
- `slowpool/media/music` states `policy: critical`, so it keeps that value.
- `slowpool/media/shows` and `slowpool/media/movies` inherit `low`.

#### Do not use `children_inherit_policy` for compositions

Compositions are the exception. Each composition must state its own policy. See [ADR-0001](adr/0001-policy-is-the-single-backup-flag.md). An inherited policy does not satisfy this rule, because inheritance hides the decision.

A pre-commit hook fails the commit when a composition has no stated policy. The same hook fails when a declared dataset falls to `policy: none` below a `high` or `critical` parent, because that dataset gets no snapshots and cannot be replicated. To run the same test manually, use this command:

```bash
scripts/validate-zfs-policies.sh
```

#### When to Use `children_inherit_policy`

- **Media libraries** with a consistent policy.
- **Shared datasets** that need a default policy and occasional overrides.
- **Development environments** with a baseline policy and specific exceptions.

### Runtime Child Discovery with `snapshots_discover_children`

Runtime child discovery is a **runtime** feature. It automatically finds and applies policy to child datasets that Docker creates, but that are not declared in Ansible inventory.

#### How It Works

When a dataset has `snapshots_discover_children: true`, the snapshot and pruning scripts query ZFS at runtime to find all child datasets that actually exist on the system. Discovered children automatically receive the same policy as their parent.

This happens every time the scripts run. As a result, the next snapshot cycle immediately includes newly created children.

#### Use Case: Docker Volume Discovery

Docker automatically creates ZFS datasets for volumes when it uses the ZFS storage driver. These datasets are not in your inventory, because Docker creates them dynamically, based on the `docker-compose.yaml` files.

**Example from `server-64gb-storage`:**

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: low
        snapshots_discover_children: true
        datasets:
          immich:
            policy: critical    # Each composition states its own policy
```

**What happens:**

1. Ansible creates `fastpool/compositions` with `policy: low`.
2. Docker Compose applications run, and Docker creates child datasets:
   - `fastpool/compositions/jellyfin_config`
   - `fastpool/compositions/immich_pgdata`
   - `fastpool/compositions/gitea_data`
   - Dozens more.
3. When `zfs-snapshot` runs, it does these steps:
   - It queries ZFS with `zfs list -H -o name -r fastpool/compositions`.
   - It finds each child that Docker created.
   - It applies `policy: low` to each child that it found.
   - It applies `policy: critical` to `immich`, because that child is declared.
   - It creates the snapshots.

A child that the scripts find gets the parent's `low` policy. As a result, that child is never replicated. This is the safety net for a composition that nobody declared, not a substitute for the declaration.

**Observing Discoveries:**

Use debug mode to see what the scripts discover:

```bash
sudo /opt/zfs-policy/zfs-snapshot --type hourly --dry-run --debug
```

Example output:
```
[DEBUG] Processing dataset: fastpool/compositions (policy: low, snapshots_discover_children: true)
[DEBUG] Discovered children for fastpool/compositions:
[DEBUG]   - fastpool/compositions/jellyfin_config
[DEBUG]   - fastpool/compositions/immich_pgdata
[DEBUG]   - fastpool/compositions/gitea_data
[DEBUG] Creating snapshot: fastpool/compositions@autosnap_2026-01-22_14:00:00_hourly
[DEBUG] Creating snapshot: fastpool/compositions/jellyfin_config@autosnap_2026-01-22_14:00:00_hourly
[DEBUG] Creating snapshot: fastpool/compositions/immich_pgdata@autosnap_2026-01-22_14:00:00_hourly
...
```

#### When to Use `snapshots_discover_children`

- **Docker volumes** created by the ZFS storage driver
- **Development environments** where datasets are created ad-hoc
- **External snapshots** where other tools create child datasets
- **Dynamic workloads** where dataset structure changes frequently

### Combining Both Features

You can use `children_inherit_policy` and `snapshots_discover_children` together. This combination suits a parent that has both declared children and children that Docker creates at runtime.

Compositions use discovery only, because each composition states its own policy.

**Example:**

```yaml
zfs:
  slowpool:
    datasets:
      media:
        policy: low
        children_inherit_policy: true
        snapshots_discover_children: true
        datasets:
          scratch:
            policy: none        # Declared child with override
          # Other children can appear at runtime
```

**What happens:**

1. **Configuration time.** Ansible processes the inventory:
   - `slowpool/media` becomes `low`.
   - `slowpool/media/scratch` becomes `none`, because it states that value.

2. **Runtime.** The snapshot scripts run:
   - The scripts query ZFS and find the undeclared children.
   - Each child that the scripts find gets `low`, the parent's policy.
   - `slowpool/media/scratch` keeps `none`, because it is declared.

### Feature Comparison

| Aspect | `children_inherit_policy` | `snapshots_discover_children` |
|--------|------------------|---------------------|
| **When processed** | Configuration time (Ansible) | Runtime (every script execution) |
| **What it affects** | Declared child datasets in inventory | Undeclared datasets found via ZFS query |
| **Primary use case** | Setting defaults for known children | Capturing Docker volumes and dynamic datasets |
| **Overrides** | Children can override with explicit `policy` | No override possible (uses parent's value) |
| **Performance impact** | None (processed once during deployment) | Minimal (one `zfs list` command per parent) |
| **Debugging** | Check Ansible facts/output | Use `--debug --dry-run` on scripts |
| **Requirements** | Child datasets must be declared in inventory | Parent dataset must exist in ZFS |

**Choosing Between Them:**

- When you know what child datasets will exist, and want a default with occasional overrides, use **`children_inherit_policy`**.
- When children are created dynamically, and you want to capture everything, use **`snapshots_discover_children`**.
- When you have a mix of known datasets (with different policies) and unknown datasets, use **both**.

### Troubleshooting

#### Children Not Getting Snapshotted

**Problem:** Child datasets exist, but they do not get snapshots.

**Check:**
1. Does the parent have `snapshots_discover_children: true`? (For undeclared children)
   ```bash
   # Verify with debug mode
   sudo /opt/zfs-policy/zfs-snapshot --type hourly --dry-run --debug | grep "snapshots_discover_children"
   ```

2. Does the parent have `children_inherit_policy: true`? (For declared children)
   ```bash
   # Check the processed policy values
   ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags system-zfs-policy --check --diff
   ```

3. Did the child explicitly set `policy: none`?
   ```yaml
   # This overrides inheritance:
   datasets:
     skip-me:
       policy: none
   ```

#### Too Many Snapshots

**Problem:** Discovery captures datasets that you do not want to snapshot.

**Solution:** Explicitly set `policy: none` on unwanted children:

```yaml
zfs:
  fastpool:
    datasets:
      compositions:
        policy: low
        snapshots_discover_children: true
        datasets:
          temp-data:
            policy: none        # Explicitly exclude this one
```

#### A dataset looks empty, but its directory holds data

**Problem:** A dataset has a `critical` policy and almost no data. The service that uses it clearly holds more than that.

**Cause:** A process wrote to the mountpoint directory while the dataset was not mounted. The files went to the parent filesystem. When the dataset mounts again, it covers those files. The files stay on the parent, and the snapshots of the dataset do not contain them.

This defeats the policy without an error. The dataset is snapshotted and replicated, but the data is on the parent.

To find these files, compare the two views:

```bash
# What the mounted dataset shows
sudo ls -la /fastpool/pools/vms/vm-example

# What the parent filesystem holds at the same path
sudo zfs unmount fastpool/pools/vms/vm-example
sudo ls -la /fastpool/pools/vms/vm-example
sudo zfs mount fastpool/pools/vms/vm-example
```

If the second listing shows files, move them into the dataset. Then delete the copies on the parent.

CAUTION: Do not unmount a dataset that a running service uses. Stop the service first.

#### Performance with Many Children

**Problem:** You are concerned about performance when the scripts discover hundreds of datasets.

**Reality:** Discovery is very fast. Each `snapshots_discover_children: true` dataset triggers one `zfs list` command, which completes in milliseconds even for hundreds of children. Performance impact is negligible for typical infrastructure (< 100 children per parent).

**Measurement:**
```bash
# Time a discovery operation
time sudo zfs list -H -o name -r fastpool/compositions
```

Typical result: < 50ms for 50+ Docker volumes.

## Policy definitions

Policies control snapshotting and replication. Policies make datasets simpler to configure, and keep the infrastructure consistent.

### ZFS Snapshot and retention

These tables show how each policy influences the snapshot scheduling, retention, and pruning for a dataset.

#### Snapshot Frequency

If `autosnap` is true, `systemd` timers trigger a snapshotting script at these frequencies:

- `Hourly`: The script activates once each hour, on the hour.
- `Daily`: The script activates once each day, at 00:15.
- `Monthly`: The script activates on the first day of each month, at 00:20.
- `Yearly`: The script activates on 1 January, at 00:25.

#### Snapshot Creation

The `autosnap` policy column decides if the scripts create automatic snapshots for a dataset.

If the number in a column is greater than 0, the scripts create a ZFS snapshot at that period.

| Policy ID        | hourly | daily | monthly | yearly | autosnap | autoprune |
| ---------------- | ------ | ----- | ------- | ------ | -------- | --------- |
| `none` (default) | 0      | 0     | 0       | 0      | FALSE    | TRUE      |
| `low`            | 3      | 7     | 1       | 0      | TRUE     | TRUE      |
| `high`           | 24     | 14    | 1       | 1      | TRUE     | TRUE      |
| `critical`       | 36     | 30    | 3       | 5      | TRUE     | TRUE      |

CAUTION: Do not set `policy: none` to pause snapshots. The policy keeps `autoprune` on, and all four retention counts are 0. As a result, the prune script destroys every automatic snapshot of that dataset on its next run. The script runs each hour, at 30 minutes past. Manual snapshots are safe, because the script only reads snapshots with the `autosnap_` prefix.

#### Snapshot Pruning

A separate script prunes snapshots frequently, so that they do not grow out of control. This script runs only when the dataset's policy sets `autoprune` to true. The script checks each snapshot against the policy table, and destroys or keeps it based on that table. If a column has a number greater than 0, the script keeps that many of the most recent snapshots of that frequency type.

If `autoprune` is false, the script keeps every snapshot.

### ZFS Replication

This table shows how widely each policy replicates snapshots across the infrastructure.

| Policy ID        | Onsite  | Offsite  |
| ---------------- | ------- | -------- |
| `none` (default) | FALSE   | FALSE    |
| `low`            | FALSE   | FALSE    |
| `high`           | TRUE    | FALSE    |
| `critical`       | TRUE    | TRUE     |

- `Onsite`: The main onsite backup host pulls snapshots to itself.
- `Offsite`: The onsite backup host pushes the dataset's snapshots to a remote backup host.

No ZFS offsite host exists at present. Until one does, the backup server sends `critical` datasets offsite with restic instead. See [ADR-0002](adr/0002-offsite-copy-is-a-restic-repository.md) and the `backups-restic-offsite` role.

**Onsite** replication hosts are trusted. Datasets on them are encrypted, but the ZFS key stays loaded, so the host can access the datasets.

**Offsite** hosts are not trusted. Datasets backed up to them are encrypted, and the decryption key is not present on the remote host. This protects against data theft, even if someone compromises the offsite host.

## ZFS roles

The following roles form the core of the ZFS snapshot and replication system.

- `backups-zfs-client`
- `backups-zfs-server`
- `backups-zfs-archive-offsite`

A dedicated backup user sends snapshots from clients to the main onsite backup host. A similar user receives snapshots on untrusted offsite hosts.

## Security Model

- Backup user (UID 1099) with restricted SSH (restrict_commands.sh)
- ZFS delegation: only send, snapshot, hold, release, destroy, mount
- Why clients cannot push snapshots (this prevents lateral movement if an attacker compromises a client)
- Tailscale-only network access

## Replication layout - Push vs Pull

This section explains the pull and push replication pattern. By design, other hosts never get the ability to connect directly to the backup host. Instead, the backup host makes an SSH connection to each machine. It either runs `zfs send` on that machine, through a locked-down user, to pull the data to itself, or it runs `zfs receive` and pushes data directly to an offsite host.

## Pools

### Pool Naming conventions

Pool names are typically:

- `fastpool` for SSDs
- `slowpool` for HDDs

### Pool Configuration

You configure a ZFS pool from one or more `vdev` devices. Each `vdev` device uses one or more physical drives.

See the Ansible [zpool documentation](https://docs.ansible.com/projects/ansible/latest/collections/community/general/zpool_module.html#ansible-collections-community-general-zpool-module) for more information.

```yaml
zfs:
  fastpool:
    vdevs:
      - type: mirror
        disks:
          - /dev/disk/by-id/scsi-SATA_CT1000BX500SSD1_2216E629AC18
          - /dev/disk/by-id/scsi-SATA_SanDisk_SDSSDH3_22087N455301
```

or

```yaml
zfs:
  fastpool:
    vdevs:
      - type: mirror
        disks:
          - /dev/sda
          - /dev/sdb
      - type: mirror
        disks:
          - /dev/sdc
          - /dev/sdd
```
