# Iteration 51 — QEMU integration and optional synchronous replication

## Capture candidates

The capture point must observe each logical mutation of a protected virtual disk and its ordering relative to completion. Stable disk and group identities must survive a changing QEMU node name, storage migration, and host restart. Pin the Proxmox `pve-qemu-kvm` and `qemu-server` versions before drawing implementation conclusions from upstream documentation.

| Candidate | Use and main validation cost |
| --- | --- |
| Native QEMU block filter above image format/backend | Candidate production capture. It can be designed to observe logical writes without binding the journal to qcow2 metadata or a backend layout. Validate that all legitimate mutation paths traverse the filter, graph changes preserve coverage, and integration survives package upgrades. Never infer that request submission order equals completion or durability order. |
| External NBD block backend over a local socket | Candidate for the first VM experiment. Put disposable disks behind a single owner with an instrumented write path. Exercise write, flush, FUA and reconnect behavior without first modifying Proxmox packages. Backend latency, additional failure modes, storage provisioning, migration and native graph integration must be assessed before proposing wider use. |
| QEMU storage daemon | Candidate for guestless ownership of replica disks and exports. An export only grants a form of access. It cannot establish write ownership by itself. |
| QMP dirty bitmap or Proxmox storage replication | Useful supporting mechanisms for range selection or periodic copies. QEMU documents bitmap granularity and invalid states, and Proxmox documents interval-based storage replication using snapshots. Neither stores the ordered, per-I/O payload history required for CDP. |

Start with two disposable raw files and one isolated VM when a runtime is available. Exercise a serialized reference path, then concurrent and overlapping writes. Keep ordinary writes, write-zeroes, discard and flush separate. For the first trial use discard disabled at the exposed device and verify what happens to zero writes before enabling any optimizations. Determine actual FUA behavior for the tested frontend and backend. Record the cache mode, and exclude `cache.no-flush=on` from durability testing. Before adding other backends, demonstrate ownership, error propagation, ordered writes and persistent recovery on the reference path. QEMU blkdebug can inject lower-level errors in a future runtime test.

## Test matrix

| Scenario | Pass condition |
| --- | --- |
| Overlapping requests, multi-queue, two disks | Replayed bytes match the expected committed group sequence. Bookmarks respect explicit ordering barriers and include all group members. |
| Guest flush/FUA and backend failure | Guest completion matches the configured durability boundary. An I/O error or uncertain commit is visible, and no exact recovery point crosses an unverified gap. |
| Local ENOSPC, network loss, remote journal saturation | Policy yields explicit backpressure, failure, or recorded degraded tracking state. No silent loss of coverage. |
| Kill/restart and stale owner | Durable journal/checkpoint remains replayable. Later epochs reject stale writes, duplicated requests and late acknowledgements. |
| Block graph changes and migration | Detect and cover resize, hotplug, block jobs, local and shared-storage migration, HA restart and out-of-band mutators. Unsupported transitions fail closed or visibly suspend protection. |
| Broader Proxmox storage | After disposable raw-file tests, verify one raw/QCOW2 path and selected intended backends such as ZFS zvol and Ceph RBD independently. Require parity of ordering and cache semantics. |

## Synchronous mode is optional


For a native strict mode, acknowledge success only once the source state is durably committed and the remote journal contains a recoverable, contiguous durable prefix through the required write. Remote replica apply can follow separately if journal replay is guaranteed. Persist the mode and its epoch. On a partition or failed remote commit, strict mode blocks or reports an error according to policy. Any explicit transition to asynchronous or tracking must expose the affected interval and loss of the strict RPO promise. A lost response leaves an uncertain result and requires idempotent reconciliation. Establish the durable group prefix before resuming strict mode after degradation.

For early sizing, with parallel local and remote persistence, completion time is bounded below by the slower of local durability and network RTT plus remote journal commit, before queueing and software overhead. With serialized local/remote commits those terms add. Measure tail latency, queue depths and sustained throughput on a specific backend. As an illustration, a 10 ms end-to-end completion time bounds a single outstanding request to about 100 IOPS. This is arithmetic and provides no product or deployment performance claim.

## Dynamic sync acceptance criteria



For the native implementation, evaluate **Async**, **Strict sync**, and **Dynamic sync** as distinct policies over the same ordered journal. The initial dynamic policy can use latency alone. Measure the path to a durable remote journal ACK and calibrate the two thresholds against guest I/O latency. Keep the configured policy, effective mode, switch reason and last recoverable remote point visible through the service API and GUI. During async fallback the source can continue with local durability and an accumulating backlog, bounded by the journal capacity policy. Remote RPO can increase. Record the interval and retain sequential replay while the journal covers it.

Before reporting a return to sync, drain the pending prefix and establish a durable transition boundary so later guest completions follow the strict contract. If continuity was lost, rebuild and verify a baseline before resuming protection. Test lag spikes, recovery with a nonempty backlog, link loss, journal exhaustion and process restart during each transition. Check effective mode and recovery coverage after each case.


## Product priorities and DRBD candidate

The project prioritizes a usable recovery GUI after functional replication and a later strict synchronous mode. Scheduled snapshots are outside the CDP data path. Represent recovery points as journal positions. An auxiliary snapshot, if ever evaluated for initialization or an export, must not define normal capture, replication cadence, or acknowledgement.

Evaluate DRBD as an optional block backend for the journal with a single writer. LINBIT documents Protocol C as confirming lower-layer writes after confirmation from local and remote backing storage. This does not by itself prove guest acknowledgement semantics. Test the complete chain from QEMU through the journal transaction and filesystem flush to the remote block commit. Verify that the journal can be reopened on the target and that its highest recoverable group cut includes every guest-acknowledged write when strict mode was active. Separately test link loss, a peer that is connected but not up to date, and promotion only after the previous writer is fenced. Log any explicit transition out of strict mode. Use only disposable resources in the current lab.

An initial GUI should show replication mode and actual health, the last recoverable remote point, history continuity and retention window, lag, and Full Sweep progress. Make the same semantics available via the service interface so the GUI can reflect the verified state and request a test export without modifying either production or the protected replica.

LINBIT reference: [DRBD 9 User Guide, replication modes](https://linbit.com/drbd-user-guide/drbd-guide-9_0-en/#s-replication-protocols).

## References

- [QEMU block drivers](https://www.qemu.org/docs/master/system/qemu-block-drivers.html), [storage daemon](https://www.qemu.org/docs/master/tools/qemu-storage-daemon.html), [dirty bitmaps](https://www.qemu.org/docs/master/interop/bitmaps.html), [invocation and cache options](https://www.qemu.org/docs/master/system/invocation.html), and [blkdebug](https://www.qemu.org/docs/master/devel/testing/blkdebug.html).
- [Proxmox storage replication documentation](https://github.com/proxmox/pve-docs/blob/master/pvesr.adoc).
