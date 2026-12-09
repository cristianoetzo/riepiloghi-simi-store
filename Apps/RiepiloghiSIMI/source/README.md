# Riepilogo ore e trasferte (versione web)

Applicazione web con utenti, storico dei mesi, riepilogo annuale e tariffe salvate. Carica l'export SIMI
(CSV o Excel, di un mese o di un anno intero) e calcola per ogni collaboratore ore lavorate, giorni
lavorati, giorni di trasferta e importi (sede, trasferta, totale). La tariffa di trasferta (CA-OR / SS-NU) si sceglie per ogni singola trasferta.

## Avvio rapido

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m app.cli crea-utente admin --admin            # chiede la password
uvicorn app.main:app_predefinita --factory --port 8000
```
Apri http://localhost:8000 e accedi. Gli altri utenti si creano dalla pagina **Utenti**
(solo amministratori) oppure con `python -m app.cli crea-utente NOME`.
Password dimenticata: `python -m app.cli reimposta-password NOME`.

### Con Docker
```bash
docker compose build
docker compose run --rm web python -m app.cli crea-utente admin --admin
docker compose up -d
```

## Come funziona
- **Mesi e file annuali**: i mesi sono riconosciuti dalle date. Un file con più mesi (anche un anno
  intero) viene diviso in un mese per ciascuno, in un'unica operazione (o tutto o niente). I mesi già presenti
  restano invariati e vengono segnalati, a meno che si spunti «Sostituisci»: in quel caso le righe vengono
  ricaricate conservando parametri e scelte (quelle di trasferte sparite vengono tolte). «Solo questo mese»
  carica un mese soltanto dal file.
- **Riepilogo annuale** (pagina «Anno»): totali per mese, ore per collaboratore e mese, totali annuali per
  collaboratore e per gruppo, ed esportazione Excel. I totali sommano i mesi: ogni mese con le proprie tariffe
  e scelte, quindi gli importi di un anno non cambiano se le tariffe predefinite cambiano dopo.
- **Impostazioni**: tariffe e opzioni predefinite (partono da 180 € giornaliera, 280 € CA-OR, 330 € SS-NU,
  viaggi esclusi). Valgono per i **nuovi** mesi: ogni mese tiene una copia dei suoi parametri,
  così lo storico non cambia se le tariffe cambiano. Si possono comunque modificare dalla pagina del mese.
- **Calcolo**: giornata = 8 ore. Importo sede = ore in sede ÷ 8 × tariffa giornaliera.
  Importo trasferta = per ogni trasferta (collaboratore, giorno, città fuori sede) ore ÷ 8 × la sua tariffa.
- **Zone dei comuni** (pagina **Zone**, solo amministratori): un elenco comune → zona (CA-OR o SS-NU) assegna
  in automatico la tariffa di trasferta. All'avvio viene precaricato l'elenco dei comuni della Sardegna
  (`app/data/comuni_sardegna.csv`, 377 comuni, se la tabella è vuota). Priorità: **scelta manuale** sulla singola
  trasferta → **zona del comune** → tariffa predefinita del mese (usata solo per le città senza zona).
  I nomi si confrontano senza accenti né maiuscole («Tortolì» = «tortoli»). Dalla pagina si può cercare, cambiare la
  zona di un comune, aggiungerne o rimuoverne, importare un elenco CSV (`comune, provincia, riferimento`; con o senza
  «Sostituisci l'intero elenco»; il file è validato per intero) e scaricare l'elenco. Le **città senza zona** trovate
  nei mesi caricati sono elencate con il numero di trasferte, e si assegnano con un clic.
  La zona vale anche per i mesi già caricati: correggere un comune corregge anche lo storico; le scelte manuali restano.
- **Formazione ricevuta**: le righe con «Tipologia Attività» = «Formazione Ricevuta» (senza distinguere maiuscole
  e spazi) non contano da nessuna parte: né ore lavorate, né giorni lavorati, né giorni di trasferta, né importi.
  Una città presente solo in righe di formazione ricevuta non richiede una zona. La pagina del mese indica quante
  righe e quante ore sono state escluse. «Formazione» (erogata) conta normalmente. Un file senza la colonna
  «Tipologia Attività» non è toccato dalla regola. **I mesi caricati prima di questa versione** non hanno la
  tipologia salvata: per applicare la regola vanno ricaricati con «Sostituisci» (parametri e scelte restano).
- **Costo dipendenti da PDF** (pagina **Costi**, solo amministratori): si carica il tabulato PDF del costo
  del personale; per ogni dipendente si legge **solo** la cifra della riga «G TOTALI GENERALI», con matricola e nome.
  Il mese si riconosce dall'intestazione («Ditta … Mese da … a …»). Non si conservano il PDF né altri importi.
  Si legge con *pdfplumber*, perché in questi PDF etichette e cifre sono blocchi di testo separati e *pypdf* non
  ricostruisce le righe. Il caricamento è tutto o niente: se manca la riga di un dipendente, i due importi della
  riga (DARE e AVERE) sono diversi, o il PDF contiene più mesi o ditte, non si importa nulla e il messaggio dice
  perché. Servono PDF con testo selezionabile (non scansioni). Un mese già presente richiede «Sostituisci».
  Pagina del mese con totale, esportazione Excel/CSV ed eliminazione.
  **Confronto con ore e importi**: ogni dipendente del PDF si abbina al lavoratore con le stesse parole nel nome
  (senza accenti né maiuscole, in qualunque ordine: «RODA CHIARA» = «Chiara Roda»; se due lavoratori hanno le stesse
  parole non si abbina). Nella pagina del mese si affiancano al costo le **ore lavorate**, l'**importo** e il **costo
  orario** (G TOTALI GENERALI ÷ ore) dello stesso mese caricato in «Mesi», più la differenza importo − costo. L'abbinamento
  si può cambiare a mano (un lavoratore a scelta, «Nessuno» o «Automatico») e vale per tutti i mesi di quella matricola.
  La scheda del lavoratore mostra, per gli amministratori, la sezione «Costo del lavoro» mese per mese.
  Se il mese dei lavoratori non è stato caricato, restano il costo e un avviso. Sono dati sensibili: visibili solo agli
  amministratori (anche per esportazione), e comunque da limitare e conservare solo per il tempo necessario.
- **Costo-ricavo annuale** (pagina **Costi → Anno**, solo amministratori): confronta costo del personale (PDF) e
  importi (ore × tariffe) per un anno. Entrano solo i lavoratori abbinati che nel mese hanno sia il costo sia le ore.
  Mostra due grafici (importo e costo per mese; importo orario e costo orario) e le tabelle per mese, per lavoratore e
  per gruppo, con totali. Si può restringere a un gruppo o a un lavoratore dal menu «Mostra» (vale per grafici, totali per
  mese e tabella dei lavoratori). Avvisa dei mesi con costi ma senza ore, o con ore ma senza PDF, e mostra il «costo non
  confrontato» (dipendenti del PDF senza abbinamento o senza ore). I grafici sono SVG generati dal server: nessuna
  libreria JavaScript. Esportazione Excel con i fogli Per mese, Per lavoratore e Per gruppo.
- **Logo aziendale** (pagina **Impostazioni**, solo amministratori): si carica un'immagine PNG, JPEG o WEBP (max 2 MB).
  Compare nella barra in alto (su fondo bianco, leggibile anche con testo scuro), nella pagina di accesso e come icona della
  scheda del browser. Per sicurezza l'immagine viene verificata e ricodificata in PNG (al massimo 800 × 300 px, senza
  metadati); SVG e GIF non sono ammessi. Il file è `data/logo.png`, nella stessa cartella del database: va nei backup e
  resta dopo gli aggiornamenti.
- **Giorni lavorati**: giorni distinti in cui un collaboratore ha lavorato (le ore di viaggio contano
  solo se incluse nel totale). Nei totali di gruppo, area e mese è la somma dei giorni di ciascun
  lavoratore (persona-giorno).
- **Gruppi**: raggruppano i lavoratori (anche più gruppi per lavoratore). Si creano dalla pagina
  **Gruppi** scegliendo tra i nomi presenti nei mesi caricati. Nella pagina di ogni mese e dell'anno compaiono i
  totali per gruppo (ore, ore in sede/trasferta, giorni lavorati, giorni di trasferta); chi non è in nessun gruppo
  finisce in «Senza gruppo». I gruppi valgono per tutti i mesi, perché si basano sul nome del lavoratore.
  Non c'è più la divisione per area. Il database esistente continua a funzionare senza migrazioni.
- **Importi per gruppo** (solo amministratori): ogni riga dell'export vale ore ÷ 8 × la sua
  tariffa (giornaliera in sede; fuori sede quella scelta per quella trasferta) e i gruppi sommano le righe
  (si sovrappongono se un lavoratore è in più gruppi). Gli importi per collaboratore sono arrotondati al
  centesimo e i totali sommano questi importi: rispetto a una somma esatta può comparire 1 centesimo di scarto.
- **Schermo**: dalle tabelle a video è stata tolta la colonna «di cui viaggio» e il layout è stretto per non
  richiedere lo scorrimento orizzontale da 1152 px di larghezza in su (misurato con un browser sui dati reali).
  Le ore di viaggio restano nel dettaglio delle trasferte e nelle esportazioni Excel.
- **Esportazione**: Excel mensile (Riepilogo, Dettaglio trasferte, Per gruppo, Parametri) o CSV; Excel annuale
  (Per mese, Ore per mese, Per collaboratore, Per gruppo). Per gli utenti non amministratori senza importi.

## Ruoli
- **Utente**: carica mesi, consulta **solo ore e giorni** (anche per gruppo e per anno) ed esporta
  (Excel/CSV senza importi).
  Non vede importi, tariffe, impostazioni e parametri economici, e non può modificarli: il blocco è
  applicato sul server (pagine, esportazioni e operazioni di modifica), non solo nascondendo i campi.
- **Amministratore**: vede anche importi e tariffe, gestisce le zone dei comuni, può cambiare la tariffa di ogni trasferta, modifica
  parametri e impostazioni predefinite, crea e modifica i gruppi, gestisce gli utenti ed elimina i mesi.

## Configurazione (variabili d'ambiente)
| Variabile | Significato | Default |
|---|---|---|
| `RIEPILOGHI_DATA` | cartella di database e chiave di sessione | `./data` |
| `RIEPILOGHI_DB` | URL SQLAlchemy (es. PostgreSQL) | SQLite in `data/` |
| `RIEPILOGHI_SECRET` | chiave per firmare le sessioni | generata e salvata in `data/secret.key` |
| `RIEPILOGHI_HTTPS_ONLY` | `1` quando il sito è servito via HTTPS | `0` |
| `RIEPILOGHI_MAX_UPLOAD_MB` | dimensione massima del file mensile/annuale | `25` |
| `RIEPILOGHI_MAX_PDF_MB` | dimensione massima del PDF dei costi | `10` |

## Sicurezza (cosa c'è e cosa resta a te)
Presente: password con scrypt, sessioni firmate con cookie HttpOnly/SameSite, token CSRF su ogni
operazione di modifica, blocco temporaneo dopo 5 accessi falliti, ruoli, controllo di tipo e
dimensione dei file, escape dell'HTML, protezione dalle formule nei file esportati,
intestazioni di sicurezza (CSP, X-Frame-Options, no-store).

Da fare in produzione:
- **Servire solo via HTTPS** (proxy come Caddy o nginx) e impostare `RIEPILOGHI_HTTPS_ONLY=1`.
- **Un solo processo** di uvicorn (il contatore dei tentativi di accesso è in memoria). Dietro un proxy,
  l'indirizzo visto dall'app è quello del proxy: il limite vale allora per utente più proxy.
- **Backup** della cartella `data/` (database e chiave).
- I dati contengono nominativi e orari dei dipendenti: limita gli accessi e definisci per quanto tempo
  conservare lo storico (si eliminano i mesi dalla pagina del mese).

## Test
```bash
pip install -r requirements-dev.txt
pytest
```

## Struttura
```
app/main.py      route, autenticazione, importazione
app/calcolo.py   logica di calcolo ed esportazione (indipendente dal web)
app/models.py    tabelle: utenti, impostazioni, mesi, righe, scelte per trasferta, gruppi e membri, comuni
app/zone.py      lettura, importazione e precarico dell'elenco dei comuni (app/data/comuni_sardegna.csv)
app/costi.py     lettura del PDF del costo dipendenti ed estrazione di «G TOTALI GENERALI»
app/logo.py      validazione e normalizzazione del logo aziendale
app/redditivita.py  calcoli costo-ricavo (per mese, lavoratore, gruppo)
app/grafici.py   grafici SVG generati dal server
app/migrations/  migrazioni del database (Alembic)
app/security.py  password, CSRF, limite tentativi
app/cli.py       creazione utenti da terminale
app/templates/, app/static/   pagine, stile
tests/           102 test automatici
```

## Aggiornamento da una versione precedente
- Il database esistente continua a funzionare: la nuova tabella dei comuni si crea da sola e viene precaricata.
- **Attenzione**: da quel momento le trasferte in comuni della zona SS-NU usano la tariffa SS-NU anche nei mesi già
  caricati (prima valeva la predefinita, di solito CA-OR). Le scelte manuali fatte sulle singole trasferte restano.
  I totali dei mesi con trasferte possono quindi cambiare: è l'effetto voluto delle zone.
- **Nuove dipendenze** `pdfplumber` (per il PDF dei costi), `Pillow` (per il logo) e `alembic` (per le migrazioni): ricostruisci l'immagine con `docker compose up -d --build`.
  Le nuove tabelle (`costi_mesi`, `costi_dipendenti`, `costi_abbinamenti`) si creano da sole.

## Migrazioni del database
Lo schema del database è versionato con Alembic (cartella `app/migrations`). All'avvio il programma lo porta
all'ultima versione:
- database nuovo → lo crea; già aggiornato → non fa nulla;
- con migrazioni in attesa → **copia di sicurezza** in `data/backup/`, poi aggiorna;
- database creato prima delle migrazioni (le versioni precedenti di questo programma) → copia di sicurezza, lo porta
  allo schema attuale e lo «adotta»: da quel momento è versionato. I dati non vengono toccati.

Le copie (`<nome>.<motivo>-<data>.bak`, permessi 600, contengono dati sensibili) sono le ultime 10; `RIEPILOGHI_BACKUP_MIGRAZIONI=0`
le disattiva. Le modifiche con rischio di perdere dati collegati sono bloccate: se una migrazione lascia riferimenti non
validi tra le tabelle viene annullata.

Comandi (dalla cartella del progetto, o con `docker compose run --rm web python -m app.cli …`):
```bash
python -m app.cli db-stato        # versione del database e migrazioni in attesa (non crea nulla)
python -m app.cli db-aggiorna     # applica le migrazioni
python -m app.cli backup          # copia di sicurezza manuale in data/backup/
```
**Per chi sviluppa**: dopo aver modificato `app/models.py`, `python -m app.cli nuova-migrazione "descrizione"` genera
la migrazione dalle differenze (da controllare a mano prima di usarla). Un test verifica che modelli e migrazioni non
divergano mai.
- **Primo avvio con le migrazioni**: il database esistente viene adottato dopo una copia di sicurezza (vedi sopra).
  Conserva `data/backup/` finché non hai verificato che tutto funzioni.
