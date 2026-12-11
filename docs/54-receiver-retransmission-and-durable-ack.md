# Iteration 54 — Receiver retransmission and durable acknowledgements

Extends [iteration 48](48-native-cdp-journal-correctness.md) and the process-crash work in [iteration 53](53-source-write-outcome-and-process-crash.md). The receiver used real Unix stream sockets between processes and a disposable file. A parent killed the receiver with SIGKILL after an explicit stage signal, reopened the file and retried the same write identity. Restart processing ran in the parent with a fresh journal read.

## Test and result

Use one group, epoch 7 and three ordered writes with distinct payloads. Before each scenario, persist the known earlier prefix. Kill the receiver before append, after a deliberately incomplete tail, after a complete unsynced record, after fsync before ACK, after an ACK sent but discarded by the sender, or after an ACK observed by the sender. For the last two cases the child sends the ACK through the socket. On retry, reject invalid requests, treat a byte-identical existing record as a duplicate and fsync before acknowledging it, or replace the known incomplete tail and append the missing record. Check the exact journal contents and the resulting cumulative acknowledgement after each retry.

- 18 receiver crashes. Six retries appended a missing record. Twelve deduplicated a complete record, including the three complete but previously unsynced records still visible to the running OS.
- In all cases, the sender's last observed ACK stayed within the receiver's recovered prefix. The retry established the expected prefix and record contents.
- 54 invalid submissions were rejected without mutating the fixture journal: one stale-epoch request, one conflicting duplicate and one sequence gap per crash scenario. The receiver epoch was fixed for these checks.

## Protocol implications

- Keep the retransmission payload until the sender validates a cumulative durable ACK for the intended group and epoch, within the prefix actually sent. Ignore stale ACKs and do not advance the sender watermark based on a transport delivery signal.
- Durable acknowledgement covers the remote journal prefix. Replica apply has its own checkpoint and may lag. A duplicate is success only when the original identity and content match. The same identity with different content signals divergence and warrants fencing or explicit reconciliation.
- After restart, bytes visible in the OS cache may precede the last proven durable boundary or extend past it. If a valid complete record is eligible for acceptance, confirm durability again before sending a new ACK. A production receiver also needs a durable recovery boundary to distinguish a damaged acknowledged prefix from a disposable tail. Damage at or below that boundary must fail closed.
- Retrying the same sequenced replication write is distinct from deduplicating an arbitrary guest request. The outcome rules for unacknowledged source writes remain those in iteration 53.

## Limits and next evidence

The fixture did not implement an actual inter-host protocol, read/write concurrency, a membership or epoch handoff, authentication, sender crash recovery, or device-level persistence. Post-restart request and response classification ran in the test parent. The interrupted-tail location was injected, and fsync was issued on ordinary test files with the host left up. Next test a pinned QEMU frontend/backend, overlapping I/O, FLUSH/FUA, backend EIO and host-loss durability.
