# Iteration 53 — Source write outcome under process crash

An offline fixture exercised **42 real SIGKILL events**, using two disposable six-byte files on ext4 and one checksummed journal. Each case started from a known prefix. The parent waited for the child to signal a specific stage, killed it, reaped it, and reopened the journal and volumes. The fixture called fsync at the documented durability boundaries.

## Methods and results

The initial file contents were `000000` and `111111`. The ordered writes were volume 0 offset 0 `ABCD`, volume 1 offset 1 `PQRS`, and volume 0 offset 2 `xy`. Each of the three writes was interrupted at seven stages for each design. The overlap deliberately checks replay order.

| Design | Interruption stages | Result |
| --- | --- | --- |
| Durable redo as source authority | Before commit, after an explicitly truncated record, after commit fsync, after partial data write, after complete data write before data fsync, after data fsync, after simulated guest acknowledgement | 21/21 recovered the expected prefix byte for byte, including after replaying it twice. In 12 cases a committed write had no guest acknowledgement and was retained by design. |
| Intent and outcome with conservative recovery | Before intent, after intent fsync, after partial data write, after complete data write before data fsync, after data fsync, after outcome fsync, after simulated guest acknowledgement | 21/21 classified consistently. In 12 cases the pending intent indicated a coverage gap. The data files showed the entire write in six, no change in three, and a partial write in three. A remembered intent alone cannot classify these cases. |

## Contract implications

- **Redo authority.** A valid commit in the source journal defines the outcome. The authoritative path must materialize committed writes or serve them from the log before allowing reads or later overlapping writes. Downstream failures after commit require repair or fencing. A transport failure or lost response after commit can leave an operation committed without a guest acknowledgement. A deterministic pre-commit rejection and an uncertain post-commit result are materially different. Prove that the chosen QEMU frontend and backend can represent the latter without promising that the write was discarded.
- **Conservative recovery.** Persist intent before attempting any write and persist the final outcome before advertising the associated interval as complete. An unresolved or partially applied intent blocks new exact recovery points across that group boundary. Retain the earlier verified prefix, report the gap, and re-establish coverage with the full-sweep contract (planned). If intent cannot be recorded, fail or durably invalidate coverage before permitting untracked I/O. A storage error cannot be represented as an untouched range by default.
- For this fixture the model knew where the deliberately incomplete record was written. Production recovery must establish that damage lies beyond the committed prefix before truncating. Segment rotation, retirement checkpoints and record framing require explicit validation.

## Limits and next gate

This was a process crash, with the OS and host storage still running. Complete writes visible after SIGKILL may still have been in the page cache. The experiment did not establish host power-loss behavior, persistence of an entire unsynced commit record, torn-sector behavior, real ENOSPC/EIO, concurrent I/O or QEMU flush/FUA behavior. The partial writes were explicitly injected and the guest ACK was represented by a pipe signal. Evaluate retransmit and durable ACK handling separately. The first live VM experiment needs a disposable QEMU runtime and a pinned frontend/backend configuration.
