# Iteration 61 — Nested ESXi lab for Proxmox CDP

## Initial topology

Run one Proxmox VE VM on the available ESXi host. Use the offline lab sizing below. Add one disposable Linux VM in Proxmox when testing real guest I/O. Use a separate blank virtual data disk if treating it as the protected workload, and keep source and replica files in dedicated lab directories. The existing native CDP prototype uses its own SQLite data volumes and can be tested directly on the PVE VM. It does not intercept Linux guest I/O.

For guest I/O tests, use a private Proxmox bridge without a physical bridge port if the inner VM only needs to reach lab peers on the same PVE. The PVE management NIC can use the normal designated lab port group. If two PVE VMs are later needed, an isolated ESXi port group can carry host-to-host test traffic using the PVE VMs' assigned NIC MAC addresses. If nested VM MAC addresses also need to cross an ESXi uplink, evaluate vSwitch type and verify bidirectional forwarding on that dedicated lab port group. Broadcom documents forwarding alternatives for several source MACs behind one virtual NIC, including MAC Learning on a distributed vSwitch and relevant policies on a standard vSwitch. Keep any policy changes scoped to lab traffic.

## Offline baseline

The operator selected Proxmox VE 9.2.1 for the lab. Record the installed kernel and package versions from each VM before comparing results. The lab nodes have no Internet access. The first run uses the installed package set and does not require an online update.

The initial PVE VM is planned with 4 vCPUs, 32 GiB RAM and a 20 GB OS VMDK. Its separate test data VMDK uses the same ESXi host's local datastore. A second standalone PVE VM can be placed on another ESXi host and its own local datastore for peer tests. These are configuration choices pending preflight, not observed test results.

Transfer a checkout of the [prototype](../prototypes/native-cdp/README.md) from a workstation with repository access using an approved local path. Check `python3 --version` and `python3 -c 'import sqlite3; print(sqlite3.sqlite_version)'` on PVE before the first run. Run the SQLite prototype on the PVE host with a temporary working directory on the test data VMDK. No inner Linux VM is needed for this stage. Bring the inner Linux guest ISO through the same offline workflow when testing the QEMU I/O path. Any missing test packages can be staged separately for the installed Debian/PVE baseline with their dependencies.

## Preflight

With the PVE VM powered off, enable **Expose hardware assisted virtualization to the guest OS** under the VM's CPU settings. Boot PVE and run:

```sh
pveversion -v
lscpu | grep -E 'Hypervisor vendor|Virtualization'
grep -m1 -owE 'vmx|svm' /proc/cpuinfo
test -c /dev/kvm && printf 'KVM device present\n'
```

Record ESXi version and PVE/QEMU package versions. The CPU flag and KVM device are preliminary checks. Successfully booting the disposable inner VM with hardware acceleration is the functional gate. If KVM is unavailable, the standalone prototype can still run on the PVE VM. Do not mark the KVM gate passed on that basis.

## Test order and limits

| Stage | What the topology can validate |
| --- | --- |
| One PVE VM | Run the [native CDP prototype](../prototypes/native-cdp/README.md) and its recovery tests, then establish a simple Linux guest and a known raw test workload. |
| QEMU block integration | Once a capture backend exists, validate observable ordering, overlapping writes, FLUSH/FUA, disconnect, I/O errors and byte-for-byte reconstruction. Reboot for controlled restart tests and distinguish stopping a guest, killing QEMU and abruptly powering off the outer PVE VM. |
| Two PVE VMs | Test functional peers and network interruptions when transport is implemented. Use different ESXi hosts and their respective local datastores where available. PVE VMs on the same host share its failure domain. |

## Fault injection scope

The ESXi hosts stay running. The operator can control the PVE VMs and the guests within them. Use the following fault cases on disposable workloads:

| Fault | What it can demonstrate |
| --- | --- |
| Stop or abruptly reset a Linux test guest | Recovery from guest interruption, distinct from a controlled guest shutdown. |
| Kill the test backend or the QEMU process for the disposable guest | Recovery from process loss. Record whether the storage backend and journal writer survived. |
| Interrupt the dedicated test network between PVE nodes | Reconnect and replay once replication transport is available. Preserve management access. |
| Reboot the PVE source normally, then in a separate trial hard power-off only its ESXi VM | Differentiate orderly shutdown from abrupt loss of the virtual node. With a target on another ESXi/local datastore, verify continued target availability and validate the recovered journal cut once inter-node replication exists. |

A PVE VM hard power-off leaves its physical ESXi host and datastore running. The lab can cover virtual-node failure and process failure, with ESXi caching and durability semantics still in play. Physical host power loss, physical datastore failure and independent site failure are outside the current lab scope. Treat latency and throughput as measurements of this nested topology.

## PVE1 prototype smoke test — 2026-12-03

The operator ran the native CDP suite on PVE1 and supplied console output showing all nine tests passing. The manual demo ran in a dedicated lab directory, initialized a source and replica, committed two overlapping writes and replicated through sequence 2. Export of disk0 at sequence 1 began with `ABCD`; the latest replica export began with `ABxy`. This validates local journal and recovery behavior on PVE1 using disposable files. The check did not exercise guest I/O, QEMU/NBD, inter-node transport or physical host loss. The console evidence does not establish the underlying mount type or the full package inventory.

## References

- [Broadcom — per-VM hardware virtualization setting](https://knowledge.broadcom.com/external/article/344779)
- [Broadcom — nested hypervisor support policy](https://knowledge.broadcom.com/external/article?articleId=313547)
- [Broadcom — forwarding multiple MAC addresses behind a VM](https://knowledge.broadcom.com/external/article/440372/virtual-switch-portgroup-configuration-f.html)
