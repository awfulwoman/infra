# Bootstrap PiKVM server

This role bootstraps a [PiKVM](https://pikvm.org/) server, an Arch-based distribution that turns a Raspberry Pi into a KVM over IP.

It includes `system-pikvm` — the role that does the actual PiKVM setup, run with `no_log` because it handles account credentials — and refreshes the apt cache.

Currently unused: `playbooks/hosts/raspberry-pi4-2gb-pikvm/core.yaml` applies `system-pikvm` directly. The `bootstrap_ubuntu_*` variables in `defaults/main.yaml` are unused leftovers from `bootstrap-ubuntu-server`.
