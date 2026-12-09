"""Gestione da riga di comando: creazione e reimpostazione utenti.

  python -m app.cli crea-utente mario --admin
  python -m app.cli reimposta-password mario
  python -m app.cli db-stato            versione dello schema del database e migrazioni in attesa
  python -m app.cli db-aggiorna         applica le migrazioni (con copia di sicurezza)
  python -m app.cli backup              copia di sicurezza del database in data/backup/
  python -m app.cli nuova-migrazione "descrizione"   (sviluppo) genera una migrazione dai modelli
"""
import argparse
import getpass
import re
import sys
from pathlib import Path

from sqlalchemy import create_engine, select

from . import config, db as db_mod
from .db import crea_session_factory
from .models import Utente
from .security import controlla_password_nuova, hash_password


def _chiedi_password() -> str:
    while True:
        p1 = getpass.getpass("Password: ")
        err = controlla_password_nuova(p1)
        if err:
            print(err)
            continue
        if p1 != getpass.getpass("Ripeti la password: "):
            print("Le password non coincidono.")
            continue
        return p1


def _comando_database(a) -> int:
    url = config.db_url()
    engine = create_engine(url)
    if engine.url.get_backend_name() == "sqlite" and engine.url.database not in (None, ":memory:") \
            and not Path(engine.url.database).exists() and a.cmd in ("db-stato", "backup"):
        print("Il database non esiste ancora: verrà creato al prossimo avvio (o con db-aggiorna).")
        return 0 if a.cmd == "db-stato" else 1             # non lo creo solo per guardarlo
    if a.cmd == "db-stato":
        tabelle = set(__import__("sqlalchemy").inspect(engine).get_table_names())
        if "alembic_version" not in tabelle:
            esiste = bool(db_mod.TABELLE_APP & tabelle)
            print("Database creato prima delle migrazioni: verrà adottato al prossimo avvio."
                  if esiste else "Database vuoto: verrà creato al prossimo avvio.")
            return 0
        s = db_mod.stato(engine)
        print(f"Versione del database: {s['attuale']} | ultima versione: {s['head']}")
        print("Migrazioni in attesa: " + (", ".join(s["in_attesa"]) if s["in_attesa"] else "nessuna"))
    elif a.cmd == "db-aggiorna":
        esito = db_mod.prepara_database(engine)
        print(f"{esito['azione']} (versione {esito['a']})")
        if esito["backup"]:
            print(f"Copia di sicurezza: {esito['backup']}")
    elif a.cmd == "backup":
        percorso = db_mod.backup_database(engine, "manuale")
        print(f"Copia di sicurezza: {percorso}" if percorso
              else "Copia non possibile: il database non è un file SQLite esistente.")
        return 0 if percorso else 1
    else:
        try:
            print("Creata:", db_mod.nuova_migrazione(engine, a.descrizione))
        except RuntimeError as ex:
            print(ex)
            return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crea-utente")
    c.add_argument("username")
    c.add_argument("--admin", action="store_true")
    r = sub.add_parser("reimposta-password")
    r.add_argument("username")
    sub.add_parser("db-stato")
    sub.add_parser("db-aggiorna")
    sub.add_parser("backup")
    nm = sub.add_parser("nuova-migrazione")
    nm.add_argument("descrizione")
    a = ap.parse_args(argv)

    if a.cmd in ("db-stato", "db-aggiorna", "backup", "nuova-migrazione"):
        return _comando_database(a)

    Session = crea_session_factory(config.db_url())
    with Session() as db:
        u = db.scalar(select(Utente).where(Utente.username == a.username))
        if a.cmd == "crea-utente":
            if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", a.username):
                print("Nome utente non valido (3-64 caratteri: lettere, numeri . _ -).")
                return 1
            if u:
                print("Esiste già un utente con questo nome.")
                return 1
            db.add(Utente(username=a.username, password_hash=hash_password(_chiedi_password()),
                          is_admin=a.admin))
            db.commit()
            print(f"Utente «{a.username}» creato{' (amministratore)' if a.admin else ''}.")
        else:
            if not u:
                print("Utente non trovato.")
                return 1
            u.password_hash = hash_password(_chiedi_password())
            u.attivo = True
            db.commit()
            print("Password reimpostata.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
