#!/usr/bin/python
# -*- coding: utf-8 -*-
"""Every silo consumer of composition_silo_audiobookshelf_enabled applies the
same one-entry drop rule: with the flag false, the Audiobookshelf-compatible
surface (the audiobookshelf DNS label, the Audiobooks library, and the
audiobookshelf predecessor teardown) moves back to the standalone
composition-audiobookshelf. The pure logic has no dependency on Ansible, so
it is unit tested directly; FilterModule is the thin Ansible-facing adapter.

The drop must agree across the three consumers: if the DNS label dropped but
the predecessor teardown did not, the restored composition would be deleted
moments after its CNAME re-entered the zone.
"""


def _flag_enabled(value):
    # Host vars may carry the string form ("false") the way Ansible's
    # `| bool` test accepts; tolerate the same spellings here.
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1", "on")
    return bool(value)


def silo_abs_subdomains(composition_dns_subdomains, composition_silo_audiobookshelf_enabled):
    """DNS labels the silo composition claims, given the ABS-compat flag.

    With the flag false the standalone composition-audiobookshelf owns the
    `audiobookshelf` label; silo claiming it too would make the infra-named
    duplicate-CNAME assertion reject the whole zone.
    """
    labels = list(composition_dns_subdomains or [])
    if _flag_enabled(composition_silo_audiobookshelf_enabled):
        return labels
    return [label for label in labels if label != "audiobookshelf"]


def silo_abs_libraries(composition_silo_libraries, composition_silo_audiobookshelf_enabled):
    """Libraries silo provisions, given the ABS-compat flag.

    With the flag off, audiobook files belong to the standalone
    composition-audiobookshelf, so provisioning stops maintaining the Silo
    Audiobooks library. An existing library is left in place; only
    re-provisioning is skipped.
    """
    libraries = list(composition_silo_libraries or [])
    if _flag_enabled(composition_silo_audiobookshelf_enabled):
        return libraries
    return [lib for lib in libraries if lib.get("name") != "Audiobooks"]


def silo_abs_predecessors(composition_silo_predecessors, composition_silo_audiobookshelf_enabled):
    """Predecessor projects the silo role stops and removes, given the flag.

    With the flag off the standalone composition-audiobookshelf is deployed
    again from its preserved compose directory, so it must no longer be
    listed as a predecessor: retiring it would `docker compose down` the
    project the rollback just resurrected.
    """
    predecessors = list(composition_silo_predecessors or [])
    if _flag_enabled(composition_silo_audiobookshelf_enabled):
        return predecessors
    return [name for name in predecessors if name != "audiobookshelf"]


class FilterModule(object):
    """Filters keyed to the ABS-compatibility flag."""

    def filters(self):
        return {
            "silo_abs_subdomains": silo_abs_subdomains,
            "silo_abs_libraries": silo_abs_libraries,
            "silo_abs_predecessors": silo_abs_predecessors,
        }
