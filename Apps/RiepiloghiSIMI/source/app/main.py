"""Applicazione web: riepilogo ore, trasferte e importi con utenti e storico."""
import io
import os
import re
from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, func, select
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import (calcolo, config, costi as costi_mod, grafici, logo as logo_mod, redditivita,
               zone as zone_mod)
from .db import crea_session_factory
from .models import (AbbinamentoCosto, Comune, CostoDipendente, CostoMese, Gruppo, GruppoMembro,
                     Impostazioni, Mese, Riga, SceltaTrasferta, Utente)
from .security import (LimiteTentativi, controlla_password_nuova, csrf_valido,
                       hash_password, nuovo_token_csrf, verifica_finta,
                       verifica_password)

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))

MESI_IT = ["", "Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio",
           "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"]


# ------------------------------------------------------------------ filtri Jinja
def _euro(x) -> str:
    return f"{float(x):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _hhmm(ore) -> str:
    m = round(float(ore) * 60)
    return f"{m // 60}:{m % 60:02d}"


templates.env.filters["euro"] = _euro
templates.env.filters["hhmm"] = _hhmm
templates.env.filters["data_it"] = lambda d: d.strftime("%d/%m/%Y")
templates.env.filters["data_ora"] = lambda d: d.strftime("%d/%m/%Y %H:%M")
templates.env.filters["nome_mese"] = lambda m: MESI_IT[int(m)]


class NonAutenticato(Exception):
    pass


# ------------------------------------------------------------------- dipendenze
def get_db(request: Request):
    db = request.app.state.Session()
    try:
        yield db
    finally:
        db.close()


def utente_corrente(request: Request, db=Depends(get_db)) -> Utente:
    uid = request.session.get("uid")
    u = db.get(Utente, uid) if uid else None
    if u is None or not u.attivo:
        request.session.clear()
        raise NonAutenticato()
    return u


def solo_admin(u: Utente = Depends(utente_corrente)) -> Utente:
    if not u.is_admin:
        raise HTTPException(403, "Operazione riservata agli amministratori.")
    return u


def controlla_csrf(request: Request, token: str | None) -> None:
    if not csrf_valido(request.session.get("csrf"), token):
        raise HTTPException(403, "Token di sicurezza non valido: ricarica la pagina e riprova.")


def _logo_path(request: Request, crea: bool = False) -> Path:
    base = request.app.state.data_dir
    if base is None:
        base = config.data_dir() if crea else config.data_dir_path()
    elif crea:
        base.mkdir(parents=True, exist_ok=True)
    return base / "logo.png"


def _versione_logo(request: Request) -> int:
    """0 se non c'è un logo, altrimenti un numero che cambia a ogni nuovo logo (per la cache)."""
    p = _logo_path(request)
    try:
        return int(p.stat().st_mtime_ns // 1000) if p.is_file() else 0
    except OSError:
        return 0


def flash(request: Request, messaggio: str, tipo: str = "ok") -> None:
    request.session["flash"] = request.session.get("flash", []) + [[tipo, messaggio]]


def render(request: Request, template: str, utente: Utente | None = None, status: int = 200,
           **ctx):
    if request.session.get("uid") and not request.session.get("csrf"):
        request.session["csrf"] = nuovo_token_csrf()
    ctx.update(utente=utente, csrf=request.session.get("csrf", ""),
               messaggi=request.session.pop("flash", []), logo=_versione_logo(request))
    return templates.TemplateResponse(request, template, ctx, status_code=status)


def vai(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def _mese_o_404(db, mese_id: int) -> Mese:
    m = db.get(Mese, mese_id)
    if m is None:
        raise HTTPException(404, "Mese non trovato.")
    return m


def _carica_mese(db, m: Mese):
    righe = db.scalars(select(Riga).where(Riga.mese_id == m.id)).all()
    scelte = db.scalars(select(SceltaTrasferta).where(SceltaTrasferta.mese_id == m.id)).all()
    riep, det = calcolo.calcola_mese(m, righe, scelte, zone_mod.mappa_zone(db))
    return riep, det, scelte


def _gruppi_dict(db) -> dict:
    return {g.nome: {x.collaboratore for x in g.membri}
            for g in db.scalars(select(Gruppo).order_by(Gruppo.nome))}


def _aggregati(db, m: Mese, con_importi: bool):
    righe = db.scalars(select(Riga).where(Riga.mese_id == m.id)).all()
    scelte = db.scalars(select(SceltaTrasferta).where(SceltaTrasferta.mese_id == m.id)).all()
    per_gruppo = calcolo.aggregati_mese(m, righe, _gruppi_dict(db), scelte,
                                        zone_mod.mappa_zone(db))
    if not con_importi:     # gli importi non lasciano il server per chi non è amministratore
        per_gruppo = per_gruppo.drop(columns=calcolo.COL_IMPORTI_AGG, errors="ignore")
    return per_gruppo


def _collaboratori_noti(db) -> list[str]:
    return list(db.scalars(select(Riga.collaboratore).distinct().order_by(Riga.collaboratore)))


def _nome_gruppo_valido(db, nome: str, escludi_id: int | None = None) -> str:
    """Restituisce il nome pulito o solleva ValueError con un messaggio leggibile."""
    nome = " ".join(nome.split())
    if not nome or len(nome) > 100:
        raise ValueError("Il nome del gruppo deve avere da 1 a 100 caratteri.")
    if nome.casefold() == calcolo.SENZA_GRUPPO.casefold():
        raise ValueError(f"«{calcolo.SENZA_GRUPPO}» è un nome riservato.")
    for g in db.scalars(select(Gruppo)):
        if g.id != escludi_id and g.nome.casefold() == nome.casefold():
            raise ValueError("Esiste già un gruppo con questo nome.")
    return nome


def _non_formazione_ricevuta():
    """Condizione SQL: la riga NON è di «Formazione ricevuta»."""
    return func.lower(func.trim(Riga.tipologia_attivita)) != calcolo.FORMAZIONE_RICEVUTA


def _formazione_esclusa(db, mese_id: int) -> tuple[int, float]:
    """(righe, ore) di «Formazione ricevuta» di un mese, escluse dal calcolo."""
    n, ore = db.execute(
        select(func.count(), func.coalesce(func.sum(Riga.ore), 0.0))
        .where(Riga.mese_id == mese_id, ~_non_formazione_ricevuta())).one()
    return int(n), float(ore)


def _tariffe_da_form(sede, g, ca, ss, pred):
    """Valida i parametri; solleva ValueError con un messaggio leggibile."""
    sede = sede.strip()
    if not sede or len(sede) > 100:
        raise ValueError("Indica la città della sede (max 100 caratteri).")
    valori = []
    for nome, v in (("giornaliera", g), ("CA-OR", ca), ("SS-NU", ss)):
        try:
            x = calcolo.numero(v)
        except ValueError:
            raise ValueError(f"Tariffa {nome} non valida.") from None
        if not 0 <= x <= 1_000_000:
            raise ValueError(f"Tariffa {nome} fuori dai limiti consentiti.")
        valori.append(round(x, 2))
    if pred not in calcolo.TARIFFE_TRASF:
        raise ValueError("Tariffa di trasferta predefinita non valida.")
    return sede, *valori, pred


# --------------------------------------------------------------------- importazione
def _salva_mese(db, utente: Utente, nome: str, anno: int, mese_n: int, righe_df,
                esistente: Mese | None) -> Mese:
    """Crea (o sostituisce) un mese con le righe date. Non esegue il commit."""
    nome_file = os.path.basename(nome)[:255]
    if esistente:                       # conserva parametri e scelte, sostituisce le righe
        m = esistente
        db.execute(delete(Riga).where(Riga.mese_id == m.id))
        m.nome_file, m.caricato_da, m.caricato_il = nome_file, utente.username, datetime.now()
    else:
        imp = db.get(Impostazioni, 1)
        m = Mese(anno=anno, mese=mese_n, nome_file=nome_file, caricato_da=utente.username,
                 sede=imp.sede, includi_viaggio=imp.includi_viaggio,
                 tariffa_giornaliera=imp.tariffa_giornaliera,
                 tariffa_ca_or=imp.tariffa_ca_or, tariffa_ss_nu=imp.tariffa_ss_nu,
                 tariffa_predefinita=imp.tariffa_predefinita)
        db.add(m)
        db.flush()

    def _hm(v):
        return str(v)[:5] if v is not None else ""

    record = [dict(mese_id=m.id, collaboratore=r["Collaboratore"][:200],
                   data=r["Data"].date(), citta=r["Città"][:200],
                   dalle=_hm(r["Dalle"]), alle=_hm(r["Alle"]),
                   viaggio=bool(r["Viaggio"]), ore=float(r["Ore"]),
                   tipologia_attivita=str(r["TipoAttivita"])[:100])
              for r in righe_df.to_dict("records")]
    db.execute(Riga.__table__.insert(), record)
    db.flush()
    if esistente:  # elimina le scelte riferite a trasferte che non esistono più
        chiavi = {(r["collaboratore"], r["data"], r["citta"]) for r in record}
        for s in db.scalars(select(SceltaTrasferta).where(SceltaTrasferta.mese_id == m.id)):
            if (s.collaboratore, s.data, s.citta) not in chiavi:
                db.delete(s)
    return m


def importa_file(db, utente: Utente, contenuto: bytes, nome: str,
                 sostituisci: bool, periodo: str) -> dict:
    """Salva un export. Un file con più mesi (anche un anno intero) viene diviso: un mese
    per ciascuno. I mesi già presenti si saltano, salvo `sostituisci`. Tutto o niente.

    Restituisce dict(mesi=[Mese], saltati=[(anno, mese)], righe=int, escluse=int).
    """
    valide, scartate = calcolo.prepara(calcolo.leggi_file(contenuto, nome))
    totale = len(valide)
    periodo = (periodo or "").strip()
    if periodo:
        mt = re.fullmatch(r"(\d{4})-(\d{2})", periodo)
        if not mt or not 1 <= int(mt[2]) <= 12:
            raise calcolo.ErroreFile("Mese di riferimento non valido (usa il formato AAAA-MM).")
        valide = valide[(valide["Data"].dt.year == int(mt[1]))
                        & (valide["Data"].dt.month == int(mt[2]))]
        if valide.empty:
            raise calcolo.ErroreFile("Nel file non ci sono righe del mese indicato.")

    mesi, saltati, n_righe = [], [], 0
    for (anno, mese_n) in sorted(calcolo.periodi(valide)):
        sub = valide[(valide["Data"].dt.year == anno) & (valide["Data"].dt.month == mese_n)]
        esistente = db.scalar(select(Mese).where(Mese.anno == anno, Mese.mese == mese_n))
        if esistente and not sostituisci:
            saltati.append((anno, mese_n))
            continue
        mesi.append(_salva_mese(db, utente, nome, anno, mese_n, sub, esistente))
        n_righe += len(sub)
    db.commit()
    return dict(mesi=mesi, saltati=saltati, righe=n_righe,
                escluse=len(scartate) + (totale - len(valide)))


def _elenco_mesi(coppie: list[tuple[int, int]]) -> str:
    nomi = [f"{MESI_IT[m]} {a}" for a, m in sorted(coppie)]
    if len(nomi) <= 3:
        return ", ".join(nomi)
    return f"{nomi[0]} … {nomi[-1]} ({len(nomi)} mesi)"


# ------------------------------------------------------------------------ app
def create_app(db_url: str | None = None, secret: str | None = None,
               https: bool | None = None, seed_zone: bool = True,
               data_dir: str | Path | None = None) -> FastAPI:
    app = FastAPI(title="Riepilogo ore e trasferte", docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.Session = crea_session_factory(db_url or config.db_url(), seed_zone)
    app.state.limite = LimiteTentativi()
    app.state.data_dir = Path(data_dir) if data_dir else None     # None = cartella di config
    app.add_middleware(
        SessionMiddleware, secret_key=secret or config.secret_key(),
        session_cookie="riepiloghi_sessione", max_age=12 * 3600, same_site="lax",
        https_only=config.https_only() if https is None else https)
    app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

    @app.middleware("http")
    async def intestazioni_sicurezza(request: Request, call_next):
        risposta = await call_next(request)
        risposta.headers["X-Content-Type-Options"] = "nosniff"
        risposta.headers["X-Frame-Options"] = "DENY"
        risposta.headers["Referrer-Policy"] = "same-origin"
        risposta.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'self'; "
            "form-action 'self'; frame-ancestors 'none'")
        risposta.headers.setdefault("Cache-Control", "no-store")
        return risposta

    @app.exception_handler(NonAutenticato)
    async def _non_auth(request: Request, exc: NonAutenticato):
        return vai("/login")

    @app.exception_handler(RequestValidationError)
    async def _richiesta_non_valida(request: Request, exc: RequestValidationError):
        utente = None
        uid = request.session.get("uid")
        if uid:
            with request.app.state.Session() as db:
                utente = db.get(Utente, uid)
        return render(request, "errore.html", utente, 400, codice=400,
                      dettaglio="Richiesta non valida: controlla i campi del modulo (per esempio "
                                "il file da caricare) e riprova.")

    @app.exception_handler(StarletteHTTPException)
    async def _http_exc(request: Request, exc: StarletteHTTPException):
        utente = None
        uid = request.session.get("uid")
        if uid:
            with request.app.state.Session() as db:
                utente = db.get(Utente, uid)
        return render(request, "errore.html", utente, exc.status_code,
                      codice=exc.status_code, dettaglio=exc.detail)

    # ------------------------------------------------------------- accesso
    @app.get("/")
    def home():
        return vai("/mesi")

    @app.get("/login")
    def login_form(request: Request):
        if request.session.get("uid"):
            return vai("/mesi")
        return render(request, "login.html")

    @app.post("/login")
    def login(request: Request, username: str = Form(""), password: str = Form(""),
              db=Depends(get_db)):
        username = username.strip()[:64]
        chiave = f"{request.client.host if request.client else '?'}|{username.lower()}"
        lim = request.app.state.limite
        if lim.bloccato(chiave):
            return render(request, "login.html", status=429,
                          errore="Troppi tentativi falliti. Riprova tra qualche minuto.")
        u = db.scalar(select(Utente).where(Utente.username == username))
        if u is not None and u.attivo and verifica_password(password, u.password_hash):
            lim.azzera(chiave)
            request.session.clear()
            request.session["uid"] = u.id
            request.session["csrf"] = nuovo_token_csrf()
            return vai("/mesi")
        if u is None:
            verifica_finta(password)
        lim.registra_fallimento(chiave)
        return render(request, "login.html", status=401,
                      errore="Nome utente o password non corretti.", username=username)

    @app.post("/logout")
    def logout(request: Request, csrf: str = Form("")):
        controlla_csrf(request, csrf)
        request.session.clear()
        return vai("/login")

    # ---------------------------------------------------------------- mesi
    @app.get("/mesi")
    def elenco_mesi(request: Request, u=Depends(utente_corrente), db=Depends(get_db)):
        mesi = db.scalars(select(Mese).order_by(Mese.anno.desc(), Mese.mese.desc())).all()
        righe = []
        for m in mesi:
            riep, _, _ = _carica_mese(db, m)
            t = calcolo.totali(riep)
            if not u.is_admin:      # niente importi per gli utenti non amministratori
                t = {k: t[k] for k in ("collaboratori", "ore", "giorni_lavorati", "giorni")}
            righe.append((m, t))
        anni = sorted({m.anno for m, _ in righe}, reverse=True)
        return render(request, "mesi.html", u, mesi=righe, anni=anni)

    @app.post("/mesi/carica")
    def carica_mese(request: Request, file: UploadFile = File(...), csrf: str = Form(""),
                    sostituisci: str | None = Form(None), periodo: str = Form(""),
                    u=Depends(utente_corrente), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        limite = config.max_upload_bytes()
        contenuto = file.file.read(limite + 1)
        if not contenuto:
            flash(request, "Seleziona un file da caricare.", "errore")
            return vai("/mesi")
        if len(contenuto) > limite:
            flash(request, f"File troppo grande (massimo {limite // 1024 // 1024} MB).", "errore")
            return vai("/mesi")
        try:
            ris = importa_file(db, u, contenuto, file.filename or "file",
                               bool(sostituisci), periodo)
        except calcolo.ErroreFile as ex:
            flash(request, str(ex), "errore")
            return vai("/mesi")
        mesi, saltati = ris["mesi"], ris["saltati"]
        if not mesi:
            flash(request, f"Nessun mese caricato: {_elenco_mesi(saltati)} "
                  f"{'è già presente' if len(saltati) == 1 else 'sono già presenti'}. "
                  "Spunta «Sostituisci» per ricaricarli.", "errore")
            return vai("/mesi")
        msg = (f"Caricato {_elenco_mesi([(m.anno, m.mese) for m in mesi])}: "
               f"{ris['righe']} righe.")
        if ris["escluse"]:
            msg += f" {ris['escluse']} righe escluse (orario non valido o di altri mesi)."
        if saltati:
            msg += (f" Già presenti e lasciati invariati: {_elenco_mesi(saltati)} "
                    "(spunta «Sostituisci» per ricaricarli).")
        flash(request, msg)
        if len(mesi) == 1:
            return vai(f"/mesi/{mesi[0].id}")
        anni = {m.anno for m in mesi}
        return vai(f"/anni/{anni.pop()}" if len(anni) == 1 else "/mesi")

    @app.get("/mesi/{mese_id}")
    def dettaglio_mese(mese_id: int, request: Request, u=Depends(utente_corrente),
                       db=Depends(get_db)):
        m = _mese_o_404(db, mese_id)
        riep, det, scelte = _carica_mese(db, m)
        tot = calcolo.totali(riep)
        manuali = {(s.collaboratore, s.data, s.citta) for s in scelte}
        senza_zona = int((det["Origine"] == "predefinita").sum())    # solo per l'amministratore
        if not u.is_admin:          # solo ore e giorni: importi e tariffe non lasciano il server
            riep, det = calcolo.senza_importi(riep, det)
            tot = {k: tot[k] for k in ("collaboratori", "ore", "giorni_lavorati", "giorni")}
            manuali = set()
        per_gruppo = _aggregati(db, m, u.is_admin)
        return render(request, "mese.html", u, m=m, riep=riep.to_dict("records"),
                      gruppi=per_gruppo.to_dict("records"),
                      det=det.to_dict("records"), tot=tot,
                      manuali=manuali, tariffe=calcolo.TARIFFE_TRASF,
                      senza_zona=senza_zona if u.is_admin else 0,
                      formazione=_formazione_esclusa(db, m.id))

    @app.post("/mesi/{mese_id}/parametri")
    def salva_parametri(mese_id: int, request: Request, csrf: str = Form(""),
                        sede: str = Form(""), tariffa_giornaliera: str = Form(""),
                        tariffa_ca_or: str = Form(""), tariffa_ss_nu: str = Form(""),
                        tariffa_predefinita: str = Form("CA-OR"),
                        includi_viaggio: str | None = Form(None),
                        u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        m = _mese_o_404(db, mese_id)
        try:
            (m.sede, m.tariffa_giornaliera, m.tariffa_ca_or, m.tariffa_ss_nu,
             m.tariffa_predefinita) = _tariffe_da_form(
                sede, tariffa_giornaliera, tariffa_ca_or, tariffa_ss_nu, tariffa_predefinita)
        except ValueError as ex:
            flash(request, str(ex), "errore")
            return vai(f"/mesi/{m.id}")
        m.includi_viaggio = bool(includi_viaggio)
        db.commit()
        flash(request, "Parametri aggiornati.")
        return vai(f"/mesi/{m.id}")

    @app.post("/mesi/{mese_id}/trasferta")
    def scegli_tariffa(mese_id: int, request: Request, csrf: str = Form(""),
                       collaboratore: str = Form(""), data: str = Form(""),
                       citta: str = Form(""), tariffa: str = Form(""),
                       u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        m = _mese_o_404(db, mese_id)
        try:
            giorno = date.fromisoformat(data)
        except ValueError:
            raise HTTPException(400, "Data non valida.") from None
        if tariffa not in (*calcolo.TARIFFE_TRASF, ""):
            raise HTTPException(400, "Tariffa non valida.")
        esiste = db.scalar(select(Riga.id).where(
            Riga.mese_id == m.id, Riga.collaboratore == collaboratore,
            Riga.data == giorno, Riga.citta == citta).limit(1))
        if esiste is None:
            raise HTTPException(400, "Trasferta non trovata in questo mese.")
        attuale = db.scalar(select(SceltaTrasferta).where(
            SceltaTrasferta.mese_id == m.id, SceltaTrasferta.collaboratore == collaboratore,
            SceltaTrasferta.data == giorno, SceltaTrasferta.citta == citta))
        automatica = (zone_mod.mappa_zone(db).get(calcolo.norm_comune(citta))
                      or m.tariffa_predefinita)
        if tariffa == "" or tariffa == automatica:
            if attuale:
                db.delete(attuale)      # torna alla tariffa automatica (zona o predefinita)
        elif attuale:
            attuale.tariffa = tariffa
        else:
            db.add(SceltaTrasferta(mese_id=m.id, collaboratore=collaboratore, data=giorno,
                                   citta=citta, tariffa=tariffa))
        db.commit()
        return vai(f"/mesi/{m.id}#trasferte")

    @app.post("/mesi/{mese_id}/azzera-scelte")
    def azzera_scelte(mese_id: int, request: Request, csrf: str = Form(""),
                      u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        m = _mese_o_404(db, mese_id)
        db.execute(delete(SceltaTrasferta).where(SceltaTrasferta.mese_id == m.id))
        db.commit()
        flash(request, "Scelte manuali azzerate.")
        return vai(f"/mesi/{m.id}#trasferte")

    @app.post("/mesi/{mese_id}/elimina")
    def elimina_mese(mese_id: int, request: Request, csrf: str = Form(""),
                     u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        m = _mese_o_404(db, mese_id)
        etichetta = f"{MESI_IT[m.mese]} {m.anno}"
        db.delete(m)
        db.commit()
        flash(request, f"{etichetta} eliminato.")
        return vai("/mesi")

    @app.get("/mesi/{mese_id}/esporta.{formato}")
    def esporta(mese_id: int, formato: str, u=Depends(utente_corrente), db=Depends(get_db)):
        if formato not in ("xlsx", "csv"):
            raise HTTPException(404, "Formato non disponibile.")
        m = _mese_o_404(db, mese_id)
        riep, det, _ = _carica_mese(db, m)
        nome = f"Riepilogo_{m.anno}-{m.mese:02d}.{formato}"
        if formato == "xlsx":
            corpo = calcolo.esporta_xlsx(m, riep, det, con_importi=u.is_admin,
                                         per_gruppo=_aggregati(db, m, u.is_admin))
            tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            if not u.is_admin:
                riep, _ = calcolo.senza_importi(riep, det)
            corpo, tipo = calcolo.esporta_csv(riep), "text/csv; charset=utf-8"
        return Response(corpo, media_type=tipo,
                        headers={"Content-Disposition": f'attachment; filename="{nome}"'})

    # ------------------------------------------------------------ riepilogo annuale
    def _anno(db, anno: int, con_importi: bool) -> dict:
        mesi = db.scalars(select(Mese).where(Mese.anno == anno).order_by(Mese.mese)).all()
        if not mesi:
            raise HTTPException(404, "Nessun mese caricato per questo anno.")
        gruppi, zone = _gruppi_dict(db), zone_mod.mappa_zone(db)
        riep_m, grp_m, righe_mesi, per_mese = [], [], [], {}
        for m in mesi:
            righe = db.scalars(select(Riga).where(Riga.mese_id == m.id)).all()
            scelte = db.scalars(
                select(SceltaTrasferta).where(SceltaTrasferta.mese_id == m.id)).all()
            riep, _ = calcolo.calcola_mese(m, righe, scelte, zone)
            riep_m.append(riep)
            grp_m.append(calcolo.aggregati_mese(m, righe, gruppi, scelte, zone))
            per_mese[m.mese] = riep
            righe_mesi.append(dict(id=m.id, nome=MESI_IT[m.mese], **calcolo.totali(riep)))
        riep_anno = calcolo.somma_riepiloghi(riep_m)
        grp_anno = calcolo.somma_gruppi(grp_m, gruppi, set(riep_anno["Collaboratore"]))
        matrice = calcolo.matrice_ore(per_mese)
        tot = calcolo.totali(riep_anno)
        if not con_importi:     # gli importi non lasciano il server per chi non è amministratore
            chiavi = ("collaboratori", "ore", "giorni_lavorati", "giorni")
            tot = {k: tot[k] for k in chiavi}
            righe_mesi = [{k: v for k, v in r.items() if k in ("id", "nome") + chiavi}
                          for r in righe_mesi]
            riep_anno = riep_anno.drop(columns=calcolo.COL_IMPORTI_RIEPILOGO, errors="ignore")
            grp_anno = grp_anno.drop(columns=calcolo.COL_IMPORTI_AGG, errors="ignore")
        return dict(righe_mesi=righe_mesi, tot=tot, riep=riep_anno, gruppi=grp_anno,
                    matrice=matrice)

    @app.get("/anni/{anno}")
    def riepilogo_anno(anno: int, request: Request, u=Depends(utente_corrente),
                       db=Depends(get_db)):
        d = _anno(db, anno, u.is_admin)
        return render(request, "anno.html", u, anno=anno, righe_mesi=d["righe_mesi"],
                      tot=d["tot"], riep=d["riep"].to_dict("records"),
                      gruppi=d["gruppi"].to_dict("records"),
                      matrice=d["matrice"].to_dict("records"), mesi_abb=calcolo.MESI_ABB)

    @app.get("/anni/{anno}/esporta.xlsx")
    def esporta_anno(anno: int, u=Depends(utente_corrente), db=Depends(get_db)):
        d = _anno(db, anno, u.is_admin)
        corpo = calcolo.esporta_xlsx_anno(
            anno, calcolo.tabella_mesi(d["righe_mesi"], u.is_admin), d["matrice"],
            d["riep"], d["gruppi"], u.is_admin)
        return Response(
            corpo, headers={"Content-Disposition": f'attachment; filename="Riepilogo_{anno}.xlsx"'},
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    # ------------------------------------------------------------- lavoratori
    def _riepiloghi_mesi(db) -> list:
        """[(Mese, riepilogo)] di tutti i mesi, dal più vecchio."""
        zone = zone_mod.mappa_zone(db)
        out = []
        for m in db.scalars(select(Mese).order_by(Mese.anno, Mese.mese)):
            righe = db.scalars(select(Riga).where(Riga.mese_id == m.id)).all()
            scelte = db.scalars(
                select(SceltaTrasferta).where(SceltaTrasferta.mese_id == m.id)).all()
            out.append((m, calcolo.calcola_mese(m, righe, scelte, zone)[0]))
        return out

    def _senza_importi_dict(d: dict) -> dict:
        return {k: v for k, v in d.items() if not k.startswith("Importo")}

    @app.get("/lavoratori")
    def elenco_lavoratori(request: Request, q: str = "", anno: str = "",
                          u=Depends(utente_corrente), db=Depends(get_db)):
        lista = _riepiloghi_mesi(db)
        anni = sorted({m.anno for m, _ in lista}, reverse=True)
        sel = int(anno) if anno.isdigit() and int(anno) in anni else None
        parti = [r for m, r in lista if sel is None or m.anno == sel]
        tot = calcolo.somma_riepiloghi(parti)
        mesi_n = {}
        for r in parti:
            for n in r["Collaboratore"]:
                mesi_n[n] = mesi_n.get(n, 0) + 1
        gruppi = _gruppi_dict(db)
        qn = calcolo.norm_comune(q)
        righe = []
        for r in tot.to_dict("records"):
            nome = r["Collaboratore"]
            if qn and qn not in calcolo.norm_comune(nome):
                continue
            r["Mesi"] = mesi_n.get(nome, 0)
            r["Gruppi"] = ", ".join(sorted(g for g, membri in gruppi.items() if nome in membri))
            righe.append(r if u.is_admin else _senza_importi_dict(r))
        return render(request, "lavoratori.html", u, lavoratori=righe, anni=anni, anno=sel,
                      q=q[:100])

    def _scheda(db, nome: str, con_importi: bool) -> dict:
        per_anno: dict[int, list] = {}
        for m, riep in _riepiloghi_mesi(db):
            r = riep[riep["Collaboratore"] == nome]
            if not r.empty:
                per_anno.setdefault(m.anno, []).append((m, r))
        if not nome or not per_anno:
            raise HTTPException(404, "Lavoratore non trovato.")
        pulisci = (lambda d: d) if con_importi else _senza_importi_dict
        anni = []
        for anno in sorted(per_anno, reverse=True):
            mesi = per_anno[anno]
            anni.append(dict(
                anno=anno,
                righe=[pulisci(dict(id=m.id, nome=MESI_IT[m.mese], **r.to_dict("records")[0]))
                       for m, r in mesi],
                tot=pulisci(calcolo.somma_riepiloghi([r for _, r in mesi]).to_dict("records")[0])))
        tutti = [r for mesi in per_anno.values() for _, r in mesi]
        righe_mese = {(m.anno, m.mese): r.to_dict("records")[0]
                      for mesi in per_anno.values() for m, r in mesi}
        complessivo = pulisci(calcolo.somma_riepiloghi(tutti).to_dict("records")[0])
        gruppi = sorted(g for g, membri in _gruppi_dict(db).items() if nome in membri)
        return dict(anni=anni, complessivo=complessivo, gruppi=gruppi, righe_mese=righe_mese,
                    n_mesi=sum(len(v) for v in per_anno.values()))

    @app.get("/lavoratore")
    def scheda_lavoratore(request: Request, nome: str = "", u=Depends(utente_corrente),
                          db=Depends(get_db)):
        nome = nome.strip()[:200]
        d = _scheda(db, nome, u.is_admin)
        costo = _costi_lavoratore(db, nome, d["righe_mese"]) if u.is_admin else []
        return render(request, "lavoratore.html", u, nome=nome, costo=costo, **d)

    @app.get("/lavoratore/esporta.xlsx")
    def esporta_lavoratore(nome: str = "", u=Depends(utente_corrente), db=Depends(get_db)):
        nome = nome.strip()[:200]
        d = _scheda(db, nome, u.is_admin)
        corpo = calcolo.esporta_xlsx_lavoratore(nome, d["anni"], d["complessivo"], u.is_admin)
        sicuro = re.sub(r"[^A-Za-z0-9]+", "_", calcolo.norm_comune(nome)).strip("_") or "lavoratore"
        return Response(
            corpo, headers={"Content-Disposition": f'attachment; filename="Riepilogo_{sicuro}.xlsx"'},
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    # ------------------------------------------------- costo dipendenti (PDF)
    # Dati sensibili (costo del lavoro per dipendente): tutto riservato agli amministratori.
    def _costo_o_404(db, cid: int) -> CostoMese:
        c = db.get(CostoMese, cid)
        if c is None:
            raise HTTPException(404, "Mese dei costi non trovato.")
        return c

    @app.get("/costi")
    def elenco_costi(request: Request, u=Depends(solo_admin), db=Depends(get_db)):
        righe = []
        for c in db.scalars(select(CostoMese).order_by(CostoMese.anno.desc(), CostoMese.mese.desc())):
            totale = sum(v.totale_cent for v in c.voci)
            righe.append(dict(c=c, n=len(c.voci), totale=totale / 100))
        anni = sorted({r["c"].anno for r in righe}, reverse=True)
        return render(request, "costi.html", u, mesi=righe, anni=anni)

    @app.post("/costi/carica")
    def carica_costi(request: Request, file: UploadFile = File(...), csrf: str = Form(""),
                     sostituisci: str | None = Form(None), u=Depends(solo_admin),
                     db=Depends(get_db)):
        controlla_csrf(request, csrf)
        limite = config.max_pdf_bytes()
        contenuto = file.file.read(limite + 1)
        if not contenuto:
            flash(request, "Seleziona un PDF da caricare.", "errore")
            return vai("/costi")
        if len(contenuto) > limite:
            flash(request, f"File troppo grande (massimo {limite // 1024 // 1024} MB).", "errore")
            return vai("/costi")
        try:
            est = costi_mod.leggi_pdf(contenuto)
        except costi_mod.ErroreCosti as ex:
            flash(request, str(ex), "errore")
            return vai("/costi")
        etichetta = f"{MESI_IT[est['mese']]} {est['anno']}"
        esistente = db.scalar(select(CostoMese).where(CostoMese.anno == est["anno"],
                                                       CostoMese.mese == est["mese"]))
        if esistente and not sostituisci:
            flash(request, f"{etichetta} è già presente: spunta «Sostituisci» per ricaricarlo.",
                  "errore")
            return vai("/costi")
        if esistente:
            db.delete(esistente)
            db.flush()
        nuovo = CostoMese(anno=est["anno"], mese=est["mese"], ditta=est["ditta_nome"][:200],
                          nome_file=os.path.basename(file.filename or "file.pdf")[:255],
                          caricato_da=u.username)
        nuovo.voci = [CostoDipendente(codice=v["codice"], nome=v["nome"][:200],
                                      totale_cent=v["totale_cent"]) for v in est["voci"]]
        db.add(nuovo)
        db.commit()
        flash(request, f"Caricato {etichetta} ({est['ditta_nome']}): {len(est['voci'])} dipendenti, "
                       f"totale € {_euro(sum(v['totale_cent'] for v in est['voci']) / 100)}.")
        return vai(f"/costi/{nuovo.id}")

    def _confronto_costi(db, c: CostoMese) -> dict:
        """Affianca costo (PDF) a ore e importi del lavoratore abbinato, per lo stesso mese."""
        mese_simi = db.scalar(select(Mese).where(Mese.anno == c.anno, Mese.mese == c.mese))
        stats = {}
        if mese_simi:
            riep, _, _ = _carica_mese(db, mese_simi)
            stats = {r["Collaboratore"]: r for r in riep.to_dict("records")}
        noti = _collaboratori_noti(db)
        manuali = {a.codice: a.collaboratore for a in db.scalars(select(AbbinamentoCosto))}
        ab = costi_mod.abbina([(v.codice, v.nome) for v in c.voci], noti, manuali)
        righe, ore_tot, imp_tot, costo_abb = [], 0.0, 0.0, 0.0
        for v in c.voci:
            simi = ab[v.codice]
            st = stats.get(simi) if simi else None
            costo = v.totale_cent / 100
            ore = float(st["Ore lavorate"]) if st else None
            imp = float(st["Importo totale"]) if st else None
            if st:
                ore_tot += ore
                imp_tot += imp
                costo_abb += costo
            righe.append(dict(
                codice=v.codice, nome=v.nome, costo=costo, simi=simi, ore=ore, importo=imp,
                costo_ora=(costo / ore if ore else None),
                diff=(imp - costo if st else None),
                scelta=("__auto__" if v.codice not in manuali
                        else ("__nessuno__" if manuali[v.codice] == "" else manuali[v.codice])),
                origine=("manuale" if v.codice in manuali else ("automatico" if simi else ""))))
        return dict(righe=righe, noti=noti, mese_simi=mese_simi, n_abbinati=sum(1 for r in righe if r["simi"]),
                    tot=dict(costo=sum(r["costo"] for r in righe), ore=ore_tot, importo=imp_tot,
                             costo_abbinato=costo_abb,
                             costo_ora=(costo_abb / ore_tot if ore_tot else None),
                             diff=imp_tot - costo_abb))

    def _costi_lavoratore(db, nome: str, righe_mese: dict) -> list[dict]:
        """Costo mese per mese di un lavoratore (dai PDF) con le sue ore e i suoi importi."""
        voci = db.execute(
            select(CostoMese.anno, CostoMese.mese, CostoDipendente.codice, CostoDipendente.nome,
                   CostoDipendente.totale_cent).join(CostoDipendente,
                                                      CostoDipendente.costo_mese_id == CostoMese.id)
            .order_by(CostoMese.anno, CostoMese.mese)).all()
        if not voci:
            return []
        ultimo = {cod: n for _, _, cod, n, _ in voci}                # nome più recente per matricola
        manuali = {a.codice: a.collaboratore for a in db.scalars(select(AbbinamentoCosto))}
        ab = costi_mod.abbina(list(ultimo.items()), _collaboratori_noti(db), manuali)
        miei = {cod for cod, simi in ab.items() if simi == nome}
        per_mese: dict[tuple, int] = {}
        for anno, mese, cod, _, cent in voci:
            if cod in miei:
                per_mese[(anno, mese)] = per_mese.get((anno, mese), 0) + cent
        righe = []
        for (anno, mese), cent in sorted(per_mese.items(), reverse=True):
            st = righe_mese.get((anno, mese))
            costo = cent / 100
            ore = float(st["Ore lavorate"]) if st else None
            imp = float(st["Importo totale"]) if st else None
            righe.append(dict(anno=anno, mese=MESI_IT[mese], costo=costo, ore=ore, importo=imp,
                              costo_ora=(costo / ore if ore else None),
                              diff=(imp - costo if st else None)))
        return righe

    def _costo_ricavo(db, anno: int) -> dict:
        """Righe lavoratore-mese con costo (PDF) e ore/importo (Mesi), per un anno.
        Entrano solo i lavoratori abbinati che nel mese hanno sia il costo sia le ore."""
        cmesi = db.scalars(select(CostoMese).where(CostoMese.anno == anno)
                           .order_by(CostoMese.mese)).all()
        if not cmesi:
            raise HTTPException(404, "Nessun costo caricato per questo anno.")
        stats = {}
        for m in db.scalars(select(Mese).where(Mese.anno == anno)):
            riep, _, _ = _carica_mese(db, m)
            stats[m.mese] = {r["Collaboratore"]: r for r in riep.to_dict("records")}
        noti = _collaboratori_noti(db)
        manuali = {a.codice: a.collaboratore for a in db.scalars(select(AbbinamentoCosto))}
        righe, non_confrontato = [], {}
        for cm in cmesi:
            ab = costi_mod.abbina([(v.codice, v.nome) for v in cm.voci], noti, manuali)
            st = stats.get(cm.mese, {})
            confrontato = 0.0
            for v in cm.voci:
                simi = ab[v.codice]
                if simi and simi in st:
                    costo = v.totale_cent / 100
                    confrontato += costo
                    righe.append(dict(mese=cm.mese, lavoratore=simi, costo=costo,
                                      ore=float(st[simi]["Ore lavorate"]),
                                      importo=float(st[simi]["Importo totale"])))
            non_confrontato[cm.mese] = sum(v.totale_cent for v in cm.voci) / 100 - confrontato
        con_costi = {cm.mese for cm in cmesi}
        return dict(righe=righe, non_confrontato=non_confrontato,
                    mesi_senza_simi=sorted(con_costi - set(stats)),
                    mesi_senza_costi=sorted(set(stats) - con_costi),
                    anni=sorted({a for (a,) in db.execute(select(CostoMese.anno).distinct())},
                                reverse=True))

    @app.get("/costi/anno/{anno}")
    def costo_ricavo_anno(anno: int, request: Request, scopo: str = "",
                          u=Depends(solo_admin), db=Depends(get_db)):
        d = _costo_ricavo(db, anno)
        gruppi = _gruppi_dict(db)
        scopo = redditivita.scopo_valido(scopo[:250], d["righe"], gruppi)
        sel = redditivita.filtra(d["righe"], scopo, gruppi)
        pm = redditivita.per_mese(sel, None if scopo else d["non_confrontato"])
        serie = lambda k: redditivita.serie_mensili(pm, k)
        return render(
            request, "costi_anno.html", u, anno=anno, anni=d["anni"], scopo=scopo,
            gruppi_scelta=sorted((g for g in gruppi if any(r["lavoratore"] in gruppi[g] for r in d["righe"])),
                                 key=str.casefold),
            lavoratori_scelta=sorted({r["lavoratore"] for r in d["righe"]}, key=str.casefold),
            per_mese=[dict(m, nome=MESI_IT[m["mese"]]) for m in pm],
            tot=redditivita.totale(sel), per_lavoratore=redditivita.per_lavoratore(sel),
            per_gruppo=redditivita.per_gruppo(d["righe"], gruppi), n_righe=len(d["righe"]),
            mostra_non_confrontato=not scopo,
            senza_simi=[MESI_IT[m] for m in d["mesi_senza_simi"]],
            senza_costi=[MESI_IT[m] for m in d["mesi_senza_costi"]],
            grafico_importi=grafici.barre(
                calcolo.MESI_ABB, [dict(nome="Importo", classe="g-importo", valori=serie("importo")),
                                   dict(nome="Costo", classe="g-costo", valori=serie("costo"))],
                f"Importo e costo per mese, {anno}", " €"),
            grafico_orari=grafici.linee(
                calcolo.MESI_ABB, [dict(nome="Importo orario", classe="g-importo", valori=serie("importo_ora")),
                                   dict(nome="Costo orario", classe="g-costo", valori=serie("costo_ora"))],
                f"Importo orario e costo orario per mese, {anno}", " €/h"))

    @app.get("/costi/anno/{anno}/esporta.xlsx")
    def esporta_costo_ricavo(anno: int, u=Depends(solo_admin), db=Depends(get_db)):
        import pandas as pd
        d = _costo_ricavo(db, anno)
        gruppi = _gruppi_dict(db)
        righe = d["righe"]

        def tabella(elementi, prima: str, etichetta):
            return pd.DataFrame(
                [(etichetta(e), e.get("lavoratori", ""), e["ore"], e["importo"], e["costo"],
                  e["costo_ora"], e["importo_ora"], e["diff"]) for e in elementi],
                columns=[prima, "Lavoratori", "Ore lavorate", "Importo", "Costo", "Costo orario",
                         "Importo orario", "Importo - costo"])

        pm = redditivita.per_mese(righe, d["non_confrontato"])
        fogli = {"Per mese": tabella(pm, "Mese", lambda e: MESI_IT[e["mese"]]),
                 "Per lavoratore": tabella(redditivita.per_lavoratore(righe), "Lavoratore",
                                           lambda e: e["lavoratore"]),
                 "Per gruppo": tabella(redditivita.per_gruppo(righe, gruppi), "Gruppo",
                                       lambda e: e["gruppo"])}
        fogli["Per mese"]["Costo non confrontato"] = [e["non_confrontato"] for e in pm]
        fogli["Per lavoratore"]["Lavoratori"] = ""
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            for nome, df in fogli.items():
                if nome == "Per lavoratore":
                    df = df.drop(columns="Lavoratori")
                calcolo._pulisci_testi(df).round(2).to_excel(w, sheet_name=nome, index=False)
            for ws in w.book.worksheets:
                for col in ws.columns:
                    ws.column_dimensions[col[0].column_letter].width = (
                        max(len(str(x.value or "")) for x in col) + 3)
                for riga_ in ws.iter_rows(min_row=2):
                    for cella in riga_:
                        if isinstance(cella.value, float):
                            cella.number_format = "#,##0.00"
        return Response(
            buf.getvalue(), headers={"Content-Disposition": f'attachment; filename="Costo_ricavo_{anno}.xlsx"'},
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.get("/costi/{cid}")
    def dettaglio_costi(cid: int, request: Request, u=Depends(solo_admin), db=Depends(get_db)):
        c = _costo_o_404(db, cid)
        return render(request, "costo.html", u, c=c, voci=c.voci, confronto=_confronto_costi(db, c),
                      totale=sum(v.totale_cent for v in c.voci) / 100)

    @app.post("/costi/{cid}/abbina")
    def abbina_costo(cid: int, request: Request, csrf: str = Form(""), codice: str = Form(""),
                     collaboratore: str = Form("__auto__"), u=Depends(solo_admin),
                     db=Depends(get_db)):
        """Collega (o scollega) una matricola a un lavoratore. «__auto__» = abbinamento automatico,
        «__nessuno__» = nessun abbinamento, altrimenti il nome di un lavoratore noto."""
        controlla_csrf(request, csrf)
        c = _costo_o_404(db, cid)
        if codice not in {v.codice for v in c.voci}:
            raise HTTPException(400, "Matricola non presente in questo mese.")
        esistente = db.scalar(select(AbbinamentoCosto).where(AbbinamentoCosto.codice == codice))
        if collaboratore == "__auto__":
            if esistente:
                db.delete(esistente)
        else:
            valore = "" if collaboratore == "__nessuno__" else collaboratore
            if valore and valore not in set(_collaboratori_noti(db)):
                raise HTTPException(400, "Lavoratore sconosciuto.")
            if esistente:
                esistente.collaboratore = valore
            else:
                db.add(AbbinamentoCosto(codice=codice, collaboratore=valore))
        db.commit()
        flash(request, "Abbinamento aggiornato. Vale per tutti i mesi di questa matricola.")
        return vai(f"/costi/{c.id}#abbinamenti")

    @app.get("/costi/{cid}/esporta.{formato}")
    def esporta_costi(cid: int, formato: str, u=Depends(solo_admin), db=Depends(get_db)):
        if formato not in ("xlsx", "csv"):
            raise HTTPException(404, "Formato non disponibile.")
        c = _costo_o_404(db, cid)
        import pandas as pd
        df = pd.DataFrame([(v.codice, v.nome, v.totale_cent / 100) for v in c.voci],
                          columns=["Matricola", "Dipendente", "G TOTALI GENERALI"])
        df = calcolo._pulisci_testi(df)
        nome = f"Costo_dipendenti_{c.anno}-{c.mese:02d}.{formato}"
        if formato == "csv":
            corpo = df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")
            tipo = "text/csv; charset=utf-8"
        else:
            df.loc[len(df)] = ["", "Totale", round(df["G TOTALI GENERALI"].sum(), 2)]
            buf = io.BytesIO()
            conf = pd.DataFrame(
                [(r["codice"], r["nome"], r["costo"], r["simi"] or "", r["ore"], r["importo"],
                  r["costo_ora"], r["diff"]) for r in _confronto_costi(db, c)["righe"]],
                columns=["Matricola", "Dipendente", "G TOTALI GENERALI", "Lavoratore", "Ore lavorate",
                         "Importo", "Costo orario", "Importo - costo"])
            with pd.ExcelWriter(buf, engine="openpyxl") as w:
                df.to_excel(w, sheet_name="Costo dipendenti", index=False)
                calcolo._pulisci_testi(conf).round(2).to_excel(w, sheet_name="Confronto con ore", index=False)
                for ws in w.book.worksheets:
                    for col in ws.columns:
                        ws.column_dimensions[col[0].column_letter].width = (
                            max(len(str(x.value or "")) for x in col) + 3)
                    for riga_ in list(ws.iter_rows(min_row=2)):
                        for cella in riga_:
                            if isinstance(cella.value, float):
                                cella.number_format = "#,##0.00"
            corpo = buf.getvalue()
            tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return Response(corpo, media_type=tipo,
                        headers={"Content-Disposition": f'attachment; filename="{nome}"'})

    @app.post("/costi/{cid}/elimina")
    def elimina_costi(cid: int, request: Request, csrf: str = Form(""),
                      u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        c = _costo_o_404(db, cid)
        etichetta = f"{MESI_IT[c.mese]} {c.anno}"
        db.delete(c)
        db.commit()
        flash(request, f"Costi di {etichetta} eliminati.")
        return vai("/costi")

    # ----------------------------------------------------------------- zone
    def _non_riconosciute(db, zone: dict) -> list[dict]:
        """Città fuori sede nei mesi caricati che non hanno una zona."""
        conta: dict[str, dict] = {}
        for citta, coll, giorno, sede in db.execute(
                select(Riga.citta, Riga.collaboratore, Riga.data, Mese.sede)
                .join(Mese, Mese.id == Riga.mese_id)
                .where(_non_formazione_ricevuta()).distinct()):
            chiave = calcolo.norm_comune(citta)
            if (citta.strip().casefold() == sede.strip().casefold()
                    or not chiave or chiave in zone):
                continue
            voce = conta.setdefault(chiave, dict(nome=citta, trasferte=0))
            voce["trasferte"] += 1
        return sorted(conta.values(), key=lambda v: (-v["trasferte"], v["nome"]))

    def _comune_o_404(db, cid: int) -> Comune:
        c = db.get(Comune, cid)
        if c is None:
            raise HTTPException(404, "Comune non trovato.")
        return c

    def _tariffa_valida(t: str) -> str:
        t = zone_mod.normalizza_tariffa(t)
        if t not in calcolo.TARIFFE_TRASF:
            raise HTTPException(400, "Zona non valida.")
        return t

    @app.get("/zone")
    def zone_pagina(request: Request, q: str = "", zona: str = "",
                    u=Depends(solo_admin), db=Depends(get_db)):
        tutti = db.scalars(select(Comune).order_by(Comune.nome)).all()
        conteggio = {t: sum(1 for c in tutti if c.tariffa == t) for t in calcolo.TARIFFE_TRASF}
        zona = zona if zona in calcolo.TARIFFE_TRASF else ""
        qn = calcolo.norm_comune(q)
        visibili = [c for c in tutti
                    if (not qn or qn in c.nome_norm or qn in calcolo.norm_comune(c.provincia))
                    and (not zona or c.tariffa == zona)]
        return render(request, "zone.html", u, comuni=visibili[:100], n_visibili=len(visibili),
                      conteggio=conteggio, totale=len(tutti), q=q[:100], zona=zona,
                      non_riconosciute=_non_riconosciute(db, {c.nome_norm: 1 for c in tutti}),
                      tariffe=calcolo.TARIFFE_TRASF)

    @app.post("/zone/importa")
    def zone_importa(request: Request, file: UploadFile = File(...), csrf: str = Form(""),
                     sostituisci: str | None = Form(None), u=Depends(solo_admin),
                     db=Depends(get_db)):
        controlla_csrf(request, csrf)
        contenuto = file.file.read(1_000_001)
        if len(contenuto) > 1_000_000:
            flash(request, "File troppo grande (massimo 1 MB).", "errore")
            return vai("/zone")
        try:
            voci = zone_mod.interpreta_elenco(contenuto)
        except zone_mod.ErroreElenco as ex:
            flash(request, str(ex), "errore")
            return vai("/zone")
        nuovi, aggiornati = zone_mod.importa_elenco(db, voci, bool(sostituisci))
        flash(request, f"Elenco importato: {len(voci)} comuni ({nuovi} nuovi, {aggiornati} aggiornati)."
              + (" L'elenco precedente è stato sostituito." if sostituisci else "")
              + " Le zone valgono anche per i mesi già caricati; le scelte manuali sulle singole "
                "trasferte restano.")
        return vai("/zone")

    @app.post("/zone/nuovo")
    def zone_nuovo(request: Request, csrf: str = Form(""), nome: str = Form(""),
                   provincia: str = Form(""), tariffa: str = Form(""),
                   u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        tariffa = _tariffa_valida(tariffa)
        nome = " ".join(nome.split())
        if not nome or len(nome) > 200 or not calcolo.norm_comune(nome):
            flash(request, "Indica il nome del comune (max 200 caratteri).", "errore")
            return vai("/zone")
        chiave = calcolo.norm_comune(nome)
        esistente = db.scalar(select(Comune).where(Comune.nome_norm == chiave))
        if esistente:
            esistente.tariffa = tariffa
            msg = f"Zona di «{esistente.nome}» aggiornata a {tariffa}."
        else:
            db.add(Comune(nome=nome, nome_norm=chiave, tariffa=tariffa,
                          provincia=" ".join(provincia.split())[:100]))
            msg = f"«{nome}» aggiunto alla zona {tariffa}."
        db.commit()
        flash(request, msg + " Vale anche per i mesi già caricati.")
        return vai("/zone")

    @app.post("/zone/{cid}/tariffa")
    def zone_tariffa(cid: int, request: Request, csrf: str = Form(""), tariffa: str = Form(""),
                     q: str = Form(""), zona: str = Form(""), u=Depends(solo_admin),
                     db=Depends(get_db)):
        controlla_csrf(request, csrf)
        c = _comune_o_404(db, cid)
        c.tariffa = _tariffa_valida(tariffa)
        db.commit()
        flash(request, f"Zona di «{c.nome}» aggiornata a {c.tariffa}. Vale anche per i mesi già "
                       "caricati (le scelte manuali sulle singole trasferte restano).")
        from urllib.parse import urlencode
        filtri = urlencode({k: v for k, v in (("q", q), ("zona", zona)) if v})
        return vai("/zone" + (f"?{filtri}" if filtri else ""))

    @app.post("/zone/{cid}/elimina")
    def zone_elimina(cid: int, request: Request, csrf: str = Form(""),
                     u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        c = _comune_o_404(db, cid)
        nome = c.nome
        db.delete(c)
        db.commit()
        flash(request, f"«{nome}» rimosso dall'elenco: le sue trasferte useranno la tariffa "
                       "predefinita del mese.")
        return vai("/zone")

    @app.get("/zone/esporta.csv")
    def zone_esporta(u=Depends(solo_admin), db=Depends(get_db)):
        import pandas as pd
        righe = db.scalars(select(Comune).order_by(Comune.nome)).all()
        df = pd.DataFrame([(c.nome, c.provincia, c.tariffa) for c in righe],
                          columns=["comune", "provincia", "riferimento"])
        corpo = calcolo._pulisci_testi(df).to_csv(index=False, sep=";").encode("utf-8-sig")
        return Response(corpo, media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": 'attachment; filename="comuni_zone.csv"'})

    # --------------------------------------------------------------- gruppi
    @app.get("/gruppi")
    def elenco_gruppi(request: Request, u=Depends(utente_corrente), db=Depends(get_db)):
        gruppi = db.scalars(select(Gruppo).order_by(Gruppo.nome)).all()
        return render(request, "gruppi.html", u, gruppi=gruppi)

    @app.post("/gruppi/nuovo")
    def nuovo_gruppo(request: Request, csrf: str = Form(""), nome: str = Form(""),
                     u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        try:
            g = Gruppo(nome=_nome_gruppo_valido(db, nome))
        except ValueError as ex:
            flash(request, str(ex), "errore")
            return vai("/gruppi")
        db.add(g)
        db.commit()
        flash(request, f"Gruppo «{g.nome}» creato: ora scegli i lavoratori.")
        return vai(f"/gruppi/{g.id}")

    def _gruppo_o_404(db, gid: int) -> Gruppo:
        g = db.get(Gruppo, gid)
        if g is None:
            raise HTTPException(404, "Gruppo non trovato.")
        return g

    @app.get("/gruppi/{gid}")
    def modifica_gruppo(gid: int, request: Request, u=Depends(solo_admin), db=Depends(get_db)):
        g = _gruppo_o_404(db, gid)
        attuali = {x.collaboratore for x in g.membri}
        noti = sorted(set(_collaboratori_noti(db)) | attuali, key=str.casefold)
        return render(request, "gruppo.html", u, g=g, noti=noti, attuali=attuali)

    @app.post("/gruppi/{gid}")
    def salva_gruppo(gid: int, request: Request, csrf: str = Form(""), nome: str = Form(""),
                     membri: list[str] = Form(default=[]), u=Depends(solo_admin),
                     db=Depends(get_db)):
        controlla_csrf(request, csrf)
        g = _gruppo_o_404(db, gid)
        try:
            g.nome = _nome_gruppo_valido(db, nome, escludi_id=g.id)
        except ValueError as ex:
            flash(request, str(ex), "errore")
            return vai(f"/gruppi/{g.id}")
        ammessi = set(_collaboratori_noti(db)) | {x.collaboratore for x in g.membri}
        scelti = sorted({x for x in membri if x in ammessi})
        g.membri.clear()
        db.flush()
        g.membri.extend(GruppoMembro(collaboratore=x) for x in scelti)
        db.commit()
        flash(request, f"Gruppo «{g.nome}» salvato ({len(scelti)} lavoratori).")
        return vai("/gruppi")

    @app.post("/gruppi/{gid}/elimina")
    def elimina_gruppo(gid: int, request: Request, csrf: str = Form(""),
                       u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        g = _gruppo_o_404(db, gid)
        nome = g.nome
        db.delete(g)
        db.commit()
        flash(request, f"Gruppo «{nome}» eliminato.")
        return vai("/gruppi")

    # ---------------------------------------------------------------- logo
    @app.get("/logo")
    def logo(request: Request):
        """Logo aziendale (pubblico: serve anche nella pagina di accesso)."""
        p = _logo_path(request)
        if not p.is_file():
            raise HTTPException(404, "Nessun logo caricato.")
        return Response(p.read_bytes(), media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})

    @app.post("/impostazioni/logo")
    def carica_logo(request: Request, file: UploadFile = File(...), csrf: str = Form(""),
                    u=Depends(solo_admin)):
        controlla_csrf(request, csrf)
        try:
            png = logo_mod.prepara_logo(file.file.read(logo_mod.MAX_BYTE + 1))
        except logo_mod.ErroreLogo as ex:
            flash(request, str(ex), "errore")
            return vai("/impostazioni")
        p = _logo_path(request, crea=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(png)
        tmp.replace(p)                      # scrittura atomica
        flash(request, "Logo aggiornato.")
        return vai("/impostazioni")

    @app.post("/impostazioni/logo/elimina")
    def elimina_logo(request: Request, csrf: str = Form(""), u=Depends(solo_admin)):
        controlla_csrf(request, csrf)
        p = _logo_path(request)
        if p.is_file():
            p.unlink()
        flash(request, "Logo rimosso.")
        return vai("/impostazioni")

    # --------------------------------------------------------- impostazioni
    @app.get("/impostazioni")
    def impostazioni(request: Request, u=Depends(solo_admin), db=Depends(get_db)):
        return render(request, "impostazioni.html", u, imp=db.get(Impostazioni, 1),
                      tariffe=calcolo.TARIFFE_TRASF)

    @app.post("/impostazioni")
    def salva_impostazioni(request: Request, csrf: str = Form(""), sede: str = Form(""),
                           tariffa_giornaliera: str = Form(""), tariffa_ca_or: str = Form(""),
                           tariffa_ss_nu: str = Form(""),
                           tariffa_predefinita: str = Form("CA-OR"),
                           includi_viaggio: str | None = Form(None),
                           u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        imp = db.get(Impostazioni, 1)
        try:
            (imp.sede, imp.tariffa_giornaliera, imp.tariffa_ca_or, imp.tariffa_ss_nu,
             imp.tariffa_predefinita) = _tariffe_da_form(
                sede, tariffa_giornaliera, tariffa_ca_or, tariffa_ss_nu, tariffa_predefinita)
        except ValueError as ex:
            flash(request, str(ex), "errore")
            return vai("/impostazioni")
        imp.includi_viaggio = bool(includi_viaggio)
        db.commit()
        flash(request, "Impostazioni salvate. Valgono per i mesi che caricherai da ora in poi.")
        return vai("/impostazioni")

    # ------------------------------------------------------------- utenti
    @app.get("/utenti")
    def elenco_utenti(request: Request, u=Depends(solo_admin), db=Depends(get_db)):
        utenti = db.scalars(select(Utente).order_by(Utente.username)).all()
        return render(request, "utenti.html", u, utenti=utenti)

    @app.post("/utenti/nuovo")
    def nuovo_utente(request: Request, csrf: str = Form(""), username: str = Form(""),
                     password: str = Form(""), is_admin: str | None = Form(None),
                     u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        username = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", username):
            flash(request, "Nome utente non valido: 3-64 caratteri tra lettere, numeri . _ -",
                  "errore")
        elif (err := controlla_password_nuova(password)):
            flash(request, err, "errore")
        elif db.scalar(select(Utente.id).where(Utente.username == username)):
            flash(request, "Esiste già un utente con questo nome.", "errore")
        else:
            db.add(Utente(username=username, password_hash=hash_password(password),
                          is_admin=bool(is_admin)))
            db.commit()
            flash(request, f"Utente «{username}» creato.")
        return vai("/utenti")

    @app.post("/utenti/{uid}/attivo")
    def attiva_utente(uid: int, request: Request, csrf: str = Form(""),
                      u=Depends(solo_admin), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        bersaglio = db.get(Utente, uid)
        if bersaglio is None:
            raise HTTPException(404, "Utente non trovato.")
        if bersaglio.id == u.id:
            flash(request, "Non puoi disattivare il tuo stesso utente.", "errore")
        else:
            bersaglio.attivo = not bersaglio.attivo
            db.commit()
            flash(request, f"Utente «{bersaglio.username}» "
                           f"{'riattivato' if bersaglio.attivo else 'disattivato'}.")
        return vai("/utenti")

    @app.post("/utenti/{uid}/password")
    def reimposta_password(uid: int, request: Request, csrf: str = Form(""),
                           password: str = Form(""), u=Depends(solo_admin),
                           db=Depends(get_db)):
        controlla_csrf(request, csrf)
        bersaglio = db.get(Utente, uid)
        if bersaglio is None:
            raise HTTPException(404, "Utente non trovato.")
        if (err := controlla_password_nuova(password)):
            flash(request, err, "errore")
        else:
            bersaglio.password_hash = hash_password(password)
            db.commit()
            flash(request, f"Password di «{bersaglio.username}» reimpostata.")
        return vai("/utenti")

    @app.get("/account")
    def account(request: Request, u=Depends(utente_corrente)):
        return render(request, "account.html", u)

    @app.post("/account")
    def cambia_password(request: Request, csrf: str = Form(""),
                        attuale: str = Form(""), nuova: str = Form(""),
                        u=Depends(utente_corrente), db=Depends(get_db)):
        controlla_csrf(request, csrf)
        if not verifica_password(attuale, u.password_hash):
            flash(request, "La password attuale non è corretta.", "errore")
        elif (err := controlla_password_nuova(nuova)):
            flash(request, err, "errore")
        else:
            u.password_hash = hash_password(nuova)
            db.commit()
            flash(request, "Password aggiornata.")
        return vai("/account")

    return app


def app_predefinita() -> FastAPI:
    return create_app()
