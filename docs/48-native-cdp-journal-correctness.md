# Iteration 48 — Native CDP journal correctness model

## Scope and result

A disposable-file model exercised 32 receiver fault scenarios and verified 100 historical consistency-group cuts byte for byte. It also identified two unresolved source-side durability states with the same durable intent and no commit marker. These results support a serial receiver design and define the next experiments. Physical crash durability and QEMU integration need separate validation.

## Candidate contract

- Capture individual writes with stable group, volume and ownership epoch identities; assign a monotonically increasing group sequence. Resolve rejected/failed sequence reservations explicitly or mark a coverage gap. A recovery cut covers a contiguous, verified group prefix across member volumes. Application-consistent cuts require guest coordination. Ordinary data writes, zero, discard, flush and FUA each need specified semantics.
- A sender records intent and outcome. A crash after intent but before durable outcome can leave the local write either durable or absent. In both cases software can see the same log prefix. Do not replay every ambiguous intent remotely or publish an exact recovery cut across this gap. First validate atomic coupling, a local redo authority, or conservative invalidation and resynchronization. A simple pair of fsync calls cannot prove atomicity across the source disk and sender log.
- A receiver validates identity, epoch, sequence, length and checksum. Persist new data and the original preimage before modifying the replica. After replica durability, publish the applied checkpoint durably. Recovery replays absolute writes from the durable contiguous journal and uses their original preimages. Duplicate identity plus identical content is idempotent. Conflicting duplicates, an invalid checkpoint or corruption inside an acknowledged prefix require fail-closed recovery. Only an uncommitted malformed tail may be discarded and retransmitted.
- Distinguish guest completion, receive, remote journal durability and replica apply. The sender may release retransmission data only against the receiver's contiguous durable acknowledgement. Historical retention has separate rules covering bookmarks, active access sessions and replication direction changes.

## Reproducing the bounded model

Use two five-byte files initially containing `00000` and `11111`. Replay in order: disk 0 offset 0 `ABCD`, disk 1 offset 1 `uvw`, disk 0 offset 2 `xy`, disk 1 offset 0 `Q`. For each write, restore the preceding prefix and simulate failure before append, during a truncated or corrupt append, after a complete journal record, during partial apply, after apply before checkpoint, after checkpoint, and after checkpoint with lost ACK. Reopen the files, scan checksummed sequential records, replay after the simulated checkpoint, then undo each record in reverse. Compare both images at every cut with an independently generated forward prefix.

The model used Python file I/O and called fsync on fault-injected writes. Checkpoint position and crash timing were simulated. Lost ACK was modeled as a durable prefix, without exercising a transport or duplicate receipt. Group operations were serialized. Concurrent writes, FUA, flush barriers, discard, generation fencing, journal wrap and real power loss remain untested.

## Next gate

Model tracking loss and concurrent Full Sweep, then evaluate Image Access and ownership handoffs. Run real journal/checkpoint failure injection on disposable storage and validate the source-side durability decision before enabling capture in a VM.
