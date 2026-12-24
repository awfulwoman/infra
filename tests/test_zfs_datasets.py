from zfs_datasets import (
    backup_datasets,
    compositions_missing_policy,
    datasets_with_policy,
    offsite_datasets,
    unprotected_children,
)


def names(datasets):
    """Reduce filter output to a sorted list of dataset paths."""
    return sorted(d['dataset'] for d in datasets)


# ---------------------------------------------------------------------------
# Policy resolution must be identical across every filter.
#
# Three filters answer three questions about the same dataset tree:
#   zfs_datasets_with_policy -> what retention does it get?
#   zfs_backup_datasets      -> is it pulled to the backup server?
#   zfs_offsite_datasets     -> is it sent offsite?
#
# They must agree on what a dataset's policy *is*, however that policy was
# arrived at: stated outright, or inherited from a parent.
# ---------------------------------------------------------------------------


def test_explicit_policy_selects_for_backup():
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {
                        'immich': {'policy': 'critical'},
                        'jellyfin': {'policy': 'low'},
                    },
                },
            },
        },
    }

    assert names(backup_datasets(zfs)) == ['fastpool/compositions/immich']


def test_inherited_policy_selects_for_backup():
    """A child inheriting 'critical' is backed up, exactly as if it said so."""
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'critical',
                    'children_inherit_policy': True,
                    'datasets': {
                        'immich': {},
                        'gatus': {'policy': 'low'},
                    },
                },
            },
        },
    }

    assert names(backup_datasets(zfs)) == [
        'fastpool/compositions',
        'fastpool/compositions/immich',
    ]


def test_inherited_policy_selects_for_offsite():
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'critical',
                    'children_inherit_policy': True,
                    'datasets': {
                        'paperless-ngx': {},
                    },
                },
            },
        },
    }

    assert 'fastpool/compositions/paperless-ngx' in names(offsite_datasets(zfs))


def test_inherited_low_policy_is_excluded_from_backup():
    """Inheritance must be able to exclude, not only include."""
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'children_inherit_policy': True,
                    'datasets': {
                        'jellyfin': {},
                        'logtide': {},
                    },
                },
            },
        },
    }

    assert backup_datasets(zfs) == []


def test_child_policy_breaks_the_inheritance_chain():
    """A stated policy stops the parent's value flowing further down."""
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'critical',
                    'children_inherit_policy': True,
                    'datasets': {
                        'immich': {
                            'policy': 'low',
                            'datasets': {'pgdata': {}},
                        },
                    },
                },
            },
        },
    }

    assert names(backup_datasets(zfs)) == ['fastpool/compositions']


def test_high_policy_is_backed_up_but_not_offsite():
    """The ladder: 'high' earns a second copy, 'critical' also earns a third."""
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'none',
                    'datasets': {
                        'freshrss': {'policy': 'high'},
                        'paperless-ngx': {'policy': 'critical'},
                    },
                },
            },
        },
    }

    assert names(backup_datasets(zfs)) == [
        'fastpool/compositions/freshrss',
        'fastpool/compositions/paperless-ngx',
    ]
    assert names(offsite_datasets(zfs)) == ['fastpool/compositions/paperless-ngx']


def test_undeclared_dataset_defaults_to_none():
    zfs = {
        'fastpool': {
            'datasets': {
                'scratch': {},
            },
        },
    }

    policies = {d['dataset']: d['policy'] for d in datasets_with_policy(zfs)}
    assert policies['fastpool/scratch'] == 'none'


def test_properties_are_carried_through_inheritance():
    """Encrypted datasets still need their properties when selected by inheritance."""
    zfs = {
        'slowpool': {
            'datasets': {
                'backups': {
                    'policy': 'critical',
                    'children_inherit_policy': True,
                    'datasets': {
                        'raw': {
                            'properties': {'encryption': 'aes-256-gcm'},
                        },
                    },
                },
            },
        },
    }

    raw = next(
        d for d in backup_datasets(zfs) if d['dataset'] == 'slowpool/backups/raw'
    )
    assert raw['properties'] == {'encryption': 'aes-256-gcm'}


# ---------------------------------------------------------------------------
# Every composition must state its own policy.
#
# The compositions parent is 'low', so a composition nobody decided about is
# silently unprotected. That has to be an error, not a default.
# ---------------------------------------------------------------------------


def test_composition_without_policy_is_reported():
    compositions = ['immich', 'jellyfin']
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {
                        'immich': {'policy': 'critical'},
                    },
                },
            },
        },
    }

    assert compositions_missing_policy(
        compositions, zfs, 'fastpool/compositions'
    ) == ['jellyfin']


def test_composition_declared_as_mapping_is_understood():
    """Entries may be a mapping when they carry Traefik labels."""
    compositions = [{'composition': 'reverseproxy', 'labels': []}]
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {'reverseproxy': {'policy': 'none'}},
                },
            },
        },
    }

    assert compositions_missing_policy(compositions, zfs, 'fastpool/compositions') == []


def test_entry_may_state_the_dataset_a_host_pinned():
    """A host that pins composition_name states the result on the entry."""
    compositions = [
        {'composition': 'hermes', 'dataset': 'hermes-jarvis', 'labels': ['hermes-jarvis']},
    ]
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {'hermes-jarvis': {'policy': 'critical'}},
                },
            },
        },
    }

    assert compositions_missing_policy(compositions, zfs, 'fastpool/compositions') == []


def test_entry_dataset_does_not_mask_an_unstated_policy():
    """Restating the name still needs the policy to be stated."""
    compositions = [{'composition': 'hermes', 'dataset': 'hermes-jarvis'}]
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {'hermes-jarvis': {}},
                },
            },
        },
    }

    assert compositions_missing_policy(compositions, zfs, 'fastpool/compositions') == ['hermes']


def test_inherited_policy_does_not_count_as_stated():
    """Inheriting a policy is not the same as deciding one."""
    compositions = ['immich']
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'critical',
                    'children_inherit_policy': True,
                    'datasets': {'immich': {}},
                },
            },
        },
    }

    assert compositions_missing_policy(
        compositions, zfs, 'fastpool/compositions'
    ) == ['immich']


def test_composition_dataset_root_is_respected():
    """Hosts that keep compositions on another pool are checked there."""
    compositions = ['gitea']
    zfs = {
        'slowpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {'gitea': {'policy': 'high'}},
                },
            },
        },
    }

    assert compositions_missing_policy(compositions, zfs, 'slowpool/compositions') == []
    assert compositions_missing_policy(
        compositions, zfs, 'fastpool/compositions'
    ) == ['gitea']


def test_all_compositions_decided_reports_nothing():
    compositions = ['immich', 'jellyfin']
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {
                        'immich': {'policy': 'critical'},
                        'jellyfin': {'policy': 'low'},
                    },
                },
            },
        },
    }

    assert compositions_missing_policy(compositions, zfs, 'fastpool/compositions') == []


def test_composition_name_override_is_used():
    """A role can rename its dataset, so the policy is stated under that name."""
    compositions = ['1password-connect']
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {'onepassword-connect': {'policy': 'critical'}},
                },
            },
        },
    }

    assert compositions_missing_policy(
        compositions,
        zfs,
        'fastpool/compositions',
        {'1password-connect': 'onepassword-connect'},
    ) == []


def test_composition_name_override_is_not_satisfied_by_the_entry_name():
    """Stating the policy under the composition's own name misses the dataset."""
    compositions = ['1password-connect']
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {'1password-connect': {'policy': 'critical'}},
                },
            },
        },
    }

    assert compositions_missing_policy(
        compositions,
        zfs,
        'fastpool/compositions',
        {'1password-connect': 'onepassword-connect'},
    ) == ['1password-connect']


# ---------------------------------------------------------------------------
# A declared child must not silently fall to 'none' under a protected parent.
#
# policy: none disables autosnap, and a dataset with no snapshots cannot be
# replicated at all. slowpool/shared/documents/paperless-ngx sat like this for
# months: the parent was critical and dutifully backed up holding 0.3M, while
# the child holding 18.8M of scanned documents had never been snapshotted.
# ---------------------------------------------------------------------------


def test_child_without_policy_under_critical_parent_is_reported():
    zfs = {
        'slowpool': {
            'datasets': {
                'documents': {
                    'policy': 'critical',
                    'datasets': {'paperless-ngx': None},
                },
            },
        },
    }

    assert unprotected_children(zfs) == [
        ('slowpool/documents/paperless-ngx', 'critical'),
    ]


def test_child_stating_none_is_left_alone():
    """Choosing none deliberately is fine; falling into it is not."""
    zfs = {
        'slowpool': {
            'datasets': {
                'documents': {
                    'policy': 'critical',
                    'datasets': {'scratch': {'policy': 'none'}},
                },
            },
        },
    }

    assert unprotected_children(zfs) == []


def test_child_inheriting_from_a_protected_parent_is_fine():
    zfs = {
        'slowpool': {
            'datasets': {
                'media': {
                    'policy': 'high',
                    'children_inherit_policy': True,
                    'datasets': {'books': None},
                },
            },
        },
    }

    assert unprotected_children(zfs) == []


def test_child_under_an_unprotected_parent_is_not_reported():
    """Only a protected parent makes a none child surprising."""
    zfs = {
        'slowpool': {
            'datasets': {
                'scratch': {
                    'policy': 'low',
                    'datasets': {'tmp': None},
                },
            },
        },
    }

    assert unprotected_children(zfs) == []


def test_top_level_dataset_without_a_parent_is_not_reported():
    zfs = {'slowpool': {'datasets': {'loose': None}}}

    assert unprotected_children(zfs) == []


def test_high_parent_counts_as_protected():
    zfs = {
        'slowpool': {
            'datasets': {
                'metrics': {
                    'policy': 'high',
                    'datasets': {'zfs': None},
                },
            },
        },
    }

    assert unprotected_children(zfs) == [('slowpool/metrics/zfs', 'high')]


# ---------------------------------------------------------------------------
# Retention overrides tune snapshot counts without moving a dataset on the
# replication ladder.
#
# A database that rewrites most of itself each day cannot be snapshotted at
# `critical` frequency without paying for a near-full copy per snapshot. The
# counts therefore have to be tunable per dataset -- but replication is keyed
# off the policy name alone (ADR-0001), so an override must never touch it.
# ---------------------------------------------------------------------------


def test_retention_override_is_carried_through():
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {
                        'gotosocial': {
                            'policy': 'critical',
                            'retention': {'hourly': 6, 'daily': 7},
                        },
                    },
                },
            },
        },
    }

    gotosocial = next(
        d
        for d in datasets_with_policy(zfs)
        if d['dataset'] == 'fastpool/compositions/gotosocial'
    )
    assert gotosocial['retention'] == {'hourly': 6, 'daily': 7}


def test_dataset_without_retention_override_has_no_retention_key():
    zfs = {
        'fastpool': {
            'datasets': {
                'scratch': {'policy': 'high'},
            },
        },
    }

    scratch = next(
        d for d in datasets_with_policy(zfs) if d['dataset'] == 'fastpool/scratch'
    )
    assert 'retention' not in scratch


def test_retention_override_does_not_change_replication():
    """The whole point: fewer local snapshots, same off-site protection."""
    zfs = {
        'fastpool': {
            'datasets': {
                'compositions': {
                    'policy': 'low',
                    'datasets': {
                        'gotosocial': {
                            'policy': 'critical',
                            'retention': {'hourly': 6, 'daily': 7},
                        },
                    },
                },
            },
        },
    }

    assert names(offsite_datasets(zfs)) == ['fastpool/compositions/gotosocial']
    assert names(backup_datasets(zfs)) == ['fastpool/compositions/gotosocial']
