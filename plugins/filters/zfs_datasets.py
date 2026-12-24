#!/usr/bin/python
# -*- coding: utf-8 -*-
"""Derive dataset lists from a host's declarative `zfs:` structure.

The pure logic (resolve_datasets and the selectors built on it) has no
dependency on Ansible, so it can be unit tested directly; FilterModule is the
thin Ansible-facing adapter.

A dataset's policy answers three separate questions, so every filter here must
resolve policy the same way:

    none      no snapshots, so no replication is possible
    low       snapshots kept locally only
    high      also pulled to the backup server
    critical  also pushed off-site

Policy is either stated on the dataset or inherited from a parent that sets
`children_inherit_policy`. Selecting on the stated value alone would make
replication disagree with retention about what a dataset's policy is.

A dataset may also carry a `retention:` mapping, which overrides individual
retention counts of its policy without changing the policy itself. That keeps
a dataset's place on the replication ladder (which is keyed off the policy
name alone; see ADR-0001) while tuning how much local snapshot history it
keeps. A database that rewrites most of itself each day needs far fewer
snapshots than `critical` grants, but its signing keys still have to go
off-site.
"""

# Policies that earn a copy on the backup server.
BACKUP_POLICIES = ('high', 'critical')

# Policies that earn a copy off-site.
OFFSITE_POLICIES = ('critical',)


def resolve_datasets(zfs_dict):
    """Walk a `zfs:` structure and return every dataset with its policy resolved.

    Each item is a dictionary with:
      - dataset: full dataset path
      - policy: resolved policy, after inheritance ('none' if never set)
      - properties: dataset properties, if any
      - snapshots_discover_children: True when runtime child discovery is on
    """
    if not isinstance(zfs_dict, dict):
        raise TypeError('resolve_datasets requires a dictionary')

    result = []
    _walk(zfs_dict, result, [], None)
    return result


def _walk(current, result, path, inherited_policy):
    if not isinstance(current, dict):
        return

    for key, value in current.items():
        if key == 'datasets' and isinstance(value, dict):
            for name, config in value.items():
                _visit(name, config, result, path, inherited_policy)
        elif isinstance(value, dict):
            # A pool introduces a new path component; anything else is a
            # container key (properties, vdevs, ...) that we walk through.
            next_path = path + [key] if 'datasets' in value else path
            _walk(value, result, next_path, inherited_policy)


def _visit(name, config, result, path, inherited_policy):
    dataset_path = path + [name]
    config = config if isinstance(config, dict) else {}
    states_own_policy = 'policy' in config

    if states_own_policy:
        policy = config['policy']
    elif inherited_policy is not None:
        policy = inherited_policy
    else:
        policy = 'none'

    record = {
        'dataset': '/'.join(dataset_path),
        'policy': policy,
        # Whether the policy was decided here, as opposed to inherited or
        # defaulted. Compositions must decide for themselves; see ADR-0001.
        'states_policy': states_own_policy,
    }

    for field in ('properties',):
        value = config.get(field)
        if isinstance(value, dict) and value:
            record[field] = value

    # How many snapshots of each type to keep, overriding the policy's counts.
    # The policy stays as stated: it still decides replication.
    retention = config.get('retention')
    if isinstance(retention, dict) and retention:
        record['retention'] = retention

    if config.get('snapshots_discover_children', False):
        record['snapshots_discover_children'] = True

    result.append(record)

    # Work out what, if anything, flows down to the children.
    #
    # A dataset that sets `children_inherit_policy` starts a fresh chain from
    # its own policy. Otherwise an existing chain continues, unless this
    # dataset stated a policy of its own, which breaks it.
    if config.get('children_inherit_policy', False):
        child_inherited = policy
    elif inherited_policy is not None and not states_own_policy:
        child_inherited = inherited_policy
    else:
        child_inherited = None

    _walk(config, result, dataset_path, child_inherited)


def _select(zfs_dict, policies):
    """Return datasets whose resolved policy is one of `policies`."""
    selected = []
    for record in resolve_datasets(zfs_dict):
        if record['policy'] not in policies:
            continue
        entry = {'dataset': record['dataset']}
        for field in ('properties',):
            if field in record:
                entry[field] = record[field]
        selected.append(entry)
    return selected


def backup_datasets(zfs_dict):
    """Datasets the backup server pulls: policy high or critical."""
    return _select(zfs_dict, BACKUP_POLICIES)


def offsite_datasets(zfs_dict):
    """Datasets replicated off-site: policy critical."""
    return _select(zfs_dict, OFFSITE_POLICIES)


def all_datasets(zfs_dict):
    """Every dataset path, in declaration order."""
    return [record['dataset'] for record in resolve_datasets(zfs_dict)]


def all_pools(zfs_dict):
    """Top-level pool names."""
    if not isinstance(zfs_dict, dict):
        raise TypeError('all_pools requires a dictionary')

    return [
        key
        for key, value in zfs_dict.items()
        if isinstance(value, dict) and 'datasets' in value
    ]


def datasets_with_config(zfs_dict):
    """Every dataset with its properties, policy omitted."""
    result = []
    for record in resolve_datasets(zfs_dict):
        entry = {'dataset': record['dataset']}
        for field in ('properties',):
            if field in record:
                entry[field] = record[field]
        result.append(entry)
    return result


def datasets_with_policy(zfs_dict):
    """Every dataset with its resolved policy, discovery flag and retention."""
    result = []
    for record in resolve_datasets(zfs_dict):
        entry = {'dataset': record['dataset'], 'policy': record['policy']}
        if 'snapshots_discover_children' in record:
            entry['snapshots_discover_children'] = True
        if 'retention' in record:
            entry['retention'] = record['retention']
        result.append(entry)
    return result


def unprotected_children(zfs_dict):
    """Return declared children that fell to 'none' under a protected parent.

    Each item is (dataset, parent_policy). A dataset resolves to 'none' when
    nothing states a policy for it and no parent passes one down, and 'none'
    disables autosnap — so the dataset is never snapshotted and can never be
    replicated. Under a high or critical parent that is almost always an
    oversight rather than a decision, and it is invisible: the parent keeps
    being backed up, so the tree looks protected.

    Stating `policy: none` outright is left alone. The point is to catch the
    ones nobody chose.
    """
    records = {r['dataset']: r for r in resolve_datasets(zfs_dict)}

    found = []
    for path, record in records.items():
        if record['policy'] != 'none' or record['states_policy']:
            continue
        if '/' not in path:
            continue
        parent = records.get(path.rsplit('/', 1)[0])
        if parent and parent['policy'] in BACKUP_POLICIES:
            found.append((path, parent['policy']))
    return found


def composition_name(entry):
    """A compositions: entry is either a bare name or a mapping carrying labels."""
    if isinstance(entry, dict):
        return entry.get('composition')
    return entry


def composition_dataset(entry, dataset_names):
    """The dataset a compositions: entry writes to.

    The role's `composition_name` decides it, and a host that pins one
    instance of a role under another name states that pin as
    `composition_name:` in its own vars, invisible to this filter. The entry
    can restate it as `dataset:`; that wins, because it is the declaration the
    host made in the one place every consumer reads.
    """
    name = composition_name(entry)
    if isinstance(entry, dict) and entry.get('dataset'):
        return entry['dataset']
    return (dataset_names or {}).get(name, name)



def compositions_missing_policy(
    compositions, zfs_dict, compositions_dataset, dataset_names=None
):
    """Return compositions that never stated a policy, in declaration order.

    The compositions parent is `low`, so a composition nobody decided about
    would be snapshotted briefly and never replicated. Inheriting a policy
    does not count: the decision has to be visible next to the service.

    A composition role can override `composition_name`, which renames its
    dataset. Pass those overrides as `dataset_names` ({entry: dataset}), or a
    policy stated under the entry's own name silently protects nothing. A host
    can pin its own instance under another name too, and states that on the
    entry as `dataset:`.
    """
    dataset_names = dataset_names or {}
    stated = {
        record['dataset']
        for record in resolve_datasets(zfs_dict)
        if record['states_policy']
    }

    missing = []
    for entry in compositions or []:
        name = composition_name(entry)
        if name is None:
            continue
        dataset = composition_dataset(entry, dataset_names)
        if '%s/%s' % (compositions_dataset, dataset) not in stated:
            missing.append(name)
    return missing


class FilterModule(object):
    """Custom filters for ZFS dataset processing"""

    def filters(self):
        return {
            'zfs_all_datasets': self.zfs_all_datasets,
            'zfs_all_pools': self.zfs_all_pools,
            'zfs_datasets_with_config': self.zfs_datasets_with_config,
            'zfs_critical_datasets': self.zfs_critical_datasets,
            'zfs_backup_datasets': self.zfs_backup_datasets,
            'zfs_offsite_datasets': self.zfs_offsite_datasets,
            'zfs_datasets_with_policy': self.zfs_datasets_with_policy,
        }

    @staticmethod
    def _guard(func, zfs_dict, name):
        try:
            return func(zfs_dict)
        except TypeError:
            from ansible.errors import AnsibleFilterError

            raise AnsibleFilterError('%s requires a dictionary' % name)

    def zfs_all_datasets(self, zfs_dict):
        return self._guard(all_datasets, zfs_dict, 'zfs_all_datasets')

    def zfs_all_pools(self, zfs_dict):
        return self._guard(all_pools, zfs_dict, 'zfs_all_pools')

    def zfs_datasets_with_config(self, zfs_dict):
        return self._guard(datasets_with_config, zfs_dict, 'zfs_datasets_with_config')

    def zfs_critical_datasets(self, zfs_dict):
        return self._guard(offsite_datasets, zfs_dict, 'zfs_critical_datasets')

    def zfs_backup_datasets(self, zfs_dict):
        return self._guard(backup_datasets, zfs_dict, 'zfs_backup_datasets')

    def zfs_offsite_datasets(self, zfs_dict):
        return self._guard(offsite_datasets, zfs_dict, 'zfs_offsite_datasets')

    def zfs_datasets_with_policy(self, zfs_dict):
        return self._guard(datasets_with_policy, zfs_dict, 'zfs_datasets_with_policy')
