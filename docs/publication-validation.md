# Publication validation — 11 December 2026

The selected Python sources were executed on a separate Linux research environment, using disposable local databases.

- `python3 -m unittest discover -s prototypes/native-cdp -v`: **16 tests passed**.
- `python3 prototypes/native-cdp/lab.py`: **OK: 1 -> 3; retry -> 3; disk0 ABCD / ABxy; disk1 12**.
- `python3 prototypes/native-cdp/io_lab.py --preflight`: missing qemu-io and nbdkit. No disks opened. The live NBD experiment was not run.

Earlier PVE1 smoke-test evidence is documented separately in [the nested lab note](61-nested-esxi-proxmox-lab.md). The current suite does not establish production integrity: the [decision audit](decision-audit-native-cdp.md) records known journal-continuity, base-divergence and ACK validation defects. Live guest capture, inter-host replication and power-loss tests remain pending.
