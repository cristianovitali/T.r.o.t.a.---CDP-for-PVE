# Native CDP command-line prototype

A self-contained experiment for the native journal. It uses two local SQLite databases as source and replica. Each transaction updates the logical volume bytes, records the new data (DO) and old data (UNDO), and advances a sequence shared by the consistency group. One SQLite database is authoritative for each side. Use Python 3.11 or later with sqlite3. The tests use Linux process signals.

## Try it

Run from the repository root on Linux:

```sh
cdp="$PWD/prototypes/native-cdp/cdp.py"
demo=$(mktemp -d)
cd "$demo"
python3 "$cdp" init source.db disk0=16 disk1=16
python3 "$cdp" init-replica replica.db source.db
python3 "$cdp" write source.db 1 disk0 0 41424344
python3 "$cdp" write source.db 2 disk0 2 7879
python3 "$cdp" replicate source.db replica.db
python3 "$cdp" export replica.db disk0 at-1.raw --seq 1
python3 "$cdp" export replica.db disk0 latest.raw
od -An -tc -N4 at-1.raw
od -An -tc -N4 latest.raw
```

The replica reports sequence 2. The files begin with `ABCD` and `ABxy`. A second call to `replicate` without new writes returns 2. Use `--limit 1` to apply one write per call. Use `status replica.db` to inspect the journal prefix and payload budget. Database and export names must be new for creation. Sequence numbers start at 1 and must be contiguous. If an acknowledgement is lost, retry the original sequence with the same volume, offset and payload.

Run the automated tests from the repository root:

```sh
python3 -m unittest discover -s prototypes/native-cdp -v
```

## Scope

The prototype is for disposable data. Each initial volume is zero-filled and at most 4 MiB, with up to 16 MiB per group. Writes are at most 64 KiB. When the journal payload budget fills, the tool rejects further writes and preserves history. SQLite and filesystem overhead are additional. Replication reads a local source snapshot and applies each write in a separate replica transaction. Historical export is read-only and reconstructs one volume at a specified group cut. Export all volumes with the same explicit cut to compare a whole group. Use a local filesystem. The database and any SQLite journal sidecars belong to the same storage state.

VM capture, an automatic network transport, failover, garbage collection, guest FLUSH/FUA and writable image access are outside the current prototype. The sequence and digest check is an integrity aid for the controlled test scenario. Full storage corruption detection, stale-owner fencing, and real host-loss durability require separate designs and tests.

## Offline batch replication and console

For a single-command demonstration from this directory, run `python3 lab.py`. Pass an existing directory as an optional argument to put the demo on a particular local filesystem. Each run creates a new working directory and prints its path. It checks an incremental transfer, a duplicate batch, and two historical views of the replica.

`transfer.py pack SOURCE BUNDLE --after SEQ` exports the next batch from the committed source journal. It does not replace an existing bundle. The default batch size is 64 records. Transfer the bundle as a file, and bootstrap an empty target with `transfer.py init TARGET BUNDLE` using a batch anchored at sequence zero. Apply with `transfer.py apply TARGET BUNDLE`. Keep that command's committed sequence as the next `--after` value. An interrupted or uncertain transfer can be retried with the same bundle. Verify the supplied archive and use a trusted transfer channel. The digest chain detects divergence and provides no sender authentication or confidentiality.

Open `web/index.html` in a browser to see the static demo. With two local lab databases, run `python3 console.py source.db replica.db` and open `http://127.0.0.1:8765/` on that host. The server binds to loopback. It reads both databases and exposes the verified replica prefix, backlog in journal entries, payload budgets and the last 32 journal entries. For separate PVE hosts, use the CLI on each host. The console currently reads a pair of local databases.

See the [lab procedure](../../docs/60-offline-journal-replica-and-console.md) for the disposable VM, two-host handoff, expected results and current coverage.
