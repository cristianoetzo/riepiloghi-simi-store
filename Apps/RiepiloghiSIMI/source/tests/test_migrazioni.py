import shutil
import sqlite3
import stat
from datetime import date

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app import db as db_mod
from app.db import (BASELINE, MIGRAZIONI, backup_database, nuova_migrazione, prepara_database,
                    stato)
from app.models import Base, Mese, Riga, Utente

SQLITE_RECENTE = tuple(map(int, sqlite3.sqlite_version.split("."))) >= (3, 35)


def motore(tmp_path, nome="db.sqlite"):
    from sqlalchemy import event
    e = create_engine(f"sqlite:///{tmp_path / nome}")

    @event.listens_for(e, "connect")
    def _fk(c, _):
        c.execute("PRAGMA foreign_keys=ON")
    return e


def copia_migrazioni(tmp_path):
    dest = tmp_path / "migrazioni"
    shutil.copytree(MIGRAZIONI, dest, ignore=shutil.ignore_patterns("__pycache__"))
    return dest


def migrazione_0002(cartella, corpo_upgrade, nome="0002_prova.py"):
    (cartella / "versions" / nome).write_text(
        "from alembic import op\nimport sqlalchemy as sa\n\n"
        "revision = '0002'\ndown_revision = '0001'\nbranch_labels = None\ndepends_on = None\n\n"
        f"def upgrade():\n{corpo_upgrade}\n\ndef downgrade():\n    pass\n")


def dati_di_prova(e):
    with Session(e) as s:
        s.add(Utente(username="admin", password_hash="x", is_admin=True))
        m = Mese(anno=2026, mese=7, sede="Cagliari", tariffa_giornaliera=180, tariffa_ca_or=280,
                 tariffa_ss_nu=330)
        m.righe = [Riga(collaboratore="Rossi Mario", data=date(2026, 7, i), citta="Cagliari",
                        ore=8.0) for i in (1, 2, 3)]
        s.add(m)
        s.commit()


def conta(e, tabella):
    with e.connect() as c:
        return c.exec_driver_sql(f"SELECT COUNT(*) FROM {tabella}").scalar()


def test_database_nuovo_allineato_ai_modelli(tmp_path):
    e = motore(tmp_path)
    esito = prepara_database(e)
    assert esito["azione"] == "creato" and esito["a"] == BASELINE and esito["backup"] is None
    assert stato(e) == dict(attuale=BASELINE, head=BASELINE, in_attesa=[])
    assert prepara_database(e)["azione"] == "gia_aggiornato"                 # secondo avvio: nulla da fare
    with e.connect() as c:                                                    # i modelli e le migrazioni coincidono
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        assert diff == [], diff
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1         # chiavi esterne di nuovo attive
    assert not (tmp_path / "backup").exists()                                 # niente backup su un database nuovo


@pytest.mark.skipif(not SQLITE_RECENTE, reason="SQLite troppo vecchio per simulare il vecchio schema")
def test_adozione_di_un_database_creato_prima_delle_migrazioni(tmp_path):
    e = motore(tmp_path)
    Base.metadata.create_all(e)
    dati_di_prova(e)
    with e.begin() as c:     # schema «vecchio»: senza le tabelle e la colonna arrivate dopo
        for t in ("comuni", "costi_abbinamenti", "costi_dipendenti", "costi_mesi"):
            c.exec_driver_sql(f"DROP TABLE {t}")
        c.exec_driver_sql("ALTER TABLE righe DROP COLUMN tipologia_attivita")
    assert "alembic_version" not in inspect(e).get_table_names()

    esito = prepara_database(e)
    assert esito["azione"] == "adottato" and esito["a"] == BASELINE
    tabelle = set(inspect(e).get_table_names())
    assert {"comuni", "costi_mesi", "costi_dipendenti", "costi_abbinamenti", "alembic_version"} <= tabelle
    assert "tipologia_attivita" in {c["name"] for c in inspect(e).get_columns("righe")}
    assert conta(e, "righe") == 3 and conta(e, "utenti") == 1 and conta(e, "mesi") == 1   # dati intatti
    assert stato(e)["attuale"] == BASELINE and prepara_database(e)["azione"] == "gia_aggiornato"
    with e.connect() as c:
        assert compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata) == []

    # la copia di sicurezza è stata fatta PRIMA e contiene i dati di allora
    copia = esito["backup"]
    assert copia and copia.parent == tmp_path / "backup" and "prima-delle-migrazioni" in copia.name
    assert stat.S_IMODE(copia.stat().st_mode) == 0o600                          # riservata al proprietario
    vecchio = sqlite3.connect(copia)
    assert vecchio.execute("SELECT COUNT(*) FROM righe").fetchone()[0] == 3
    assert "comuni" not in {r[0] for r in vecchio.execute("SELECT name FROM sqlite_master")}
    vecchio.close()
    assert len(list((tmp_path / "backup").glob("*.bak"))) == 1                 # il secondo avvio non ne fa altre


def test_adozione_senza_backup_se_disattivato(tmp_path, monkeypatch):
    e = motore(tmp_path)
    Base.metadata.create_all(e)
    monkeypatch.setenv("RIEPILOGHI_BACKUP_MIGRAZIONI", "0")
    esito = prepara_database(e)
    assert esito["azione"] == "adottato" and esito["backup"] is None and not (tmp_path / "backup").exists()


def test_migrazione_successiva_conserva_i_dati_collegati(tmp_path):
    """Una modifica «batch» a una tabella referenziata da altre non deve cancellare nulla."""
    e = motore(tmp_path)
    prepara_database(e)
    dati_di_prova(e)
    mig = copia_migrazioni(tmp_path)
    migrazione_0002(mig, "    with op.batch_alter_table('mesi') as b:\n"
                         "        b.add_column(sa.Column('nota', sa.String(100), nullable=True))")
    assert stato(e, mig)["in_attesa"] == ["0002"]
    esito = prepara_database(e, script_location=mig)
    assert (esito["azione"], esito["da"], esito["a"]) == ("aggiornato", "0001", "0002")
    assert "prima-di-0002" in esito["backup"].name
    assert "nota" in {c["name"] for c in inspect(e).get_columns("mesi")}
    assert conta(e, "mesi") == 1 and conta(e, "righe") == 3                     # righe non perse (niente cascata)
    with e.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    assert stato(e, mig) == dict(attuale="0002", head="0002", in_attesa=[])


def test_migrazione_che_rompe_i_collegamenti_viene_annullata(tmp_path):
    e = motore(tmp_path)
    prepara_database(e)
    dati_di_prova(e)
    mig = copia_migrazioni(tmp_path)
    migrazione_0002(mig, "    op.execute('DELETE FROM mesi')")                  # lascia le righe «orfane»
    with pytest.raises(RuntimeError, match="riferimenti non validi"):
        prepara_database(e, script_location=mig)
    assert conta(e, "mesi") == 1 and conta(e, "righe") == 3                     # annullata: nulla è cambiato
    assert stato(e, mig)["attuale"] == "0001"
    assert list((tmp_path / "backup").glob("*prima-di-0002*.bak"))              # e la copia di sicurezza c'è


def test_copie_di_sicurezza_conservate_in_numero_limitato(tmp_path):
    e = motore(tmp_path)
    prepara_database(e)
    dati_di_prova(e)
    for _ in range(db_mod.MAX_BACKUP + 3):
        ultima = backup_database(e, "manuale")
    copie = list((tmp_path / "backup").glob("*.bak"))
    assert len(copie) == db_mod.MAX_BACKUP and ultima in copie
    ripristinato = sqlite3.connect(ultima)
    assert ripristinato.execute("SELECT COUNT(*) FROM righe").fetchone()[0] == 3     # la copia è utilizzabile
    ripristinato.close()
    assert backup_database(create_engine("sqlite://"), "x") is None                  # database in memoria: niente copia


def test_nuova_migrazione_per_gli_sviluppatori(tmp_path):
    e = motore(tmp_path)
    prepara_database(e)
    mig = copia_migrazioni(tmp_path)
    percorso = nuova_migrazione(e, "prova generazione", script_location=mig)
    assert percorso.endswith("0002_prova_generazione.py")
    assert prepara_database(e, script_location=mig)["a"] == "0002"
    e2 = motore(tmp_path, "altro.sqlite")                                        # database a 0001 con 0002 in attesa
    prepara_database(e2)
    with pytest.raises(RuntimeError, match="ultima versione"):
        nuova_migrazione(e2, "altra", script_location=mig)


def test_all_avvio_crea_session_factory_usa_le_migrazioni(tmp_path):
    f = db_mod.crea_session_factory(f"sqlite:///{tmp_path / 'x.db'}", seed_zone=False)
    assert stato(f.kw["bind"])["attuale"] == BASELINE


def test_comandi_da_terminale(tmp_path, monkeypatch, capsys):
    from app.cli import main
    url = f"sqlite:///{tmp_path / 'cli.db'}"
    monkeypatch.setenv("RIEPILOGHI_DB", url)
    monkeypatch.setenv("RIEPILOGHI_DATA", str(tmp_path))
    assert main(["db-stato"]) == 0 and "non esiste ancora" in capsys.readouterr().out
    assert main(["backup"]) == 1 and "non esiste ancora" in capsys.readouterr().out
    assert not (tmp_path / "cli.db").exists()                            # guardare non crea il database
    assert main(["db-aggiorna"]) == 0 and "creato (versione 0001)" in capsys.readouterr().out
    assert main(["db-stato"]) == 0
    assert "Versione del database: 0001 | ultima versione: 0001" in capsys.readouterr().out
    assert main(["backup"]) == 0 and "Copia di sicurezza:" in capsys.readouterr().out
    assert main(["db-aggiorna"]) == 0 and "gia_aggiornato" in capsys.readouterr().out
    # database creato prima delle migrazioni
    legacy = create_engine(f"sqlite:///{tmp_path / 'vecchio.db'}")
    Base.metadata.create_all(legacy)
    monkeypatch.setenv("RIEPILOGHI_DB", f"sqlite:///{tmp_path / 'vecchio.db'}")
    assert main(["db-stato"]) == 0 and "creato prima delle migrazioni" in capsys.readouterr().out
    assert main(["db-aggiorna"]) == 0 and "adottato" in capsys.readouterr().out
