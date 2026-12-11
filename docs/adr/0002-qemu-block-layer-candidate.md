# ADR-0002: Evaluate QEMU block layer as primary interception point

**Status:** Proposed (not selected for implementation)

## Context
Proxmox VE runs QEMU/KVM guests on varied storage backends including RBD, ZFS and LVM.

## Proposal
Evaluate QEMU block-layer interception as the primary splitter location rather than storage-specific interception.

## Alternatives
- Linux device mapper on compatible local block devices.
- Ceph-specific mechanisms.
- Dirty bitmap-driven incremental replication (different semantics).

## Decision criteria
Write ordering, flush/FUA behavior, portability, upgrade compatibility, performance, crash handling, migration behavior and operational complexity.

No approach is approved until tested.
