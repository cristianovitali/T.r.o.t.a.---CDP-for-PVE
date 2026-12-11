# Iterazione 60 — Replica a lotti e console di laboratorio

## Priorità del primo test di cattura

La [procedura I/O aggiornata](lab-next-io-tests.md) include preflight, prova NBD con `qemu-io` e criteri per il test successivo con la VM.

Verificare il percorso reale guest → backend → journal prima di implementare la sicurezza del cluster. Usare soltanto la VM e il disco extra usa e getta, su un backend locale al nodo. Il backend sotto test è l'unico writer del file di backing. Tenere un'immagine di riferimento separata, alimentata solo dalla sequenza attesa. Il disco di avvio è fuori dalla prova.

Quando sarà disponibile il backend strumentato, provare scritture note e sovrapposte, un flush esplicito e FUA se negoziato e osservabile. Confrontare offset, lunghezze e payload, vincoli di ordinamento, barriere e risultato del replay byte per byte. Una sessione su socket Unix locale basta a questo test; il trasferimento verso PVE2 può seguire come prova distinta. I passi sotto continuano a usare scritture sintetiche per la parte journal, fino alla disponibilità della cattura reale.

Demandare catalogo del cluster, autenticazione dei nodi, ACL di discovery, revoca e fencing distribuito a una fase successiva. Il risultato del primo test riguarda correttezza degli I/O e riproducibilità del replay. Il [confine di accesso per l'uso condiviso](adr/0006-pve-and-storage-trust-boundary.md) richiede prove proprie prima di usare volumi reali o condividere dispositivi tra host.

## 1. VM e disco extra sul primo PVE

Nel riepilogo hardware della VM, identifica il disco di avvio e aggiungi un secondo disco virtuale da 1 GiB su uno storage dati del laboratorio. La VM può usare il proprio OS appena installato. Lascia il disco extra senza filesystem durante questa verifica iniziale.

Avvia la VM e, dalla sua console, esegui:

```sh
lsblk -o NAME,SIZE,TYPE,MOUNTPOINTS
```

Annota il nome del disco extra da 1 GiB e lo slot che gli corrisponde in Proxmox. La prova passa quando il disco di avvio è distinguibile e il disco extra è visibile come disco senza mount. Se vuoi verificare l'arresto e il riavvio del guest, usa soltanto la VM di test. Non è coinvolto l'host ESXi.

Il journal del prototipo riceve ancora scritture sintetiche. La prova successiva sul percorso dati deve collegare soltanto il disco extra a un backend strumentato, confrontare scritture e flush emessi dal guest con il journal e verificare la ricostruzione sul PVE2. La capacità massima attuale dei volumi sintetici è 4 MiB per volume.

## 2. Journal sul primo PVE

Scarica lo ZIP del sorgente GitHub da una postazione con accesso, estrailo e trasferisci la cartella intera `prototypes/native-cdp` al PVE. Conserva la versione già collaudata in un'altra cartella. I file Python possono essere eseguiti con Python 3.11 o successivo e la libreria standard.

Dalla nuova cartella, su PVE1:

```sh
python3 lab.py /mnt/pve/cdp-lab
python3 -m unittest -q
```

Se il mount dati ha un nome diverso, usa il suo percorso al posto di `/mnt/pve/cdp-lab`. Ogni esecuzione crea una cartella nuova. La prima riga indica il percorso, la seconda deve riportare `OK: 1 -> 3; retry -> 3; disk0 ABCD / ABxy; disk1 12`. I test automatici devono chiudersi con `Ran 16 tests` e `OK`.

## 3. Trasferimento e ripristino su PVE2

Trasferisci la nuova cartella del prototipo, `first.json` e `second.json` su PVE2. Esegui i comandi su PVE2 dalla cartella nuova del prototipo, con i due file JSON nella stessa cartella. Il nome `check.db` deve essere libero.

```sh
python3 transfer.py init check.db first.json
python3 transfer.py apply check.db first.json
python3 transfer.py apply check.db second.json
python3 transfer.py apply check.db second.json
```

Il primo comando stampa l'identificativo del gruppo. Gli altri devono stampare rispettivamente `1`, `3` e `3`. Per confrontare due punti sul disco sintetico:

```sh
python3 cdp.py export check.db disk0 old.raw --seq 1
python3 cdp.py export check.db disk0 new.raw
od -An -tc -N4 old.raw
od -An -tc -N4 new.raw
```

I primi quattro byte attesi sono rispettivamente `A B C D` e `A B x y`. In un ciclo successivo usa la sequenza **confermata da PVE2** come opzione `--after` del comando `pack` su PVE1. `pack` stampa l'ultima sequenza contenuta nel file. `apply` stampa il punto effettivamente commesso sulla replica.

## 4. Console web

Apri `web/index.html` dalla cartella estratta su un PC per vedere i dati demo. La navigazione raggruppa gruppi di consistenza, sorgente e copia, journal e punti di ripristino.

Per leggere dati reali di laboratorio, esegui `console.py` sulla macchina che contiene entrambi i database. Per esempio, da quella macchina:

```sh
python3 console.py source.db replica.db
```

Passa i percorsi effettivi se i database sono in un'altra directory. Il server ascolta su `127.0.0.1:8765`. Per aprirlo da una postazione con accesso SSH al PVE, inoltra la porta 8765 verso `127.0.0.1:8765` del PVE attraverso il client SSH. Poi apri `http://127.0.0.1:8765/` sulla postazione. La bozza è in sola lettura. Il contatore di arretrato indica scritture, non secondi di RPO.

## Limiti verificabili

- Il lotto contiene gruppo, layout, sequenza di partenza, digest di ancoraggio e scritture ordinate. Un lotto sorgente ha al massimo 64 record. Il commit del lotto sulla replica è atomico.
- Un lotto già applicato può essere ritrasmesso. Un gruppo diverso, un prefisso mancante, un contenuto divergente o la capacità esaurita bloccano l'applicazione. L'ultimo punto recuperabile precedente resta valido.
- Il trasporto avviene tramite file su un canale fidato. I database SQLite restano locali al nodo. Il digest verifica la coerenza del contenuto e del prefisso. L'autenticazione del mittente dipende dal canale.
- La cattura QEMU/NBD, la replica continua, la bitmap e il Full Sweep, il failover e le modalità sincrone richiedono implementazione e prove separate.
