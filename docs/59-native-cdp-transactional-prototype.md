# Iteration 59 — Transactional native CDP prototype

The [prototype](../prototypes/native-cdp/README.md) exercises a single authority for the current image and its journal. This addresses the ambiguous two-store intent window from [iteration 53](53-source-write-outcome-and-process-crash.md) in a bounded local design.

## Implemented behavior

- One SQLite transaction commits source data, before/after bytes and the group sequence. A caller retry supplies the original sequence and operation identity. A matching duplicate succeeds without reapplying, and incompatible or out-of-order writes are rejected.
- The replica consumes an ordered source prefix, verifies group and history identity, and compares its overwritten bytes against the expected record digest. Its volume update and journal append commit together per write. A subsequent copy resumes from the last committed sequence.
- Read-only export reconstructs the requested cut by undoing later writes in reverse sequence. Apply a common cut across all group volumes. The bounded journal stops accepting writes when the retained DO/UNDO payload limit is reached.

## Verified locally

Nine tests passed under Python 3.12.14 and SQLite 3.53.1, with test databases on ext4. Four SIGKILL interruptions bracketed the source and replica commits. Before commit, the live data and journal reverted together. After commit, both remained present despite the caller not receiving acknowledgement. Retrying preserved the committed state. Other cases cover concurrent conflicting writes, duplicates, gaps, bounds, unrelated groups, replica preimage divergence, capacity backpressure, CLI export and historical cuts across two volumes. A seeded test replayed 200 writes across two volumes and checked all 201 group cuts against an independent byte-array model. The CLI walkthrough exported the expected ABCD and ABxy versions after overlapping writes.

## Next integration

This test validates process recovery on a running host. SQLite's transactions co-locate the bytes and history in this prototype. Porting the idea to a QEMU stack with independent backing files requires a storage authority and its own ordering proof. The prototype does not capture guest I/O or implement network replication. Keep the first QEMU experiment small and local and verify file-backed process-loss and power-loss behavior separately, with flush/FUA and storage errors as explicit scenarios.
