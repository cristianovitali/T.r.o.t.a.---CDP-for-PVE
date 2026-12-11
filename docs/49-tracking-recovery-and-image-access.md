# Iteration 49 — Tracking recovery and Image Access

## Full Sweep and coverage

A candidate approach is to copy or compare ranges while recording a fresh continuous stream. Read each range with its exact group-sequence boundary under the same write-ordering mechanism, then replay subsequent committed writes for that range. Split overlapping writes at range boundaries only after assigning group identity and order. Equality checks can skip transfer only when both compared versions are fenced and identified. Publish a new recoverable base after all member volumes are covered, replay is contiguous to a common cut, and the base and manifest are durable. Expose any gap in prior history.

In a synthetic model, two volume scans interleaved with three ordered writes, one overlapping a prior write. Across all 20 schedules, replay from per-volume boundaries reconstructed all 40 eligible cuts byte for byte. Independent reads without replay missed final bytes in 17 schedules. This model serialized reads and writes at their observation point and used entire volumes as ranges. It did not test coherence against in-flight device I/O, crashes during sweep.

Track recovery state separately from coverage validity and destination write authority. With valid tracking, retain changes until a durable ownership handoff establishes exactly which generation the receiver has. With invalid tracking, start Full Sweep. A second gap, resize or ownership change during the sweep must invalidate affected coverage. Preserve only previously verified recovery points whose journal data remains intact. A QEMU bitmap can help select ranges, but its dirty bits contain neither write history nor order.

## Policy for a discontinuity in native CDP

Resume by replay from the last durable remote acknowledgement when the same ownership generation and a complete ordered suffix can be verified. Outage duration alone does not determine whether replay is safe. Retiring older recovery points under the configured retention policy is normal when the receiver has already acknowledged the relevant records and the remaining recovery bases and history remain intact.

If a required write after the last verified cut is missing, persist the loss of history continuity and withhold new recovery points inside the gap. A validated destination base and complete dirty tracking can support a targeted transfer of changed ranges. If tracking is ambiguous or the destination base cannot be verified, require a Full Sweep of the consistency group. Establish source identity and exclusive write authority before either operation. Concurrent writes must be captured in a fresh ordered stream and reconciled with each range's scan boundary. Publish a new journal generation only after every member reaches the same verified durable group cut. Preserve earlier recovery points while their bases and history remain independently intact. See the [decision audit](decision-audit-native-cdp.md).

Acceptance cases include a long outage with intact backlog, interruption after the receiver committed but before the sender observed its ACK, an exhausted backlog with a missing record, and a Full Sweep with overlapping source writes. Full Sweep rebuilds a valid base for future recovery points. It cannot reconstruct missing historical states.


## Test access

See [journal and replica isolation](adr/0005-protect-journal-and-replica-test-access.md) for the independent test-clone design.

Reference: [QEMU dirty bitmaps](https://www.qemu.org/docs/master/interop/bitmaps.html).
