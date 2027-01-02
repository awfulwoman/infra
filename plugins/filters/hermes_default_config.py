#!/usr/bin/python
# -*- coding: utf-8 -*-
"""Apply the role's declared state to the launch profile's config.yaml.

Hermes owns the file: it stamps bookkeeping into it at boot and the user edits
it from the app. The role therefore cannot render it whole. It declares three
kinds of key instead and merges them into whatever the file holds now:

  enforce  nested scalars and lists that win on every apply (the API port, the
           terminal backend, the multiplex flag); a declared list is the
           whole list
  union    lists the role adds entries to and never removes from (the
           plugins it installs, the toolsets it disables), so what the user
           switched on in the app stays
  seed     starting values, written only where the file has none (the model),
           so the user's later choice is never reverted

Nothing the declaration does not name is touched. The pure logic has no
Ansible dependency so it is unit tested directly; FilterModule is the thin
adapter that turns a bad declaration into an AnsibleFilterError.
"""

import copy


def _as_mapping(value):
    return value if isinstance(value, dict) else {}


def enforce(base, declared):
    """Recursive merge where the declaration wins; lists and scalars replace."""
    merged = copy.deepcopy(_as_mapping(base))
    for key, value in declared.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = enforce(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def union(base, additions, path=""):
    """Add list entries the file lacks, in order, and remove nothing."""
    merged = copy.deepcopy(_as_mapping(base))
    for key, value in additions.items():
        here = f"{path}{key}"
        if isinstance(value, dict):
            current = merged.get(key)
            if current is not None and not isinstance(current, dict):
                raise ValueError(f"union: {here} is a mapping in the declaration but not in the file")
            merged[key] = union(current, value, here + ".")
        elif isinstance(value, list):
            current = merged.get(key)
            if current is not None and not isinstance(current, list):
                raise ValueError(f"union: {here} is a list in the declaration but not in the file")
            current = list(current or [])
            for item in value:
                if item not in current:
                    current.append(item)
            merged[key] = current
        else:
            raise ValueError(f"union: {here} must be a list or a mapping of lists")
    return merged


def seed(base, starting):
    """Write a value only where the file has none; an existing value, whatever it is, stays."""
    merged = copy.deepcopy(_as_mapping(base))
    for key, value in starting.items():
        current = merged.get(key)
        if current is None:
            merged[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(current, dict):
            merged[key] = seed(current, value)
    return merged


def hermes_default_config(current, declaration):
    """`current` with the declaration applied: seed, then enforce, then union."""
    unknown = sorted(set(declaration or {}) - {"enforce", "union", "seed"})
    if unknown:
        raise ValueError(f"unknown declaration section(s) {unknown}; use enforce, union, seed")
    result = copy.deepcopy(_as_mapping(current))
    result = seed(result, (declaration or {}).get("seed") or {})
    result = enforce(result, (declaration or {}).get("enforce") or {})
    result = union(result, (declaration or {}).get("union") or {})
    return result


class FilterModule(object):
    """Custom filters for the launch profile's config.yaml"""

    def filters(self):
        return {"hermes_default_config": self.hermes_default_config}

    def hermes_default_config(self, current, declaration):
        from ansible.errors import AnsibleFilterError

        try:
            return hermes_default_config(current, declaration)
        except ValueError as error:
            raise AnsibleFilterError(str(error))
