import pytest

from dns_records import DuplicateLabelError, derive_dns_records


def test_fixed_single_host_service():
    hosts = {
        "minipc-8gb-homebrain": {
            "fqdn": "minipc-8gb-homebrain.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.130",
            "compositions": ["gitea"],
        },
    }
    compositions = {"gitea": ["gitea"]}

    result = derive_dns_records(hosts, compositions)

    assert result == {
        "a_records": {
            "minipc-8gb-homebrain": {
                "name": "minipc-8gb-homebrain.xberg.ber.example.test",
                "target": "100.80.1.130",
            },
        },
        "cnames": {
            "gitea": "minipc-8gb-homebrain.xberg.ber.example.test",
        },
    }


def test_per_host_label_derived_from_host_name():
    hosts = {
        "minipc-8gb-homebrain": {
            "fqdn": "minipc-8gb-homebrain.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.130",
            "compositions": ["zfs-api"],
        },
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": ["zfs-api"],
        },
    }
    compositions = {"zfs-api": ["zfs-api.{host}"]}

    result = derive_dns_records(hosts, compositions)

    assert result["cnames"] == {
        "zfs-api.minipc-8gb-homebrain": "minipc-8gb-homebrain.xberg.ber.example.test",
        "zfs-api.server-64gb-storage": "server-64gb-storage.xberg.ber.example.test",
    }


def test_per_host_label_override():
    hosts = {
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": [
                {"composition": "jellyfin", "labels": ["media"]},
            ],
        },
    }
    compositions = {"jellyfin": ["jellyfin", "jellyfin-vue"]}

    result = derive_dns_records(hosts, compositions)

    assert result["cnames"] == {
        "media": "server-64gb-storage.xberg.ber.example.test",
    }


def test_two_instances_of_one_composition_on_one_host():
    hosts = {
        "minipc-8gb-homebrain": {
            "fqdn": "minipc-8gb-homebrain.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.130",
            "compositions": [
                {"composition": "syncthing", "name": "personal", "labels": ["sync-personal"]},
                {"composition": "syncthing", "name": "shared", "labels": ["sync-shared"]},
            ],
        },
    }
    compositions = {"syncthing": ["syncthing"]}

    result = derive_dns_records(hosts, compositions)

    assert result["a_records"] == {
        "minipc-8gb-homebrain": {
            "name": "minipc-8gb-homebrain.xberg.ber.example.test",
            "target": "100.80.1.130",
        },
    }
    assert result["cnames"] == {
        "sync-personal": "minipc-8gb-homebrain.xberg.ber.example.test",
        "sync-shared": "minipc-8gb-homebrain.xberg.ber.example.test",
    }


def test_labels_override_works_even_when_composition_has_no_declared_subdomains():
    """A composition with no composition_dns_subdomains declared at all
    never appears in the compositions dict passed in here. An explicit
    labels: override must not need a fallback lookup into
    compositions[name] in that case - Python evaluates a dict.get(key,
    default) call's default argument eagerly regardless of whether key is
    present, so a naive `entry.get("labels", compositions[name])` raises
    KeyError even when labels is given and the fallback is never actually
    used. (Caught for real when composition-chives briefly went through a
    phase of having no composition_dns_subdomains of its own; chives no
    longer has this shape, but the underlying eager-evaluation bug this
    guards against is unrelated to chives specifically.)
    """
    hosts = {
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": [
                {"composition": "undeclared-example", "labels": []},
            ],
        },
    }
    compositions = {}  # undeclared-example has no composition_dns_subdomains

    result = derive_dns_records(hosts, compositions)

    assert result["cnames"] == {}


def test_duplicate_label_across_hosts_raises_naming_composition_and_hosts():
    hosts = {
        "minipc-8gb-homebrain": {
            "fqdn": "minipc-8gb-homebrain.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.130",
            "compositions": ["gitea"],
        },
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": ["gitea"],
        },
    }
    compositions = {"gitea": ["gitea"]}

    with pytest.raises(DuplicateLabelError) as exc_info:
        derive_dns_records(hosts, compositions)

    message = str(exc_info.value)
    assert "gitea" in message
    assert "minipc-8gb-homebrain" in message
    assert "server-64gb-storage" in message


def test_all_of_a_compositions_default_labels_are_derived():
    """jellyfin-vue is declared in composition_jellyfin_subdomains but is
    missing from server-64gb-storage's hand-maintained cnames list today
    (the drift #262 exists to fix). Once derivation is authoritative, both
    of the composition's declared labels must appear — neither can be
    silently dropped the way jellyfin-vue currently is.
    """
    hosts = {
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": ["jellyfin"],
        },
    }
    compositions = {"jellyfin": ["jellyfin", "jellyfin-vue"]}

    result = derive_dns_records(hosts, compositions)

    assert result["cnames"] == {
        "jellyfin": "server-64gb-storage.xberg.ber.example.test",
        "jellyfin-vue": "server-64gb-storage.xberg.ber.example.test",
    }


def test_silo_abs_retirement_flag_false_pins_labels_and_standalone_reclaims():
    """The composition_dns_subdomains lookup reads role defaults as plain
    YAML, so the ABS-compat flag cannot live inside silo's declared list. A
    host that disables the endpoint pins the rendered label list on its
    silo entry; the restored composition-audiobookshelf re-claims the label
    in the same change, and derivation must yield exactly one
    audiobookshelf CNAME — the shape the infra-named duplicate-CNAME
    assertion accepts.
    """
    hosts = {
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": [
                {"composition": "silo", "labels": ["silo", "jellyfin"]},
                "audiobookshelf",
            ],
        },
    }
    compositions = {
        "silo": ["silo", "jellyfin", "audiobookshelf"],
        "audiobookshelf": ["audiobookshelf"],
    }

    result = derive_dns_records(hosts, compositions)

    assert result["cnames"] == {
        "silo": "server-64gb-storage.xberg.ber.example.test",
        "jellyfin": "server-64gb-storage.xberg.ber.example.test",
        "audiobookshelf": "server-64gb-storage.xberg.ber.example.test",
    }


def test_silo_label_claimed_on_two_hosts_raises_duplicate():
    """The misconfiguration the flag's drop rule exists to prevent: a silo
    host that forgot the pin keeps claiming audiobookshelf while the
    standalone composition serves the label from another host in the DNS
    group. Derivation must fail loudly - DuplicateLabelError is the failure
    the infra-named duplicate-CNAME assertion also surfaces as. Within one
    host the same label collapses silently by design (one CNAME, same
    target), so the across-host case is the loud tripwire.
    """
    hosts = {
        "minipc-8gb-homebrain": {
            "fqdn": "minipc-8gb-homebrain.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.130",
            "compositions": ["audiobookshelf"],
        },
        "server-64gb-storage": {
            "fqdn": "server-64gb-storage.xberg.ber.example.test",
            "tailscale_ipv4": "100.80.1.116",
            "compositions": [
                {"composition": "silo", "labels": ["silo", "jellyfin", "audiobookshelf"]},
            ],
        },
    }
    compositions = {
        "silo": ["silo", "jellyfin", "audiobookshelf"],
        "audiobookshelf": ["audiobookshelf"],
    }

    with pytest.raises(DuplicateLabelError) as exc_info:
        derive_dns_records(hosts, compositions)

    assert "audiobookshelf" in str(exc_info.value)
