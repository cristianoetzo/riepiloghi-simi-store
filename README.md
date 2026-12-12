# Cristiano Etzo Store — ZimaOS

Catalogo personale di applicazioni per ZimaOS App Store V2.

## Applicazioni

- **ExemplaLabEdu** — gestionale per agenzie formative.
- **ExemplaLabEdu AI** — gestionale per agenzie formative con database SQLite e configurazione iniziale guidata.
- **Riepiloghi SIMI** — riepiloghi di ore, trasferte e costi del personale.
- **Simi Is Back OMV** — edizione per OpenMediaVault.

## Pubblicazione

Il workflow GitHub Actions `.github/workflows/build-store.yml` genera il catalogo e lo pubblica su GitHub Pages.

URL pubblico: https://cristianoetzo.github.io/Cristiano-Etzo-store/

Il repository e il catalogo GitHub Pages sono pubblici. Non inserire credenziali, chiavi, backup o dati personali. I dati delle applicazioni rimangono nei volumi persistenti del dispositivo ZimaOS.

Le immagini Docker sono pubblicate separatamente su GitHub Container Registry (GHCR). Il workflow del catalogo pubblica soltanto i metadati e i file dell'App Store, non ricostruisce le immagini applicative.

## Repository applicazioni

- [ExemplaLabEdu](https://github.com/cristianoetzo/ExemplaLabEdu)
- [ExemplaLabEdu AI](https://github.com/cristianoetzo/ExemplaLabEdu_ai)
- [ExemplaLabEdu OMV](https://github.com/cristianoetzo/ExemplaLabEdu_omv)
- [Simi-is-Back-right](https://github.com/cristianoetzo/Simi-is-Back-right)
