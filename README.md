# T.r.o.t.a. — CDP for PVE

Independent research project exploring continuous block-level data protection (CDP) for Proxmox VE.

**Experimental prototype — not production-ready.** Use disposable files and test VMs only. No changes to Proxmox VE or QEMU source are included.

## Objectives

- Capture guest block writes and ordering barriers without relying on periodic storage snapshots as the replication mechanism.
- Maintain a bounded journal with recoverable point-in-time cuts and consistency groups.
- Replicate asynchronously first; evaluate synchronous replication and explicit degradation later.
- Isolate replica and journal write authority; provide independent recovery and test access.
- Validate correctness and failure handling before evaluating production performance.

## Current state

The original Python/SQLite prototype models transactional writes, DO/UNDO history, ordered replay, offline batch transfer, historical export and a read-only lab console. An NBD capture adapter and a local I/O test harness are included. Live VM capture, continuous inter-host replication, durable fencing and real power-loss qualification remain pending. The integrity audit documents known limitations; an aligned status does not prove recoverability.

## Try the prototype

Linux, Python 3.11+ and SQLite:

```sh
python3 -m unittest discover -s prototypes/native-cdp -v
python3 prototypes/native-cdp/lab.py
```

See [prototype instructions](prototypes/native-cdp/README.md), [next I/O tests](docs/lab-next-io-tests.md), and [test results](docs/59-native-cdp-transactional-prototype.md).

## Research notes

- [Correctness requirements](docs/04-integrity-and-testing.md)
- [Tracking and resynchronization](docs/49-tracking-recovery-and-image-access.md)
- [QEMU capture and synchronous replication](docs/51-qemu-integration-and-synchronous-replication.md)
- [Nested PVE test environment and smoke test](docs/61-nested-esxi-proxmox-lab.md)
- [Publication validation](docs/publication-validation.md)
- [Journal correctness](docs/48-native-cdp-journal-correctness.md)
- [Source process crash](docs/53-source-write-outcome-and-process-crash.md)
- [Receiver retransmission](docs/54-receiver-retransmission-and-durable-ack.md)
- [Architecture review](docs/architecture-review-native-cdp.md)
- [Decision audit and known defects](docs/decision-audit-native-cdp.md)
- [Offline lab procedure](docs/60-offline-journal-replica-and-console.md)
- [Journal isolation](docs/adr/0005-protect-journal-and-replica-test-access.md) and [storage trust boundary](docs/adr/0006-pve-and-storage-trust-boundary.md)

## License

Required Notice: Copyright 2026 Cristiano Vitali.

Original project software is provided under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). Personal, research and noncommercial lab use is permitted subject to its terms. Commercial use requires separate permission. Third-party software remains subject to its own licenses. This repository is source-available, not an OSI-approved open-source project.

Independent project, not affiliated with or endorsed by Proxmox Server Solutions GmbH. Research results are scoped to their documented test conditions.
