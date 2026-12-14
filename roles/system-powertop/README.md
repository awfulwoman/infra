# System PowerTOP

Installs PowerTOP and runs `powertop --auto-tune` as a one-shot systemd
service, applying power-saving values to all tunables on the host.

The service ships as a static file (`powertop.service`, `Type=oneshot`,
`RemainAfterExit=true`). The role starts it on each run but does not enable
it, so the tuning is applied when the playbook runs, not at boot; enable the
unit if boot-time tuning is wanted.

## Design Notes

- The role has no configuration variables. It is intentionally simple and opinionated.
- The role suits always-on servers where power draw matters but hard real-time performance does not matter.
- Currently unused: the only assignment is commented out in `playbooks/hosts/server-64gb-storage/core.yaml`.
