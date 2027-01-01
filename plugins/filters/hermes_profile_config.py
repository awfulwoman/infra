#!/usr/bin/python
# -*- coding: utf-8 -*-
"""Merge a managed Hermes profile's declared state into its config.yaml.

Hermes owns a profile's config.yaml (it seeds it at create time and keeps
writing bookkeeping into it), so the role cannot render the file whole the
way it renders the launch profile's. It declares the keys it owns
(composition_hermes_profiles) and merges them into the file's current
content instead. The pure logic has no Ansible dependency, so it is unit
tested directly; FilterModule is the thin adapter that turns a bad
declaration into an AnsibleFilterError.
"""

import copy


def deep_merge(base, override):
    """Recursive dict merge; lists and scalars in `override` replace."""
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def hermes_profile_config(seed, declaration, root_servers):
    """Return `seed` with the declaration applied.

    `config` deep-merges into the seed. `mcp_servers`, when declared, is set
    to exactly the named root servers, each deep-merged with its override;
    when it is not declared the seed's mcp_servers is left alone (the
    agentmemory profile's own tasks own theirs). Keys the declaration does
    not mention are never touched.
    """
    result = deep_merge(seed or {}, declaration.get("config") or {})

    if declaration.get("mcp_servers") is not None:
        servers = {}
        for name, override in declaration["mcp_servers"].items():
            if name not in root_servers:
                raise KeyError(f"mcp server {name!r} is not in composition_hermes_mcp_servers")
            servers[name] = deep_merge(root_servers[name], override or {})
        result["mcp_servers"] = servers

    return result


class FilterModule(object):
    """Custom filters for managed Hermes profiles"""

    def filters(self):
        return {"hermes_profile_config": self.hermes_profile_config}

    def hermes_profile_config(self, seed, declaration, root_servers):
        from ansible.errors import AnsibleFilterError

        try:
            return hermes_profile_config(seed, declaration, root_servers)
        except KeyError as error:
            raise AnsibleFilterError(str(error.args[0]))
