# Move the nightly runs to Playrunner

Use the [cutover spec](https://github.com/awfulwoman/meta/blob/main/specs/playrunner/05-semaphore-cutover.md)
after the controller, both runners, self-updates and the schedule clock pass
their deployment checks. Semaphore owns the live schedules until the switch.

## Bootstrap

1. Publish the Playrunner `v0.2.0` image before applying the infra changes.
2. Record current Playrunner health and check for waiting or active runs.
   Wait for them to finish. Back up the existing state volume while it is
   idle, using a SQLite-consistent backup or a snapshot of the stopped service.
3. Use an executor outside Playrunner to apply camina's `composition` tag with
   `target_composition=playrunner`. Camina's nightly run skips the composition
   while `only_when_targeted` is set.
4. Verify the controller, both runners and the nine disabled schedules. Test
   a harmless run through the API. Prove a one-service-at-a-time self-update
   and its sibling handoff before removing the bootstrap guard.

## Rehearse

Camina reuses the existing `Semaphore scheduled runs (camina)` check for the
Playrunner clock. It retains the name and any existing integrations. If none
are assigned, the role uses the project's existing email integration. The
check uses a five-minute interval with ten minutes of grace.
Individual job outcomes are available through the Playrunner API; there is no
per-job email alert from this setup.

1. Use a harmless smoke playbook to verify schedule history, Healthchecks.io
   notifications and recovery after a controller restart.
2. Audit each real playbook before using it in a check-mode rehearsal. Ansible
   can still change a host when a task sets `check_mode: false`. If a playbook
   is not safe, rehearse its schedule with the smoke playbook instead.
   Review interruption retries too. A command already handed to a managed
   host may keep running after an SSH disconnect.
3. Use a separate rehearsal window. Check both schedulers for running and
   queued work first: Semaphore does not take Playrunner's host locks.

## Switch

1. Disable the Semaphore schedules in inventory and deploy that change.
   Removing entries from inventory does not disable existing schedules.
2. Verify the schedules are inactive in Semaphore. Wait for any queued or
   running task to finish or cancel it and confirm it stopped.
3. Deploy the production Playrunner schedule file. Check `GET /api/v1/schedules`
   for valid schedules and the expected next fire times in Europe/Berlin.
4. Check the first two nights against the expected list of schedules. Check
   each run's result, including any follow-up for a Playrunner update.

## Roll back

1. Disable all Playrunner schedules and deploy the configuration. Verify that
   the clock cannot accept any more scheduled work.
2. Inspect Playrunner's waiting, running and lost runs, including retries and
   handoffs. Wait for them to finish, or cancel them and confirm execution
   stopped. A stale heartbeat alone does not prove a runner stopped.
3. Re-enable the Semaphore schedules and verify their next fire times. Restore
   the reused heartbeat check to the nightly configuration by running
   `playbooks/utility/semaphore-heartbeat.yaml` from outside Semaphore.

Keep Semaphore and its state during the fallback period in the spec. Before
removing it, verify the state backup can be restored. Remove gateway tools,
monitoring references and Semaphore credentials only after the fallback period.
Keep the reused Healthchecks.io check: it now monitors Playrunner.
