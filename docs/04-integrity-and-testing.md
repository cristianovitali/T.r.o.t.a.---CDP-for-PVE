# Data integrity and testing

**Safety rule:** use only disposable VMs and test volumes until recovery has been repeatedly validated.

## Minimum correctness properties
- No silent loss, duplication or reordering of acknowledged writes.
- Explicit semantics for guest completion versus local persistence and remote acknowledgment.
- Correct flush/FUA and write ordering behavior.
- Crash-consistent journal checkpoints and deterministic replay.
- Stable disk identity across restart; safe response to disk replacement or resizing.
- Explicit fail-open/fail-closed policy and observable protection state.
- Cross-disk consistency requirements documented and tested.

## Test matrix
| Scenario | Required observation |
| --- | --- |
| Sequential and random writes | Source/replica hashes match at selected checkpoints |
| Flush/FUA and guest fsync | Recovery respects durable ordering |
| Network loss and reconnect | No silent gap; explicit lag/resync state |
| Receiver restart | Replay and idempotence validated |
| Source host crash | Recoverable checkpoint with documented RPO |
| Disk full / slow receiver | Bounded queue and defined guest behavior |
| VM migration | Protection either preserved or explicitly suspended |
| Multiple disks | Coordinated consistency-group recovery |
| Disk resize / hotplug | Identity and journal state remain correct |

Collect latency, throughput, queue depth, replication lag and recovery validation results. A successful TCP connection alone is **not** evidence of correct replication.
