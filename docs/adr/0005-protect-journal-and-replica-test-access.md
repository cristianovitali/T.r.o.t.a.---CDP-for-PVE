# ADR 0005 — Autorità di scrittura e accesso alle immagini

Stato: requisito accettato. Meccanismi proposti da validare sul laboratorio. 4 dicembre 2026.

## Requisiti e confine

- Il journal e i relativi metadati possono essere modificati soltanto da operazioni autorizzate del motore CDP. La regola include replay, rotazione, retention, recovery dopo crash e ricostruzione. I record confermati sono immutabili durante la loro retention. La rimozione di segmenti secondo la politica approvata è un'operazione esplicita del motore.
- La copia protetta ha una sola autorità di scrittura per gruppo e generazione. Durante replica, inizializzazione e risincronizzazione scrive solo il motore. Anche a replica in pausa la copia resta protetta. Gli effetti di una scrittura fuori sequenza possono invalidare preimmagini, digest e punti di ripristino.
- Una VM di test riceve dispositivi associati a una sessione su un punto stabile comune ai volumi del gruppo. Le sue letture e scritture raggiungono soltanto i dispositivi della sessione. Limiti di capacità e ciclo di vita sono imposti fuori dal guest. Se la sessione si interrompe o finisce lo spazio, il guasto deve restare confinato alla sessione e risultare visibile.
- Il requisito riguarda l'autorità di scrittura. Il motore può fornire letture e verifiche su un punto coerente attraverso API, export o copie. Una lettura diretta della copia mentre viene aggiornata può mescolare versioni di blocchi.

L'autorità appartiene al servizio e alla sua identità, anche se il software usa più processi. Un solo writer effettivo per gruppo non obbliga a creare un unico processo globale o a serializzare ogni disco del sistema. Il piano di controllo, la GUI, QEMU e il ricevitore remoto ottengono solo le capacità necessarie al loro ruolo.

Il [confine tra PVE e custodia del journal](0006-pve-and-storage-trust-boundary.md) specifica il modello di privilegi, l'ammissione dei nodi e i requisiti bare metal.

## Alternative e scelta iniziale

| Opzione | Vantaggi | Costi e decisione |
| --- | --- | --- |
| File o volumi privati del servizio, account dedicato, operazioni via API | Riusa l'infrastruttura locale. Restringe le modifiche da VM, tool ordinari e altri servizi. Facile da provare con i ruoli reali. | È la prima scelta. Proteggere directory, sidecar e dispositivo, oltre ai singoli file. Validare il possesso locale e la generazione al percorso di scrittura. Un lock cooperativo o una catena di hash, da soli, non impediscono scritture esterne. |
| Storage separato che impone ruoli e immutabilità dei segmenti chiusi | Aggiunge un confine contro operazioni amministrative sul nodo e limita riscritture della storia. | Richiede un diverso dominio di custodia e privilegi, oltre a una politica di retention e recovery. Un amministratore che controlla anche il confine e le credenziali autorizzate resta privilegiato. Se il requisito deve resistere a root o al gestore ESXi, dimensionare e validare questo confine prima di promettere tale garanzia. Lo storage locale sotto il loro controllo non la offre. [Linux capabilities](https://linuxman7.org/linux/man-pages/man7/capabilities.7.html). |
| Materializzare una copia completa per il test | È l'implementazione più facile da verificare. Finito l'export, i dischi di test sono indipendenti. La VM può usare i normali device QEMU del clone. | È la prima scelta per dischi piccoli. Costa spazio, letture e tempo di avvio. Misurare l'impatto dell'export e riservare capacità separata. Il controllo consiste in associazione dei dispositivi, isolamento, quote, rete e revoca. Un proxy per ogni I/O serve se il test richiede telemetria, registrazione o filtraggio per richiesta. |
| Image Access con overlay COW | Avvio più rapido e meno spazio quando le scritture sono limitate. Permette un log di scrittura per sessione e rollback mediante eliminazione della sessione. | Costruire l'overlay esclusivamente sopra una base immutabile che rappresenti il punto scelto. Un backing file aggiornato dalla replica farebbe cambiare sotto il guest i blocchi non ancora scritti dall'overlay. Conservare base e dipendenze per la vita della sessione. Dimensionare quote e gestire flush/FUA, riavvio e revoca. [QEMU live block operations](https://www.qemu.org/docs/master/interop/live-block-operations.html). |
| Conservare base e journal senza copia corrente continuamente aggiornata | Elimina il writer della copia attiva e può ridurre scritture a regime. | Resta il problema della protezione del journal. La copia va ricostruita prima del boot e il tempo di ripristino cresce con il replay. Valutarlo soltanto se l'RTO misurato lo consente. |
| Dare scrittura direttamente alla copia | Può ridurre la preparazione in una vera promozione. | Incompatibile con il normale test in parallelo. Direct Access e promozione richiedono un trasferimento deliberato dell'autorità, fence e drenaggio del precedente writer, nuovo stato durevole e riconciliazione prima di riattivare la replica. Per i primi test preferire una sessione separata. |

Non è necessario imporre una politica sui contenuti delle scritture del guest di test. Il requisito è limitarne il bersaglio e preservare le normali semantiche di I/O del disco. La possibilità di riconciliare il test con la produzione va trattata come una futura operazione distinta dalla chiusura del test.

## Criteri di accettazione

1. Un account ordinario, una VM e un servizio diverso dal motore non possono aprire per scrittura, sostituire o eliminare journal, metadati e dischi protetti. La GUI richiede stato o operazioni autorizzate tramite API. Verificare anche la configurazione PVE effettiva e le vie di accesso del backend.
2. Una seconda istanza del writer, o un writer riavviato con una generazione superata, viene respinto. Drenare richieste e revocare accessi prima di un cambio di autorità. Su esito incerto, bloccare modifiche e pubblicazione di nuovi punti finché il recupero non valida lo stato.
3. Durante un test in scrittura, continuare ad applicare nuovi record alla copia protetta. Il punto visto dal guest resta stabile anche nelle aree che il guest non ha riscritto. Dopo il test, la copia protetta raggiunge lo stesso cut e contiene gli stessi byte di un replay di controllo senza test. Le sole variazioni del journal protetto provengono dal flusso di replica.
4. Verificare esaurimento della quota di test, riavvio e stop concorrente con I/O, anche su più dischi. Dopo la revoca, una connessione della sessione rimasta aperta non può accedere ai dischi protetti. I/O di test e capacità della replica restano separati.
5. Se c'è evidenza di perdita del controllo o di manomissione, sospendere le modifiche e marcare il gruppo da verificare. Validare base, generazione, prefisso e recuperabilità prima di riaprire il servizio. Full Sweep può ricostruire una nuova base quando serve. La perdita di storia resta visibile.

L'attuale prototipo a file è un modello di transazione e replay. I processi nella stessa identità o un amministratore dell'host possono intervenire direttamente sui database, come dimostrato nelle prove di alterazione della revisione. È necessario implementare e collaudare il confine di accesso sul ricevitore prima di dichiarare soddisfatto il requisito.
