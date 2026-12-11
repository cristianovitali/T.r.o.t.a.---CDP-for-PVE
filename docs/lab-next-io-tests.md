# Prossime prove di cattura I/O

## 1. Inventario su PVE1

Usa la cartella intera `prototypes/native-cdp` dallo ZIP GitHub aggiornato. Entra nella cartella sul PVE ed esegui:

```sh
python3 io_lab.py --preflight
```

Questo comando verifica `qemu-io`, `nbdkit` e il plugin Python di nbdkit. Non apre dischi. Se una dipendenza è assente, fermati a questa fase di cattura. Servono pacchetti compatibili con le versioni del nodo, da trasferire offline. La suite sintetica resta eseguibile con `python3 -m unittest -q`. Deve riportare 16 test.

Nella console del guest Linux di prova esegui:

```sh
lsblk -o NAME,SIZE,TYPE,MOUNTPOINTS
```

Registra lo slot del disco extra in Proxmox e il nome nel guest. Il disco extra va lasciato senza filesystem per ora. Non servono modifiche all'host ESXi.

## 2. Cattura reale sul socket, ancora senza VM

Se il preflight passa, sempre dalla cartella del prototipo su PVE1:

```sh
python3 io_lab.py
```

Il comando crea una cartella nuova, un disco sintetico da 4 MiB e un socket Unix locale. Se vuoi usare il datastore dati del lab, passa la directory esistente come argomento. Il client `qemu-io` scrive 8192 byte di valore A, invia FLUSH e sovrascrive gli ultimi 4096 byte di quella regione, a partire dall’offset 4096 con valore B e FUA. L'adattatore registra payload, offset, prefisso alla barriera e flag FUA. Il runner confronta i 4 MiB completi alle sequenze 0, 1 e 2 con le immagini attese. Ferma il server a fine prova e conserva il database e il log nella cartella stampata.

Il risultato atteso è `OK: write, FLUSH, FUA and full images at cuts 0, 1 and 2`. Se mancano FLUSH o FUA, conserva l'intero output e il log. Il test richiede che siano osservati dal backend, perché un frontend che emula o assorbe la richiesta non dimostra lo stesso percorso. I callback serializzati con un solo client costituiscono un primo riferimento. Rimangono da provare concorrenza, isolamento, power loss, discard e write-zeroes esplicito.

La suite Python contiene tre prove dei callback, comprese scritture sovrapposte, rifiuto di un database diverso e rollback di una scrittura suddivisa quando il journal è pieno. Queste prove sono state eseguite senza i binari QEMU e nbdkit. Il percorso via socket resta da eseguire su un host che li abbia.

## 3. Prove successive dopo il socket

1. **Guest reale.** Confermare prima la configurazione QEMU effettiva di PVE1 e lo slot extra. Usare un disco di cattura dedicato, ottenendo una traccia con scritture, letture e flush noti. Confrontare con un disco diretto di controllo. La prova sul socket non ha ancora validato il collegamento al guest.
2. **PVE2.** Applicare lo stesso flusso catturato a un database separato e ricostruire il taglio. Usare solo dati usa e getta. La [controverifica di integrità](decision-audit-native-cdp.md#controprove-riprodotte) indica perché il prototipo di export e ACK non va considerato già qualificato per un ripristino affidabile.
3. **Coesistenza con il backup.** Solo dopo un riferimento stabile senza backup, ripetere sullo stesso carico durante un backup che usi snapshot. Correlare apertura, durata e chiusura del job con I/O, backlog, errori e verifica di un taglio. Su PVE identificare il backend e il meccanismo usato dal job. Un eventuale risultato diverso da VMware va interpretato nel contesto di quel backend. La prova riguarda la convivenza con i backup, non l'uso degli snapshot come motore della replica.

Riferimenti: [nbdkit Python API](https://libguestfs.org/nbdkit-python-plugin.3.html) e [QEMU NBD su socket Unix](https://www.qemu.org/docs/master/system/qemu-block-drivers.html).
