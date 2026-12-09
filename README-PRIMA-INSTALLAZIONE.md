# Riepiloghi SIMI - catalogo privato ZimaOS (V2)

Questa è la sorgente del catalogo privato, non ancora un catalogo pubblicato né un'immagine Docker già caricata.

## Contenuto
- `Apps/RiepiloghiSIMI/docker-compose.yml`: definizione installabile ZimaOS App Store V2.
- `Apps/RiepiloghiSIMI/source/`: sorgenti dell'applicazione ricevuti nell'archivio originale.
- `Apps/RiepiloghiSIMI/icon.svg`: icona del catalogo.
- `store-config.json` e `supported-languages.json`: metadati del catalogo.
- `.github/workflows/publish-image.yml`: costruisce e pubblica l'immagine su GHCR.
- `.github/workflows/build-store.yml`: genera `dist/` come artefatto scaricabile.

## Prima di installare

1. Creare un repository GitHub e caricare tutti i file di questa cartella.
2. In `Apps/RiepiloghiSIMI/docker-compose.yml`, sostituire `INSERISCI-USERNAME` con il proprietario GitHub in minuscolo.
3. Verificare che il repository consenta GitHub Actions e che `GITHUB_TOKEN` abbia permesso `packages: write`.
4. Eseguire l'azione **Build and publish Riepiloghi SIMI image**.
5. In GitHub Packages impostare il pacchetto GHCR come **Public**, così ZimaOS può scaricare l'immagine senza credenziali. Il catalogo può rimanere privato; l'immagine pubblica contiene il codice applicativo, non i dati del database.
6. Correggere `x-casaos.icon` nel compose con l'URL HTTPS effettivo dell'icona dopo aver scelto l'hosting.
7. Scegliere un hosting HTTPS privato per i file `dist/`. Eseguire **Build ZimaOS private catalog** indicando la URL HTTPS definitiva che servirà la cartella `dist/`; scaricare l'artefatto `zimaos-private-store-dist` e pubblicarne il contenuto su quell'hosting.
8. In ZimaOS aggiungere l'URL HTTPS del catalogo personalizzato, se la versione installata offre la gestione di store di terze parti.

## Dati e aggiornamenti

Il database, la chiave di sessione e il logo vengono conservati in `${APP_DATA_DIR}/data`, montato su `/app/data`. Non cancellare questa cartella durante gli aggiornamenti o la disinstallazione se vuoi conservare lo storico.

La prima installazione crea il database e l'utente amministratore va creato tramite la procedura CLI documentata nel README dell'applicazione. Non riutilizzare un database di produzione senza prima aver fatto un backup completo della cartella dati.

## Nota sul carattere privato

Il catalogo `dist/` deve essere raggiungibile via HTTPS dal dispositivo ZimaOS. Se l'hosting richiede autenticazione HTTP, il client App Store potrebbe non riuscire a leggerlo: occorre una URL raggiungibile dal dispositivo, protetta tramite rete privata/VPN o altro controllo di accesso compatibile con richieste statiche. Non pubblicare il catalogo su GitHub Pages se deve restare privato.

## Test sorgente

I test presenti nel progetto originale risultano 102 superati. L'esecuzione di test in questo ambiente ha completato il conteggio ma il processo non si è chiuso correttamente entro il timeout; ripetere i test nel workflow di sviluppo prima di una release.
