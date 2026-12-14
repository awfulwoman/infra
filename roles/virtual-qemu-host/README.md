# Virtual QEMU Host

Configures an Ubuntu host as a QEMU/KVM hypervisor with libvirt. It installs
the full virtualisation stack, adds the Ansible user to the `libvirt` and
`kvm` groups, loads the `vhost_net` kernel module, and defines and starts
libvirt's default NAT network. It also tunes `qemu.conf` for Ubuntu hosts
with VM images on ZFS. Today this role runs on `server-64gb-storage`, the
hypervisor for the VMs managed by `infra-private-resources`.

## Default NAT network

A VM using libvirt's `default` network cannot start unless that network is
defined and active — and a host that was rebuilt, or whose network was
stopped by hand, does not have it running. The role writes
`/usr/share/libvirt/networks/default.xml` (virbr0 NAT, 192.168.122.0/24 with
DHCP), then defines the network only when it is missing: redefining an
active network changes its bridge MAC, which libvirt refuses while it runs.
It starts the network, asserts it is active, and marks it autostart.

## qemu.conf

- `security_driver = "none"` — Ubuntu uses AppArmor, not SELinux; without
  this, libvirt can refuse to start VMs.
- `user = "{{ ansible_user }}"` and `group = "libvirt"` — QEMU processes
  run as the Ansible user instead of `libvirt-qemu`, which simplifies file
  permission management for VM images stored on ZFS datasets.
- Every change to the file notifies a `Restart libvirtd` handler.

## Design Notes

- `vhost_net` enables kernel-bypass networking for VMs, reducing CPU
  overhead for network-heavy workloads.
- Adding the user to the `libvirt` and `kvm` groups notifies the playbook's
  `Reboot host` handler: group membership needs a new session to take
  effect.
- The `templates/storage/` Terraform files are dormant: no task renders or
  applies them. VM provisioning with Terraform is the job of
  [`infra-private-resources`](../infra-private-resources/README.md), which
  runs on the hypervisor next to this role.

## Deploy

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags virtual-qemu-host
```
