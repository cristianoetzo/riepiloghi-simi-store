# Cristiano Etzo Store — catalogo ZimaOS

Catalogo pubblico di applicazioni per ZimaOS, generato nel formato App Store V2 e pubblicato tramite GitHub Pages.

## Applicazioni incluse

- **ExemplaLabEdu** — applicazione per la gestione dell'attività formativa.
- **ExemplaLabEdu AI** — gestionale per agenzie formative con database SQLite e configurazione iniziale guidata.
- **Riepiloghi SIMI** — riepiloghi di ore, trasferte e costi del personale.
- **Simi Is Back OMV** — applicazione per l'ambiente OpenMediaVault.

## Pubblicazione del catalogo

Il workflow `.github/workflows/build-store.yml` ricostruisce il catalogo a ogni push sul branch `main` e lo pubblica su GitHub Pages.

URL del catalogo:

`https://cristianoetzo.github.io/Cristiano-Etzo-store/`

Perché la pubblicazione funzioni:

1. Nel repository GitHub aprire **Settings → Pages**.
2. Impostare la pubblicazione tramite **GitHub Actions**.
3. In **Settings → Actions → General**, consentire ai workflow i permessi richiesti. Il workflow dichiara già `contents: read`, `pages: write` e `id-token: write`.
4. Verificare l'esito dell'esecuzione in **Actions** e attendere il completamento del deploy.
5. Aggiungere in ZimaOS l'URL HTTPS indicato sopra come catalogo personalizzato.

**Attenzione:** questo repository e il catalogo pubblicato su GitHub Pages sono pubblici. Non inserire qui credenziali, password, chiavi, backup o dati degli utenti. GitHub Pages non è un hosting privato e non protegge il catalogo con autenticazione.

## Immagini Docker

I file Compose delle applicazioni puntano alle rispettive immagini pubblicate su GHCR. Il workflow di questo repository si occupa esclusivamente di generare e pubblicare il catalogo: non ricostruisce le immagini applicative.

Per Riepiloghi SIMI, l'immagine configurata nel catalogo è:

`ghcr.io/cristianoetzo/simi-is-back-right:latest`

La pubblicazione e gli aggiornamenti di questa immagine devono essere gestiti dal progetto sorgente che la mantiene. Non usare il vecchio workflow che costruiva un'immagine a partire dai sorgenti storici presenti in questa cartella: non era allineato all'immagine indicata dal Compose installabile.

## Persistenza e aggiornamenti

Riepiloghi SIMI conserva i dati nel volume Docker nominato `riepiloghi_data`, montato in `/app/data`. Non eliminare il volume durante gli aggiornamenti o la reinstallazione se vuoi mantenere database, chiave di sessione, logo e altri file applicativi.

Prima di aggiornare un'applicazione:

1. Eseguire un backup dei dati persistenti.
2. Verificare le note di rilascio e la compatibilità della versione.
3. Aggiornare l'applicazione senza eliminare i volumi.
4. Controllare i log e verificare l'accesso all'app.

La cartella `Apps/RiepiloghiSIMI/source` contiene materiale sorgente storico e documentazione di sviluppo. Non costituisce la build ufficiale dell'immagine attualmente indicata dal Compose del catalogo e non deve essere usata per pubblicare automaticamente un'immagine sostitutiva.

## Manutenzione

- Mantenere aggiornati i tag delle immagini e i numeri di versione nei rispettivi Compose.
- Verificare che ogni immagine GHCR sia pubblica oppure che ZimaOS disponga delle credenziali necessarie per scaricarla.
- Non committare file temporanei Python (`__pycache__`, `*.py[cod]`), archivi di backup o segreti.
- Dopo ogni modifica, controllare il workflow **Build and publish ZimaOS catalog** in GitHub Actions.
