"""Database: creazione, migrazioni ordinate (Alembic) e copie di sicurezza.

All'avvio `prepara_database` porta il database all'ultima versione dello schema:
  - database nuovo                  -> lo crea con le migrazioni;
  - database già aggiornato         -> non fa nulla;
  - con migrazioni in attesa        -> copia di sicurezza, poi aggiorna;
  - creato prima delle migrazioni   -> copia di sicurezza, lo porta allo schema attuale
                                       e lo «adotta» (da qui in poi è versionato).
Le modifiche future allo schema si scrivono come nuove migrazioni in app/migrations/versions
(vedi README); non si modificano più le tabelle a mano.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker

from .models import Base, Impostazioni

MIGRAZIONI = Path(__file__).parent / "migrations"
BASELINE = "0001"                     # schema all'introduzione delle migrazioni
TABELLE_APP = {"utenti", "impostazioni", "mesi", "righe"}
MAX_BACKUP = 10                       # copie di sicurezza conservate


def _config(connection, script_location=None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location or MIGRAZIONI))
    cfg.attributes["connection"] = connection
    return cfg


def _migra(engine) -> None:
    """Solo per i database creati prima delle migrazioni: aggiunge le colonne arrivate dopo."""
    insp = inspect(engine)
    if "righe" in insp.get_table_names():
        colonne = {c["name"] for c in insp.get_columns("righe")}
        if "tipologia_attivita" not in colonne:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE righe ADD COLUMN tipologia_attivita "
                                  "VARCHAR(100) NOT NULL DEFAULT ''"))


# ------------------------------------------------------------------ stato
def stato(engine, script_location=None) -> dict:
    """{attuale: revisione del database o None, head: ultima revisione, in_attesa: [revisioni]}"""
    script = ScriptDirectory.from_config(_config(None, script_location))
    with engine.connect() as conn:
        attuale = MigrationContext.configure(conn).get_current_revision()
    in_attesa = []
    for s in script.walk_revisions():             # dalla più recente alla più vecchia
        if s.revision == attuale:
            break
        in_attesa.append(s.revision)
    return dict(attuale=attuale, head=script.get_current_head(), in_attesa=list(reversed(in_attesa)))


# ------------------------------------------------------------ copie di sicurezza
def backup_database(engine, etichetta: str = "manuale") -> Path | None:
    """Copia coerente del database SQLite in `<cartella del database>/backup/`.

    Restituisce il percorso, o None se il database non è un file SQLite. Il file ha permessi
    riservati al proprietario (contiene dati sensibili); si conservano le ultime MAX_BACKUP copie.
    """
    if engine.url.get_backend_name() != "sqlite":
        return None
    percorso = engine.url.database
    if not percorso or percorso == ":memory:" or not Path(percorso).is_file():
        return None
    origine = Path(percorso)
    cartella = origine.parent / "backup"
    cartella.mkdir(exist_ok=True)
    destinazione = cartella / f"{origine.stem}.{etichetta}-{datetime.now():%Y%m%d-%H%M%S-%f}.bak"
    src, dst = sqlite3.connect(origine), sqlite3.connect(destinazione)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    try:
        destinazione.chmod(0o600)
    except OSError:
        pass
    copie = sorted(cartella.glob(f"{origine.stem}.*.bak"), key=lambda p: p.stat().st_mtime,
                   reverse=True)
    for vecchia in copie[MAX_BACKUP:]:
        vecchia.unlink(missing_ok=True)
    return destinazione


@contextmanager
def _senza_chiavi_esterne(engine):
    """Connessione per le migrazioni. In SQLite le modifiche «batch» ricreano le tabelle: con le
    chiavi esterne attive potrebbero cancellare a cascata i dati collegati, quindi si spengono."""
    with engine.connect() as conn:
        sqlite = engine.url.get_backend_name() == "sqlite"
        if sqlite:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()                  # chiude la transazione aperta in automatico da SQLAlchemy
        try:
            with conn.begin():
                yield conn
                if sqlite:
                    problemi = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                    if problemi:
                        raise RuntimeError(f"La migrazione lascerebbe {len(problemi)} riferimenti "
                                           "non validi tra le tabelle: annullata.")
        finally:
            if sqlite:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                conn.commit()


# --------------------------------------------------------------- preparazione
def prepara_database(engine, script_location=None, backup: bool | None = None) -> dict:
    """Porta il database all'ultima versione. Restituisce dict(azione, da, a, backup)."""
    if backup is None:
        backup = os.environ.get("RIEPILOGHI_BACKUP_MIGRAZIONI", "1").lower() not in ("0", "false", "no")
    tabelle = set(inspect(engine).get_table_names())
    esito = dict(azione="gia_aggiornato", da=None, a=None, backup=None)

    if "alembic_version" in tabelle:
        s = stato(engine, script_location)
        esito.update(da=s["attuale"], a=s["head"])
        if s["in_attesa"]:
            if backup:
                esito["backup"] = backup_database(engine, f"prima-di-{s['head']}")
            with _senza_chiavi_esterne(engine) as conn:
                command.upgrade(_config(conn, script_location), "head")
            esito["azione"] = "aggiornato"
    elif TABELLE_APP & tabelle:                   # creato prima delle migrazioni
        if backup:
            esito["backup"] = backup_database(engine, "prima-delle-migrazioni")
        Base.metadata.create_all(engine)          # tabelle introdotte dopo la prima versione
        _migra(engine)
        with _senza_chiavi_esterne(engine) as conn:
            cfg = _config(conn, script_location)
            command.stamp(cfg, BASELINE)
            command.upgrade(cfg, "head")          # eventuali migrazioni successive alla base
        esito.update(azione="adottato", da=None, a=stato(engine, script_location)["head"])
    else:                                         # database nuovo
        with _senza_chiavi_esterne(engine) as conn:
            command.upgrade(_config(conn, script_location), "head")
        esito.update(azione="creato", a=stato(engine, script_location)["head"])
    return esito


def nuova_migrazione(engine, messaggio: str, script_location=None) -> str:
    """(Per chi sviluppa) genera una migrazione dalle differenze tra i modelli e il database.
    Il database deve essere già all'ultima versione. Restituisce il percorso del file creato."""
    s = stato(engine, script_location)
    if s["in_attesa"] or s["attuale"] is None:
        raise RuntimeError("Il database deve essere all'ultima versione: eseguilo prima con db-aggiorna.")
    nuovo_id = f"{int(s['head']) + 1:04d}" if s["head"].isdigit() else None
    with engine.begin() as conn:
        script = command.revision(_config(conn, script_location), message=messaggio,
                                  autogenerate=True, rev_id=nuovo_id)
    return script.path


def crea_session_factory(url: str, seed_zone: bool = True):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    prepara_database(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    with Session() as s:
        if s.get(Impostazioni, 1) is None:
            s.add(Impostazioni(id=1))
            s.commit()
        if seed_zone:
            from .zone import carica_predefinito
            carica_predefinito(s)
    return Session
