#!/usr/bin/python
# -*- coding: utf-8 -*-
"""Managed MCP servers and the per-profile toggles that switch them on and off.

The servers themselves are defined once, for every profile, in the managed
scope file (templates/managed-config.yaml.j2). A profile only needs to hold
the on/off choice, and `hermes mcp enable|disable` (and the dashboard toggle)
can only flip a server that already has an entry in the profile's own
config.yaml. So the role writes one `enabled: true|false` entry per managed
server the profile has no entry for, and never touches an entry that is
already there: after the seed the toggle belongs to Hermes, the user and the
agents the user directs.

The pure logic has no Ansible dependency, so it is unit tested directly;
FilterModule is the thin adapter that turns a bad declaration into an
AnsibleFilterError.
"""

import copy


def hermes_mcp_definitions(servers):
    """The managed-scope form of composition_hermes_mcp_servers.

    A key set in the managed layer wins in every profile and cannot be
    changed there, so `enabled` must not be set: each profile owns it. The
    root table's `enabled: true` is dropped (it is what the servers do by
    default); a server that says `enabled: false` is refused rather than
    silently switched on for every profile.
    """
    definitions = {}
    for name, server in (servers or {}).items():
        server = copy.deepcopy(server or {})
        if server.get("enabled") is False or server.get("disabled") is True:
            raise KeyError(f"mcp server {name!r} is declared disabled; leave it out of "
                           "composition_hermes_mcp_servers and let the profile seed say which servers start off")
        server.pop("enabled", None)
        server.pop("disabled", None)
        definitions[name] = server
    return definitions


def hermes_mcp_seed(config, servers, enabled=None):
    """Return `config` with a toggle entry for each server it lacks one for.

    `servers` is the managed server names (the keys of
    composition_hermes_mcp_servers). `enabled` names the ones that start on;
    every other server starts off. None means all start on. Entries that
    exist, whatever they hold, are left alone, and nothing is ever removed.
    """
    unknown = sorted(set(enabled or []) - set(servers))
    if unknown:
        raise KeyError(f"mcp_enabled names {unknown}, which are not in composition_hermes_mcp_servers")

    result = copy.deepcopy(config) if config else {}
    current = result.get("mcp_servers")
    if not isinstance(current, dict):
        current = {}
    on = set(servers) if enabled is None else set(enabled)

    added = {name: {"enabled": name in on} for name in sorted(servers) if name not in current}
    if added:
        result["mcp_servers"] = {**current, **added}
    return result


class FilterModule(object):
    """Custom filters for managed Hermes profiles"""

    def filters(self):
        return {
            "hermes_mcp_definitions": self.hermes_mcp_definitions,
            "hermes_mcp_seed": self.hermes_mcp_seed,
        }

    def hermes_mcp_definitions(self, servers):
        from ansible.errors import AnsibleFilterError

        try:
            return hermes_mcp_definitions(servers)
        except KeyError as error:
            raise AnsibleFilterError(str(error.args[0]))

    def hermes_mcp_seed(self, config, servers, enabled=None):
        from ansible.errors import AnsibleFilterError

        try:
            return hermes_mcp_seed(config, list(servers), enabled)
        except KeyError as error:
            raise AnsibleFilterError(str(error.args[0]))
