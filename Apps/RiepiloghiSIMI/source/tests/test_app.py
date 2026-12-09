import io
import re
import time

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models import Utente
from app.security import hash_password

INTEST = "Data;Collaboratore;Città;Area;Unità di Misura;Tipologia;Dalle;Alle\n"
PASSWORD = "Password123!"


def csv(*righe, nome=None):
    return (INTEST + "\n".join(";".join(r) for r in righe) + "\n").encode("utf-8-sig")


def r(data, coll, citta, dalle, alle, tipo="Dettaglio Appuntamento"):
    return (data, coll, citta, "Area", "Ore", tipo, dalle, alle)


OTTOBRE = csv(
    r("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00"),
    r("2026-10-02", "Rossi Mario", "Cagliari", "09:00", "13:00"),
    r("2026-10-05", "Rossi Mario", "Fonni", "08:00", "16:00"),
    r("2026-10-05", "Rossi Mario", "Fonni", "06:00", "08:00", "Viaggio"),
    r("2026-10-01", "Bianchi Anna", "Cagliari", "09:00", "17:00"),
)


@pytest.fixture()
def app(tmp_path):
    a = create_app(db_url=f"sqlite:///{tmp_path/'t.db'}", secret="x" * 40, https=False,
                   seed_zone=False, data_dir=tmp_path / "dati")
    with a.state.Session() as db:
        db.add(Utente(username="admin", password_hash=hash_password(PASSWORD), is_admin=True))
        db.add(Utente(username="mario", password_hash=hash_password(PASSWORD), is_admin=False))
        db.commit()
    return a


def client(app):
    return TestClient(app, follow_redirects=False)


def token(c, url="/mesi"):
    html = c.get(url).text
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def accedi(app, utente="admin"):
    c = client(app)
    resp = c.post("/login", data={"username": utente, "password": PASSWORD})
    assert resp.status_code == 303
    return c


def carica(c, contenuto=OTTOBRE, nome="ott.csv", **extra):
    data = {"csrf": token(c), **extra}
    return c.post("/mesi/carica", data=data, files={"file": (nome, contenuto, "text/csv")})


def pagina_mese(c, mese_id=1):
    return c.get(f"/mesi/{mese_id}").text


# ------------------------------------------------------------------- accesso
def test_richiede_login(app):
    c = client(app)
    for url in ("/mesi", "/impostazioni", "/utenti", "/mesi/1", "/mesi/1/esporta.xlsx"):
        resp = c.get(url)
        assert resp.status_code == 303 and resp.headers["location"] == "/login", url


def test_login_errato_e_blocco(app):
    c = client(app)
    for _ in range(5):
        assert c.post("/login", data={"username": "admin", "password": "sbagliata"}).status_code == 401
    assert c.post("/login", data={"username": "admin", "password": PASSWORD}).status_code == 429


def test_utente_inesistente_stessa_risposta(app):
    c = client(app)
    resp = c.post("/login", data={"username": "nessuno", "password": "x"})
    assert resp.status_code == 401 and "non corretti" in resp.text


def test_intestazioni_sicurezza(app):
    resp = client(app).get("/login")
    assert "frame-ancestors 'none'" in resp.headers["content-security-policy"]
    assert resp.headers["x-frame-options"] == "DENY"


# ------------------------------------------------------------------ caricamento
def test_caricamento_e_calcoli(app):
    c = accedi(app)
    resp = carica(c)
    assert resp.status_code == 303 and resp.headers["location"] == "/mesi/1"
    html = pagina_mese(c)
    assert "Ottobre 2026" in html
    # Rossi: sede 12h -> 270,00; trasferta 8h x 280 -> 280,00; totale 550,00
    assert "270,00" in html and "280,00" in html and "550,00" in html
    # totale mese: 450 sede + 280 trasferta = 730
    assert "450,00" in html and "730,00" in html
    # le ore di viaggio (2) non sono nel totale di default
    assert "<td class=\"n\">20,00</td>" in html


def test_elenco_mesi_totali(app):
    c = accedi(app)
    carica(c)
    html = c.get("/mesi").text
    assert "Ottobre 2026" in html and "730,00" in html


def test_duplicato_e_sostituzione(app):
    c = accedi(app)
    carica(c)
    carica(c)  # senza «sostituisci»
    assert "già presente" in c.get("/mesi").text
    nuovo = csv(r("2026-10-01", "Verdi Luca", "Cagliari", "09:00", "17:00"))
    assert carica(c, nuovo, sostituisci="on").headers["location"] == "/mesi/1"
    html = pagina_mese(c)
    assert "Verdi Luca" in html and "Rossi Mario" not in html


def test_file_con_piu_mesi_viene_diviso(app):
    misto = csv(r("2026-10-31", "Rossi Mario", "Cagliari", "09:00", "17:00"),
                r("2026-11-02", "Rossi Mario", "Cagliari", "09:00", "17:00"))
    c = accedi(app)
    # con «solo questo mese» se ne carica uno soltanto
    assert carica(c, misto, periodo="2026-11").headers["location"] == "/mesi/1"
    assert "Novembre 2026" in pagina_mese(c, 1) and c.get("/mesi/2").status_code == 404
    # senza indicazioni il file viene diviso: ottobre è nuovo, novembre c'è già e resta com'è
    assert carica(c, misto).headers["location"] == "/mesi/2"
    assert "Ottobre 2026" in pagina_mese(c, 2)
    assert "Novembre 2026 è già presente" not in c.get("/mesi").text   # solo se tutto già presente


def test_file_non_valido(app):
    c = accedi(app)
    carica(c, b"a;b\n1;2\n")
    assert "Colonne mancanti" in c.get("/mesi").text
    carica(c, b"x", nome="virus.exe")
    assert "Formato non supportato" in c.get("/mesi").text


def test_xlsx_in_ingresso(app):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Data", "Collaboratore", "Città", "Dalle", "Alle"])
    ws.append(["2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00"])
    buf = io.BytesIO()
    wb.save(buf)
    c = accedi(app)
    assert carica(c, buf.getvalue(), nome="o.xlsx").headers["location"] == "/mesi/1"
    assert "180,00" in pagina_mese(c)


# ------------------------------------------------------- trasferte e parametri
def test_scelta_tariffa_per_trasferta(app):
    c = accedi(app)
    carica(c)
    form = {"csrf": token(c, "/mesi/1"), "collaboratore": "Rossi Mario",
            "data": "2026-10-05", "citta": "Fonni", "tariffa": "SS-NU"}
    assert c.post("/mesi/1/trasferta", data=form).status_code == 303
    html = pagina_mese(c)
    assert "330,00" in html and "780,00" in html        # 450 + 330
    assert 'class="manuale"' in html
    # tornare alla predefinita cancella la scelta manuale
    form["tariffa"] = "CA-OR"
    c.post("/mesi/1/trasferta", data=form)
    html = pagina_mese(c)
    assert "730,00" in html and 'class="manuale"' not in html
    # azzera
    form["tariffa"] = "SS-NU"
    c.post("/mesi/1/trasferta", data=form)
    c.post("/mesi/1/azzera-scelte", data={"csrf": form["csrf"]})
    assert "730,00" in pagina_mese(c)


def test_scelta_su_trasferta_inesistente(app):
    c = accedi(app)
    carica(c)
    form = {"csrf": token(c, "/mesi/1"), "collaboratore": "Rossi Mario",
            "data": "2026-10-05", "citta": "Altrove", "tariffa": "SS-NU"}
    assert c.post("/mesi/1/trasferta", data=form).status_code == 400
    form.update(citta="Fonni", tariffa="XX-YY")
    assert c.post("/mesi/1/trasferta", data=form).status_code == 400


def test_parametri_mese_e_viaggio(app):
    c = accedi(app)
    carica(c)
    form = {"csrf": token(c, "/mesi/1"), "sede": "Cagliari", "tariffa_giornaliera": "200,00",
            "tariffa_ca_or": "280", "tariffa_ss_nu": "330", "tariffa_predefinita": "CA-OR",
            "includi_viaggio": "on"}
    c.post("/mesi/1/parametri", data=form)
    html = pagina_mese(c)
    # Rossi sede 12/8*200 = 300; trasferta (8+2)/8*280 = 350; Bianchi 200
    assert "300,00" in html and "350,00" in html and "850,00" in html


def test_parametri_non_validi(app):
    c = accedi(app)
    carica(c)
    base = {"csrf": token(c, "/mesi/1"), "sede": "Cagliari", "tariffa_giornaliera": "180",
            "tariffa_ca_or": "280", "tariffa_ss_nu": "330", "tariffa_predefinita": "CA-OR"}
    for campo, val in (("tariffa_giornaliera", "abc"), ("tariffa_ca_or", "-5"),
                       ("tariffa_ss_nu", "nan"), ("tariffa_predefinita", "ZZ"), ("sede", " ")):
        c.post("/mesi/1/parametri", data={**base, campo: val})
        html = c.get("/mesi/1").text          # il messaggio compare una sola volta
        assert 'class="msg errore"' in html, campo
    assert "730,00" in pagina_mese(c)   # nulla è cambiato


def test_storico_non_cambia_con_le_impostazioni(app):
    c = accedi(app)
    carica(c)
    form = {"csrf": token(c, "/impostazioni"), "sede": "Cagliari",
            "tariffa_giornaliera": "100", "tariffa_ca_or": "200", "tariffa_ss_nu": "300",
            "tariffa_predefinita": "SS-NU"}
    c.post("/impostazioni", data=form)
    assert "730,00" in pagina_mese(c, 1)                      # mese vecchio invariato
    nov = csv(r("2026-11-02", "Rossi Mario", "Cagliari", "09:00", "17:00"))
    carica(c, nov)
    assert "100,00" in pagina_mese(c, 2)                      # il nuovo usa le nuove tariffe


# ------------------------------------------------------------- sicurezza e ruoli
def test_csrf_obbligatorio(app):
    c = accedi(app)
    carica(c)
    assert c.post("/mesi/1/azzera-scelte", data={}).status_code == 403
    assert c.post("/mesi/1/azzera-scelte", data={"csrf": "falso"}).status_code == 403
    assert c.post("/logout", data={}).status_code == 403
    assert c.get("/mesi").status_code == 200                  # ancora connesso


def test_utente_semplice_non_e_admin(app):
    adm = accedi(app)
    carica(adm)
    c = accedi(app, "mario")
    assert c.get("/utenti").status_code == 403
    assert c.post("/mesi/1/elimina", data={"csrf": token(c, "/mesi/1")}).status_code == 403
    assert c.post("/impostazioni", data={"csrf": token(c, "/mesi")}).status_code == 403
    assert c.get("/mesi/1").status_code == 200                # ma può consultare le ore


def test_admin_gestisce_utenti(app):
    c = accedi(app)
    t = token(c, "/utenti")
    c.post("/utenti/nuovo", data={"csrf": t, "username": "luca", "password": "corta"})
    assert "almeno 10" in c.get("/utenti").text
    c.post("/utenti/nuovo", data={"csrf": t, "username": "luca", "password": "Segreta12345"})
    assert "luca" in c.get("/utenti").text
    with app.state.Session() as db:
        luca = db.scalar(select(Utente).where(Utente.username == "luca"))
        assert luca.password_hash.startswith("scrypt$") and "Segreta" not in luca.password_hash
    # un utente disattivato perde subito l'accesso
    mario_c = accedi(app, "mario")
    with app.state.Session() as db:
        mid = db.scalar(select(Utente.id).where(Utente.username == "mario"))
    c.post(f"/utenti/{mid}/attivo", data={"csrf": t})
    assert mario_c.get("/mesi").status_code == 303
    # l'admin non può disattivarsi
    with app.state.Session() as db:
        aid = db.scalar(select(Utente.id).where(Utente.username == "admin"))
    c.post(f"/utenti/{aid}/attivo", data={"csrf": t})
    assert c.get("/mesi").status_code == 200


def test_cambio_password(app):
    c = accedi(app, "mario")
    t = token(c, "/account")
    c.post("/account", data={"csrf": t, "attuale": "no", "nuova": "NuovaPassword99"})
    assert "non è corretta" in c.get("/account").text
    c.post("/account", data={"csrf": t, "attuale": PASSWORD, "nuova": "NuovaPassword99"})
    nuovo = client(app)
    assert nuovo.post("/login", data={"username": "mario", "password": "NuovaPassword99"}).status_code == 303


def test_html_escape(app):
    xss = csv(r("2026-10-01", "<script>alert(1)</script>", "Cagliari", "09:00", "17:00"))
    c = accedi(app)
    carica(c, xss)
    html = pagina_mese(c)
    assert "<script>alert(1)" not in html and "&lt;script&gt;" in html


# --------------------------------------------------------------------- export
def test_export(app):
    c = accedi(app)
    carica(c, csv(r("2026-10-01", "=CMD()", "Cagliari", "09:00", "17:00"),
                  r("2026-10-05", "Rossi Mario", "Fonni", "08:00", "16:00")))
    x = c.get("/mesi/1/esporta.xlsx")
    assert x.status_code == 200 and "attachment" in x.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Riepilogo", "Dettaglio trasferte", "Parametri"]
    nomi = [row[0].value for row in wb["Riepilogo"].iter_rows(min_row=2)]
    assert "'=CMD()" in nomi                                   # niente formule da dati esterni
    assert wb["Riepilogo"]["I2"].number_format == "#,##0.00"
    cs = c.get("/mesi/1/esporta.csv")
    assert cs.content.startswith(b"\xef\xbb\xbfCollaboratore;")
    assert c.get("/mesi/1/esporta.pdf").status_code == 404


def test_elimina_mese(app):
    c = accedi(app)
    carica(c)
    assert c.post("/mesi/1/elimina", data={"csrf": token(c, "/mesi/1")}).status_code == 303
    assert c.get("/mesi/1").status_code == 404


# --------------------------------------- gli utenti semplici vedono solo le ore
IMPORTI = ("730,00", "550,00", "270,00", "450,00", "280,00", "180,00", "330,00", "180")


def test_utente_semplice_non_vede_importi(app):
    adm = accedi(app)
    carica(adm)
    adm.post("/mesi/1/trasferta", data={"csrf": token(adm, "/mesi/1"), "collaboratore": "Rossi Mario",
             "data": "2026-10-05", "citta": "Fonni", "tariffa": "SS-NU"})
    # l'amministratore li vede
    html_adm = pagina_mese(adm)
    assert "780,00" in html_adm and "Importo" in html_adm and "SS-NU" in html_adm

    c = accedi(app, "mario")
    for url in ("/mesi/1", "/mesi"):
        html = c.get(url).text
        for x in IMPORTI + ("780,00", "Importo", "Tariffa", "SS-NU", "CA-OR", "€"):
            assert x not in html, (url, x)
    html = pagina_mese(c)
    # ma vede ore e giorni di trasferta
    assert "Rossi Mario" in html and "28,00" in html and "Fonni" in html and "Ore attività" in html
    assert "Ore di viaggio" in html and "escluse" in html
    # nessun modulo per modificare i parametri
    assert 'action="/mesi/1/parametri"' not in html and 'action="/mesi/1/trasferta"' not in html


def test_utente_semplice_non_modifica_tariffe(app):
    adm = accedi(app)
    carica(adm)
    c = accedi(app, "mario")
    t = token(c, "/mesi")
    base = {"csrf": t, "sede": "Cagliari", "tariffa_giornaliera": "1", "tariffa_ca_or": "1",
            "tariffa_ss_nu": "1", "tariffa_predefinita": "CA-OR"}
    assert c.post("/mesi/1/parametri", data=base).status_code == 403
    assert c.post("/mesi/1/trasferta", data={"csrf": t, "collaboratore": "Rossi Mario",
                  "data": "2026-10-05", "citta": "Fonni", "tariffa": "SS-NU"}).status_code == 403
    assert c.post("/mesi/1/azzera-scelte", data={"csrf": t}).status_code == 403
    assert c.get("/impostazioni").status_code == 403
    assert "730,00" in pagina_mese(adm)                       # nulla è cambiato


def test_export_utente_semplice_senza_importi(app):
    adm = accedi(app)
    carica(adm)
    c = accedi(app, "mario")
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/mesi/1/esporta.xlsx").content))
    testo = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            testo.append(" ".join(str(v) for v in row if v is not None))
    tutto = "\n".join(testo)
    assert "Importo" not in tutto and "Tariffa" not in tutto and "730" not in tutto
    assert "Rossi Mario" in tutto and "Ore lavorate" in tutto
    assert wb["Riepilogo"].max_column == 7                   # nome + 6 colonne di ore/giorni
    csvtxt = c.get("/mesi/1/esporta.csv").content.decode("utf-8-sig")
    assert "Importo" not in csvtxt and "Rossi Mario" in csvtxt
    # l'amministratore continua a ricevere tutto
    wb_a = openpyxl.load_workbook(io.BytesIO(adm.get("/mesi/1/esporta.xlsx").content))
    assert wb_a["Riepilogo"].max_column == 10


# ------------------------------------------------------------ gruppi e aree
def ra(data, coll, citta, dalle, alle, area, tipo="Dettaglio Appuntamento"):
    return (data, coll, citta, area, "Ore", tipo, dalle, alle)


CON_AREE = csv(
    ra("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00", "Formazione"),
    ra("2026-10-02", "Rossi Mario", "Cagliari", "09:00", "13:00", "Consulenza"),
    ra("2026-10-05", "Rossi Mario", "Fonni", "08:00", "16:00", "Formazione"),
    ra("2026-10-05", "Rossi Mario", "Fonni", "06:00", "08:00", "Formazione", "Viaggio"),
    ra("2026-10-01", "Bianchi Anna", "Cagliari", "09:00", "17:00", "Consulenza"),
)


def righe_tabella(html, sezione):
    """{prima cella: altre celle} della tabella della sezione indicata."""
    sez = re.search(rf'<section[^>]*id="{sezione}".*?</section>', html, re.S).group(0)
    out = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", sez, re.S):
        celle = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if celle and not tr.lstrip().startswith("<th"):
            out[celle[0]] = celle[1:]
    return out


def crea_gruppo(c, nome, membri):
    resp = c.post("/gruppi/nuovo", data={"csrf": token(c, "/gruppi"), "nome": nome})
    assert resp.status_code == 303, resp.text
    gid = int(resp.headers["location"].rsplit("/", 1)[1]) if "/gruppi/" in resp.headers["location"] else None
    if gid is not None:
        c.post(f"/gruppi/{gid}", data={"csrf": token(c, f"/gruppi/{gid}"), "nome": nome,
                                         "membri": membri})
    return gid


def test_giorni_lavorati(app):
    c = accedi(app)
    carica(c, CON_AREE)
    riep = righe_tabella(pagina_mese(c), "riepilogo")
    # Rossi: 3 giorni lavorati (1, 2, 5 ottobre), 1 di trasferta; viaggio escluso dalle ore
    assert riep["Rossi Mario"][:6] == ["20,00", "20:00", "12,00", "8,00", "3", "1"]
    assert riep["Bianchi Anna"][4] == "1"
    assert riep["Totale (2)"][4] == "4"                         # persona-giorno
    assert "di cui viaggio" not in pagina_mese(c)               # colonna tolta dal riepilogo
    assert 'id="aree"' not in pagina_mese(c) and "Per area" not in pagina_mese(c)




def test_gruppi_totali_e_senza_gruppo(app):
    c = accedi(app)
    carica(c, CON_AREE)
    assert "Nessun gruppo definito" in pagina_mese(c)
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    g = righe_tabella(pagina_mese(c), "gruppi")
    assert g["Team A"][:7] == ["1", "20,00", "20:00", "12,00", "8,00", "3", "1"]
    assert g["Senza gruppo"][:7] == ["1", "8,00", "8:00", "8,00", "0,00", "1", "0"]
    # un lavoratore può stare in più gruppi; allora nessuno resta senza gruppo
    crea_gruppo(c, "Team B", ["Rossi Mario", "Bianchi Anna"])
    g = righe_tabella(pagina_mese(c), "gruppi")
    assert g["Team B"][:7] == ["2", "28,00", "28:00", "20,00", "8,00", "4", "1"]
    assert g["Team A"][0] == "1" and "Senza gruppo" not in g


def test_gestione_gruppi(app):
    c = accedi(app)
    carica(c, CON_AREE)
    gid = crea_gruppo(c, "  Team   A ", ["Rossi Mario", "Sconosciuto"])
    assert gid == 1
    html = c.get("/gruppi").text
    assert "Team A" in html and "Rossi Mario" in html and "Sconosciuto" not in html  # nomi ignoti scartati
    t = token(c, "/gruppi")
    # nomi non validi
    for nome in ("", "team a", "SENZA GRUPPO", "x" * 101):
        c.post("/gruppi/nuovo", data={"csrf": t, "nome": nome})
        assert 'class="msg errore"' in c.get("/gruppi").text, nome
    # rinomina e svuota
    c.post("/gruppi/1", data={"csrf": t, "nome": "Squadra", "membri": []})
    html = c.get("/gruppi").text
    assert "Squadra" in html and "Team A" not in html and "Rossi Mario" not in html
    # elimina
    assert c.post("/gruppi/1/elimina", data={"csrf": t}).status_code == 303
    c.get("/gruppi")                                  # fa sparire il messaggio di conferma
    assert "Squadra" not in c.get("/gruppi").text
    assert c.get("/gruppi/1").status_code == 404


def test_gruppi_permessi(app):
    adm = accedi(app)
    carica(adm, CON_AREE)
    crea_gruppo(adm, "Team A", ["Rossi Mario"])
    c = accedi(app, "mario")
    t = token(c, "/gruppi")
    assert "Team A" in c.get("/gruppi").text                   # tutti possono consultarli
    assert c.post("/gruppi/nuovo", data={"csrf": t, "nome": "Mio"}).status_code == 403
    assert c.get("/gruppi/1").status_code == 403
    assert c.post("/gruppi/1", data={"csrf": t, "nome": "Mio", "membri": []}).status_code == 403
    assert c.post("/gruppi/1/elimina", data={"csrf": t}).status_code == 403
    # vedono ore e giorni per gruppo, ma nessun importo
    html = pagina_mese(c)
    assert righe_tabella(html, "gruppi")["Team A"][1] == "20,00"
    assert "€" not in html and "Importo" not in html
    assert 'href="/gruppi">Gestisci gruppi' not in html


def test_export_con_gruppi_e_aree(app):
    adm = accedi(app)
    carica(adm, CON_AREE)
    crea_gruppo(adm, "Team A", ["Rossi Mario"])
    for utente, importi in (("admin", True), ("mario", False)):
        c = adm if utente == "admin" else accedi(app, "mario")
        wb = openpyxl.load_workbook(io.BytesIO(c.get("/mesi/1/esporta.xlsx").content))
        assert wb.sheetnames[:2] == ["Riepilogo", "Dettaglio trasferte"]
        assert "Per gruppo" in wb.sheetnames and "Per area" not in wb.sheetnames
        gr = {row[0]: row[1:] for row in wb["Per gruppo"].iter_rows(min_row=2, values_only=True)}
        assert gr["Team A"][1] == 20          # ore lavorate
        for foglio in ("Riepilogo", "Per gruppo"):
            intest = [c_.value for c_ in wb[foglio][1]]
            assert ("Importo totale" in intest) == importi, foglio


def test_database_con_vecchia_colonna_area(tmp_path):
    """Un database creato da una versione precedente (colonna `area` obbligatoria con
    valore predefinito vuoto) continua a funzionare senza migrazioni."""
    from app.db import crea_session_factory
    url = f"sqlite:///{tmp_path/'vecchio.db'}"
    eng = crea_session_factory(url, seed_zone=False).kw["bind"]
    with eng.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE righe ADD COLUMN area VARCHAR(200) NOT NULL DEFAULT ''")
        conn.exec_driver_sql("DROP TABLE alembic_version")         # database «di prima delle migrazioni»
    eng.dispose()
    a = create_app(db_url=url, secret="x" * 40, https=False, seed_zone=False)
    with a.state.Session() as db:
        db.add(Utente(username="admin", password_hash=hash_password(PASSWORD), is_admin=True))
        db.commit()
    c = accedi(a)
    assert carica(c).headers["location"] == "/mesi/1"
    assert "730,00" in pagina_mese(c)


# ------------------------------------------- importi per gruppo e per area (admin)
def test_importi_per_gruppo(app):
    c = accedi(app)
    carica(c, CON_AREE)
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    crea_gruppo(c, "Team B", ["Rossi Mario", "Bianchi Anna"])
    gruppi = righe_tabella(pagina_mese(c), "gruppi")
    # colonne dopo le prime 7: importo sede, trasferta, totale (180 €/g, CA-OR 280 €)
    assert gruppi["Team A"][7:] == ["270,00", "280,00", "550,00"]
    assert gruppi["Team B"][7:] == ["450,00", "280,00", "730,00"]       # = totale del mese
    # con viaggi inclusi e SS-NU per la trasferta: (8 + 2) h / 8 x 330 = 412,50
    c.post("/mesi/1/parametri", data={
        "csrf": token(c, "/mesi/1"), "sede": "Cagliari", "tariffa_giornaliera": "180",
        "tariffa_ca_or": "280", "tariffa_ss_nu": "330", "tariffa_predefinita": "CA-OR",
        "includi_viaggio": "on"})
    c.post("/mesi/1/trasferta", data={"csrf": token(c, "/mesi/1"), "collaboratore": "Rossi Mario",
                                       "data": "2026-10-05", "citta": "Fonni", "tariffa": "SS-NU"})
    html = pagina_mese(c)
    gruppi, riep = righe_tabella(html, "gruppi"), righe_tabella(html, "riepilogo")
    assert gruppi["Team A"][7:] == ["270,00", "412,50", "682,50"]
    assert riep["Rossi Mario"][6:] == gruppi["Team A"][7:]           # coerente col riepilogo
    assert gruppi["Team B"][9] == riep["Totale (2)"][8]


def test_importi_gruppi_mai_agli_utenti_semplici(app):
    adm = accedi(app)
    carica(adm, CON_AREE)
    crea_gruppo(adm, "Team A", ["Rossi Mario"])
    c = accedi(app, "mario")
    html = pagina_mese(c)
    assert righe_tabella(html, "gruppi")["Team A"] == ["1", "20,00", "20:00", "12,00", "8,00", "3", "1"]
    for x in ("550,00", "730,00", "280,00", "Importo", "€"):
        assert x not in html, x


def test_importi_con_mese_senza_righe_valide_per_gruppo(app):
    """Un gruppo senza membri presenti nel mese compare a zero, anche per l'amministratore."""
    c = accedi(app)
    carica(c, CON_AREE)
    gid = crea_gruppo(c, "Vuoto", ["Rossi Mario"])
    c.post(f"/gruppi/{gid}", data={"csrf": token(c, f"/gruppi/{gid}"), "nome": "Vuoto", "membri": []})
    g = righe_tabella(pagina_mese(c), "gruppi")
    assert g["Vuoto"] == ["0", "0,00", "0:00", "0,00", "0,00", "0", "0", "0,00", "0,00", "0,00"]


# ------------------------------------------------------------- file annuale
def ru(data, coll, citta, dalle, alle, tipo="Dettaglio Appuntamento"):
    return r(data, coll, citta, dalle, alle, tipo)


# ottobre = OTTOBRE (Rossi 20 h, Bianchi 8 h, trasferta di Rossi a Fonni);
# novembre: Rossi 8 h in sede, Bianchi 8 h in trasferta a Fonni
ANNO = csv(
    *[ru(*x) if len(x) == 5 else ru(*x[:5], x[5]) for x in (
        ("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00"),
        ("2026-10-02", "Rossi Mario", "Cagliari", "09:00", "13:00"),
        ("2026-10-05", "Rossi Mario", "Fonni", "08:00", "16:00"),
        ("2026-10-05", "Rossi Mario", "Fonni", "06:00", "08:00", "Viaggio"),
        ("2026-10-01", "Bianchi Anna", "Cagliari", "09:00", "17:00"),
        ("2026-11-03", "Rossi Mario", "Cagliari", "09:00", "17:00"),
        ("2026-11-03", "Bianchi Anna", "Fonni", "08:00", "16:00"),
    )])


def test_file_annuale_crea_un_mese_per_ciascuno(app):
    c = accedi(app)
    resp = carica(c, ANNO)
    assert resp.headers["location"] == "/anni/2026"
    html = c.get("/mesi").text
    assert "Ottobre 2026" in html and "Novembre 2026" in html and "Anno 2026" in html
    assert "730,00" in pagina_mese(c, 1)                       # ottobre come prima
    assert "460,00" in pagina_mese(c, 2)                       # 180 sede + 280 trasferta


def test_riepilogo_annuale(app):
    c = accedi(app)
    carica(c, ANNO)
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    html = c.get("/anni/2026").text
    mesi = righe_tabella(html, "mesi-anno")
    # collaboratori, ore, giorni lavorati, giorni trasferta, importo sede, trasferta, totale
    assert mesi["Ottobre"] == ["2", "28,00", "4", "1", "450,00", "280,00", "730,00"]
    assert mesi["Novembre"] == ["2", "16,00", "2", "1", "180,00", "280,00", "460,00"]
    assert mesi["Anno 2026"] == ["2", "44,00", "6", "2", "630,00", "560,00", "1.190,00"]
    ore = righe_tabella(html, "ore-mese")
    assert ore["Rossi Mario"][9:11] == ["20,00", "8,00"] and ore["Rossi Mario"][-1] == "28,00"
    assert ore["Rossi Mario"][0] == "–"                        # gennaio: nessuna attività
    assert ore["Bianchi Anna"][-1] == "16,00"
    coll = righe_tabella(html, "collaboratori-anno")
    assert coll["Rossi Mario"][:6] == ["28,00", "28:00", "20,00", "8,00", "4", "1"]
    assert coll["Rossi Mario"][6:] == ["450,00", "280,00", "730,00"]
    assert coll["Bianchi Anna"][6:] == ["180,00", "280,00", "460,00"]
    gr = righe_tabella(html, "gruppi-anno")
    assert gr["Team A"][:7] == ["1", "28,00", "28:00", "20,00", "8,00", "4", "1"]
    assert gr["Team A"][7:] == ["450,00", "280,00", "730,00"]
    assert gr["Senza gruppo"][0] == "1" and gr["Senza gruppo"][9] == "460,00"
    # il totale annuale è la somma dei mesi anche per gruppo
    assert "area" not in html.lower().replace("particolare", "")


def test_riepilogo_annuale_usa_i_parametri_di_ogni_mese(app):
    c = accedi(app)
    carica(c, ANNO)
    form = {"csrf": token(c, "/mesi/2"), "sede": "Cagliari", "tariffa_giornaliera": "200",
            "tariffa_ca_or": "300", "tariffa_ss_nu": "330", "tariffa_predefinita": "CA-OR"}
    c.post("/mesi/2/parametri", data=form)                     # solo novembre cambia
    mesi = righe_tabella(c.get("/anni/2026").text, "mesi-anno")
    assert mesi["Ottobre"][6] == "730,00" and mesi["Novembre"][6] == "500,00"   # 200 + 300
    assert mesi["Anno 2026"][6] == "1.230,00"


def test_ricaricamento_annuale_salta_i_mesi_presenti(app):
    c = accedi(app)
    ottobre = csv(r("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00"))
    carica(c, ottobre)
    # il file annuale ha ottobre (già presente) e novembre (nuovo)
    resp = carica(c, ANNO)
    assert resp.headers["location"] == "/mesi/2"               # un solo mese nuovo
    html = c.get("/mesi").text
    assert "Già presenti e lasciati invariati: Ottobre 2026" in html
    assert "180,00" in pagina_mese(c, 1) and "730,00" not in pagina_mese(c, 1)  # ottobre invariato
    # tutti già presenti -> errore e nulla cambia
    carica(c, ANNO)
    assert 'class="msg errore"' in c.get("/mesi").text
    # con «sostituisci» ottobre viene ricaricato dal file annuale
    assert carica(c, ANNO, sostituisci="on").headers["location"] == "/anni/2026"
    assert "730,00" in pagina_mese(c, 1)


def test_riepilogo_annuale_utente_semplice(app):
    adm = accedi(app)
    carica(adm, ANNO)
    crea_gruppo(adm, "Team A", ["Rossi Mario"])
    c = accedi(app, "mario")
    html = c.get("/anni/2026").text
    for x in ("€", "Importo", "730,00", "1.190,00", "450,00", "280,00", "180,00", "560,00"):
        assert x not in html, x
    assert righe_tabella(html, "mesi-anno")["Anno 2026"] == ["2", "44,00", "6", "2"]
    assert righe_tabella(html, "gruppi-anno")["Team A"] == ["1", "28,00", "28:00", "20,00", "8,00", "4", "1"]
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/anni/2026/esporta.xlsx").content))
    tutto = " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True)
                     for v in row if v is not None)
    assert "Importo" not in tutto and "Rossi Mario" in tutto


def test_esportazione_annuale_admin(app):
    c = accedi(app)
    carica(c, ANNO)
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    x = c.get("/anni/2026/esporta.xlsx")
    assert "Riepilogo_2026.xlsx" in x.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Per mese", "Ore per mese", "Per collaboratore", "Per gruppo"]
    righe_mese = {row[0]: row for row in wb["Per mese"].iter_rows(min_row=2, values_only=True)}
    assert righe_mese["Ottobre"][-1] == 730 and righe_mese["Novembre"][-1] == 460
    ore = {row[0]: row for row in wb["Ore per mese"].iter_rows(min_row=2, values_only=True)}
    assert ore["Rossi Mario"][10] == 20 and ore["Rossi Mario"][1] is None and ore["Rossi Mario"][-1] == 28


def test_anno_inesistente_e_accesso(app):
    c = accedi(app)
    assert c.get("/anni/1999").status_code == 404
    assert c.get("/anni/1999/esporta.xlsx").status_code == 404
    assert client(app).get("/anni/2026").status_code == 303     # senza login


# ------------------------------------------------------------ zone dei comuni
ELENCO = "comune,provincia,riferimento\nFonni,Nuoro,SS-NU\nOlbia,Sassari,SS-NU\nCagliari,Cagliari,CA-OR\n".encode()


def importa_zone(c, contenuto=ELENCO, nome="comuni.csv", **extra):
    return c.post("/zone/importa", data={"csrf": token(c, "/zone"), **extra},
                  files={"file": (nome, contenuto, "text/csv")})


def test_elenco_predefinito_all_avvio(tmp_path):
    a = create_app(db_url=f"sqlite:///{tmp_path/'z.db'}", secret="x" * 40, https=False)
    with a.state.Session() as db:
        db.add(Utente(username="admin", password_hash=hash_password(PASSWORD), is_admin=True))
        db.commit()
    c = accedi(a)
    html = c.get("/zone").text
    assert "<strong>377</strong> comuni" in html and "<strong>211</strong> in CA-OR" in html
    assert "<strong>166</strong> in SS-NU" in html
    olbia = c.get("/zone?q=olbia").text
    assert "Olbia" in olbia and '<option value="SS-NU" selected>' in olbia
    assert "Tortol" in c.get("/zone?q=tortoli").text            # accenti e maiuscole ininfluenti
    # al riavvio l'elenco non viene duplicato né ricaricato sopra le modifiche
    b = create_app(db_url=f"sqlite:///{tmp_path/'z.db'}", secret="x" * 40, https=False)
    assert "<strong>377</strong> comuni" in accedi(b).get("/zone").text


def test_lettura_elenco():
    from app.zone import ErroreElenco, interpreta_elenco
    voci = interpreta_elenco("\ufeffcomune;provincia;riferimento\r\nTortolì;Nuoro;ss nu\r\n;;\r\n".encode("utf-8"))
    assert voci == [dict(nome="Tortolì", nome_norm="tortoli", tariffa="SS-NU", provincia="Nuoro")]
    # colonne alternative, nessuna provincia, separatore virgola, Windows-1252, duplicati (vale l'ultimo)
    voci = interpreta_elenco("Comune,Zona\nTortol\xec,CA-OR\ntortoli,SS_NU\n".encode("cp1252"))
    assert len(voci) == 1 and voci[0]["tariffa"] == "SS-NU" and voci[0]["provincia"] == ""
    for sbagliato in (b"comune,provincia\nX,Y\n", b"comune,riferimento\nX,AB-CD\n",
                      b"comune,riferimento\n,CA-OR\n", b"comune,riferimento\n"):
        with pytest.raises(ErroreElenco):
            interpreta_elenco(sbagliato)


def test_zona_assegna_la_tariffa_in_automatico(app):
    c = accedi(app)
    carica(c, CON_AREE)
    assert "730,00" in pagina_mese(c)                       # nessuna zona: predefinita CA-OR (280)
    html = c.get("/mesi/1").text
    assert "1 trasferte sono in città senza zona" in html
    importa_zone(c)                                          # Fonni = SS-NU (330)
    html = pagina_mese(c)
    riep = righe_tabella(html, "riepilogo")
    assert riep["Rossi Mario"][6:] == ["270,00", "330,00", "600,00"]
    assert "trasferte sono in città senza zona" not in html and "zona</span>" in html
    # coerente anche nei gruppi e nell'anno
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    assert righe_tabella(pagina_mese(c), "gruppi")["Team A"][7:] == ["270,00", "330,00", "600,00"]
    anno = righe_tabella(c.get("/anni/2026").text, "collaboratori-anno")
    assert anno["Rossi Mario"][6:] == ["270,00", "330,00", "600,00"]


def test_scelta_manuale_ha_la_precedenza_sulla_zona(app):
    c = accedi(app)
    carica(c, CON_AREE)
    importa_zone(c)
    form = {"csrf": token(c, "/mesi/1"), "collaboratore": "Rossi Mario", "data": "2026-10-05",
            "citta": "Fonni", "tariffa": "CA-OR"}
    c.post("/mesi/1/trasferta", data=form)                   # diversa dalla zona: scelta manuale
    html = pagina_mese(c)
    assert righe_tabella(html, "riepilogo")["Rossi Mario"][6:] == ["270,00", "280,00", "550,00"]
    assert 'class="manuale"' in html and "manuale</span>" in html
    # cambiare la zona del comune non tocca la scelta manuale
    cid = int(re.search(r'/zone/(\d+)/tariffa', c.get("/zone?q=fonni").text).group(1))
    c.post(f"/zone/{cid}/tariffa", data={"csrf": token(c, "/zone"), "tariffa": "CA-OR"})
    assert righe_tabella(pagina_mese(c), "riepilogo")["Rossi Mario"][6:] == ["270,00", "280,00", "550,00"]
    # scegliere di nuovo la tariffa automatica toglie la scelta manuale
    c.post(f"/zone/{cid}/tariffa", data={"csrf": token(c, "/zone"), "tariffa": "SS-NU"})
    form["tariffa"] = "SS-NU"
    c.post("/mesi/1/trasferta", data=form)
    html = pagina_mese(c)
    assert 'class="manuale"' not in html
    assert righe_tabella(html, "riepilogo")["Rossi Mario"][6:] == ["270,00", "330,00", "600,00"]


def test_modifica_dell_elenco(app):
    c = accedi(app)
    carica(c, CON_AREE)
    importa_zone(c)
    t = token(c, "/zone")
    cid = int(re.search(r'/zone/(\d+)/tariffa', c.get("/zone?q=fonni").text).group(1))
    assert c.post(f"/zone/{cid}/tariffa", data={"csrf": t, "tariffa": "XX"}).status_code == 400
    c.post(f"/zone/{cid}/tariffa", data={"csrf": t, "tariffa": "CA-OR"})
    assert "330,00" not in righe_tabella(pagina_mese(c), "riepilogo")["Rossi Mario"][6:]
    c.post(f"/zone/{cid}/elimina", data={"csrf": t})          # senza zona: torna alla predefinita
    assert "trasferte sono in città senza zona" in c.get("/mesi/1").text
    # aggiunta manuale e aggiornamento di uno esistente
    c.post("/zone/nuovo", data={"csrf": t, "nome": "  Fonni ", "provincia": "Nuoro", "tariffa": "ss-nu"})
    assert righe_tabella(pagina_mese(c), "riepilogo")["Rossi Mario"][6:] == ["270,00", "330,00", "600,00"]
    c.post("/zone/nuovo", data={"csrf": t, "nome": "FONNI", "tariffa": "CA-OR"})
    assert c.get("/zone?q=fonni").text.count('<td>Fonni</td>') == 1        # nessun duplicato
    assert c.post("/zone/nuovo", data={"csrf": t, "nome": "X", "tariffa": "ZZ"}).status_code == 400
    c.post("/zone/nuovo", data={"csrf": t, "nome": "   ", "tariffa": "CA-OR"})
    assert 'class="msg errore"' in c.get("/zone").text
    assert c.post("/zone/9999/elimina", data={"csrf": t}).status_code == 404


def test_citta_senza_zona_e_assegnazione(app):
    c = accedi(app)
    carica(c, csv(r("2026-10-05", "Rossi Mario", "Cagliari", "09:00", "17:00"),
                  r("2026-10-06", "Rossi Mario", "Altrove", "08:00", "16:00"),
                  r("2026-10-07", "Rossi Mario", "Altrove", "08:00", "16:00")))
    html = c.get("/zone").text
    sez = re.search(r'id="non-riconosciute".*?</section>', html, re.S).group(0)
    assert "Altrove" in sez and "Cagliari" not in sez          # la sede non è una trasferta
    assert righe_tabella(pagina_mese(c), "riepilogo")["Rossi Mario"][7] == "560,00"   # 2 x 280
    c.post("/zone/nuovo", data={"csrf": token(c, "/zone"), "nome": "Altrove", "tariffa": "SS-NU"})
    assert "non-riconosciute" not in c.get("/zone").text
    assert righe_tabella(pagina_mese(c), "riepilogo")["Rossi Mario"][7] == "660,00"   # 2 x 330


def test_importazione_elenco_unisci_o_sostituisci(app):
    c = accedi(app)
    importa_zone(c)
    assert "3 comuni" in c.get("/zone").text
    importa_zone(c, "comune,riferimento\nGiba,CA-OR\nOlbia,CA-OR\n".encode())     # aggiunge/aggiorna
    html = c.get("/zone").text
    assert "<strong>4</strong> comuni" in html
    assert '<option value="CA-OR" selected>' in c.get("/zone?q=olbia").text
    importa_zone(c, "comune,riferimento\nGiba,SS-NU\n".encode(), sostituisci="on")
    html = c.get("/zone").text
    assert "<strong>1</strong> comuni" in html and "sostituito" in html
    # file non valido: nulla cambia
    importa_zone(c, b"comune,riferimento\nX,AB-CD\n")
    assert "non valida" in c.get("/zone").text
    assert "<strong>1</strong> comuni" in c.get("/zone").text
    importa_zone(c, b"x", nome="zone.csv")
    assert 'class="msg errore"' in c.get("/zone").text


def test_esporta_elenco_zone(app):
    c = accedi(app)
    importa_zone(c, "comune,provincia,riferimento\n=EVIL(),Nuoro,SS-NU\nFonni,Nuoro,SS-NU\n".encode())
    x = c.get("/zone/esporta.csv")
    testo = x.content.decode("utf-8-sig")
    assert testo.splitlines()[0] == "comune;provincia;riferimento" and "Fonni;Nuoro;SS-NU" in testo
    assert "'=EVIL()" in testo                                  # niente formule dai dati caricati


def test_zone_solo_amministratori_e_utenti_semplici_non_le_vedono(app):
    adm = accedi(app)
    carica(adm, CON_AREE)
    importa_zone(adm)
    c = accedi(app, "mario")
    t = token(c, "/mesi")
    assert c.get("/zone").status_code == 403 and c.get("/zone/esporta.csv").status_code == 403
    assert c.post("/zone/importa", data={"csrf": t},
                  files={"file": ("c.csv", ELENCO, "text/csv")}).status_code == 403
    assert c.post("/zone/nuovo", data={"csrf": t, "nome": "X", "tariffa": "CA-OR"}).status_code == 403
    assert c.post("/zone/1/tariffa", data={"csrf": t, "tariffa": "CA-OR"}).status_code == 403
    assert c.post("/zone/1/elimina", data={"csrf": t}).status_code == 403
    html = pagina_mese(c)
    for x in ("Zone", "zona", "manuale", "predefinita", "SS-NU", "CA-OR", "Origine", "Tariffa", "€"):
        assert x not in html, x
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/mesi/1/esporta.xlsx").content))
    tutto = " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True)
                     for v in row if v is not None)
    assert "Origine" not in tutto and "Tariffa" not in tutto and "SS-NU" not in tutto
    # l'amministratore, invece, trova l'origine anche nell'Excel
    wb = openpyxl.load_workbook(io.BytesIO(adm.get("/mesi/1/esporta.xlsx").content))
    assert "Origine" in [x.value for x in wb["Dettaglio trasferte"][1]]


# ------------------------------------------------------------------- lavoratori
def test_menu_lavoratori_per_tutti(app):
    adm = accedi(app)
    carica(adm, ANNO)
    for c in (adm, accedi(app, "mario")):
        assert 'href="/lavoratori">Lavoratori</a>' in c.get("/mesi").text


def test_elenco_lavoratori(app):
    c = accedi(app)
    carica(c, ANNO)
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    elenco = righe_tabella(c.get("/lavoratori").text, "lista-lavoratori")
    # gruppi, mesi, ore, giorni lavorati, giorni trasferta, importo totale
    assert elenco["Rossi Mario"] == ["Team A", "2", "28,00", "4", "1", "730,00"]
    assert elenco["Bianchi Anna"] == ["", "2", "16,00", "2", "1", "460,00"]
    assert list(righe_tabella(c.get("/lavoratori?q=BIANC").text, "lista-lavoratori")) == ["Bianchi Anna"]
    assert "Nessun lavoratore trovato" in c.get("/lavoratori?q=zzz").text
    # la somma degli importi coincide con il totale annuale
    anno = righe_tabella(c.get("/anni/2026").text, "mesi-anno")["Anno 2026"][6]
    assert anno == "1.190,00"
    assert c.get("/lavoratori?anno=2026").text.count("730,00") >= 1
    assert c.get("/lavoratori?anno=abc").status_code == 200          # filtro non valido: ignorato


def test_scheda_lavoratore_per_mese_e_anno(app):
    c = accedi(app)
    carica(c, ANNO)
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    html = c.get("/lavoratore", params={"nome": "Rossi Mario"}).text
    assert "2 mesi in 1 anno" in html and "Gruppi: Team A" in html
    totale = list(righe_tabella(html, "totale-lavoratore").items())[0]
    assert [totale[0]] + totale[1] == ["28,00", "28:00", "20,00", "8,00", "4", "1",
                                      "450,00", "280,00", "730,00"]
    anno = righe_tabella(html, "anno-2026")
    # ore, h:mm, in sede, trasferta, g. lavorati, g. trasferta, importo sede, trasferta, totale
    assert anno["Ottobre"] == ["20,00", "20:00", "12,00", "8,00", "3", "1", "270,00", "280,00", "550,00"]
    assert anno["Novembre"] == ["8,00", "8:00", "8,00", "0,00", "1", "0", "180,00", "0,00", "180,00"]
    assert anno["Totale 2026"] == ["28,00", "28:00", "20,00", "8,00", "4", "1", "450,00", "280,00", "730,00"]
    assert re.search(r'href="/mesi/\d+">Ottobre</a>', html) and 'href="/anni/2026"' in html


def test_scheda_lavoratore_piu_anni_e_nomi_particolari(app):
    nome = "D'Angelo È <b>"
    c = accedi(app)
    carica(c, csv(r("2025-12-01", nome, "Cagliari", "09:00", "17:00"),
                  r("2026-01-02", nome, "Cagliari", "09:00", "17:00"),
                  r("2026-01-03", nome, "Cagliari", "09:00", "13:00")))
    elenco = c.get("/lavoratori")
    assert "&lt;b&gt;" in elenco.text and "<b>" not in elenco.text           # niente HTML dal file
    assert elenco.text.count("/lavoratore?nome=D%27Angelo%20%C3%88%20%3Cb%3E") == 1
    html = c.get("/lavoratore", params={"nome": nome}).text
    assert html.index('id="anno-2026"') < html.index('id="anno-2025"')       # anno più recente prima
    a26, a25 = righe_tabella(html, "anno-2026"), righe_tabella(html, "anno-2025")
    assert a26["Gennaio"][0] == "12,00" and a25["Dicembre"][0] == "8,00"
    assert "2 mesi in 2 anni" in html
    # filtro per anno nell'elenco
    solo25 = righe_tabella(c.get("/lavoratori?anno=2025").text, "lista-lavoratori")
    assert list(solo25.values())[0][2] == "8,00"


def test_lavoratore_inesistente_e_accesso(app):
    c = accedi(app)
    carica(c, ANNO)
    for url in ("/lavoratore?nome=Nessuno", "/lavoratore", "/lavoratore?nome=",
                "/lavoratore/esporta.xlsx?nome=Nessuno"):
        assert c.get(url).status_code == 404, url
    anonimo = client(app)
    for url in ("/lavoratori", "/lavoratore?nome=Rossi%20Mario", "/lavoratore/esporta.xlsx?nome=Rossi%20Mario"):
        r_ = anonimo.get(url)
        assert r_.status_code == 303 and r_.headers["location"] == "/login", url


def test_lavoratori_utente_semplice_senza_importi(app):
    adm = accedi(app)
    carica(adm, ANNO)
    c = accedi(app, "mario")
    for url in ("/lavoratori", "/lavoratore?nome=Rossi%20Mario"):
        html = c.get(url).text
        for x in ("€", "Importo", "730,00", "550,00", "450,00", "280,00", "180,00", "460,00"):
            assert x not in html, (url, x)
    elenco = righe_tabella(c.get("/lavoratori").text, "lista-lavoratori")
    assert elenco["Rossi Mario"] == ["", "2", "28,00", "4", "1"]
    anno = righe_tabella(c.get("/lavoratore", params={"nome": "Rossi Mario"}).text, "anno-2026")
    assert anno["Ottobre"] == ["20,00", "20:00", "12,00", "8,00", "3", "1"]
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/lavoratore/esporta.xlsx", params={"nome": "Rossi Mario"}).content))
    tutto = " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True)
                     for v in row if v is not None)
    assert "Importo" not in tutto and "Ottobre" in tutto


def test_esporta_lavoratore(app):
    c = accedi(app)
    carica(c, ANNO)
    x = c.get("/lavoratore/esporta.xlsx", params={"nome": "Rossi Mario"})
    assert x.status_code == 200 and "Riepilogo_rossi_mario.xlsx" in x.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Per mese", "Per anno"]
    intest = [c_.value for c_ in wb["Per mese"][1]]
    mesi = {row[1]: dict(zip(intest, row)) for row in wb["Per mese"].iter_rows(min_row=2, values_only=True)}
    assert mesi["Ottobre"]["Ore lavorate"] == 20 and mesi["Ottobre"]["Importo totale"] == 550
    assert mesi["Novembre"]["Giorni lavorati"] == 1
    intest = [c_.value for c_ in wb["Per anno"][1]]
    anni = {row[0]: dict(zip(intest, row)) for row in wb["Per anno"].iter_rows(min_row=2, values_only=True)}
    assert anni[2026]["Importo totale"] == 730 and anni["Totale"]["Ore lavorate"] == 28
    assert wb["Per mese"]["J2"].number_format == "#,##0.00" or wb["Per mese"]["K2"].number_format == "#,##0.00"


# ------------------------------------------------------- «Formazione ricevuta»
INTEST_ATT = "Data;Collaboratore;Città;Area;Unità di Misura;Tipologia;Tipologia Attività;Dalle;Alle\n"


def csv_att(*righe):
    return (INTEST_ATT + "\n".join(";".join(x) for x in righe) + "\n").encode("utf-8-sig")


def ra_(data, coll, citta, dalle, alle, attivita, tipo="Dettaglio Appuntamento"):
    return (data, coll, citta, "Area", "Ore", tipo, attivita, dalle, alle)


FORMAZIONE = csv_att(
    ra_("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00", "Formazione"),                   # conta
    ra_("2026-10-02", "Rossi Mario", "Cagliari", "09:00", "13:00", "Formazione Ricevuta"),          # no
    ra_("2026-10-03", "Rossi Mario", "Cagliari", "09:00", "17:00", " formazione ricevuta "),        # no
    ra_("2026-10-05", "Rossi Mario", "Fonni", "08:00", "16:00", "FORMAZIONE RICEVUTA"),             # no
    ra_("2026-10-06", "Rossi Mario", "Fonni", "08:00", "16:00", "Assistenza"),                      # conta
    ra_("2026-10-01", "Bianchi Anna", "Cagliari", "09:00", "17:00", "Formazione Ricevuta"),         # no
    ra_("2026-10-07", "Bianchi Anna", "Santarcangelo di Romagna", "08:00", "16:00",
        "Formazione Ricevuta"),                                                                      # no
)


def test_formazione_ricevuta_non_conta_ne_ore_ne_importi(app):
    c = accedi(app)
    carica(c, FORMAZIONE)
    html = pagina_mese(c)
    riep = righe_tabella(html, "riepilogo")
    # Rossi: 8 h in sede (1 ott) + 8 h a Fonni (6 ott); 2 giorni lavorati, 1 di trasferta
    assert riep["Rossi Mario"] == ["16,00", "16:00", "8,00", "8,00", "2", "1",
                                   "180,00", "280,00", "460,00"]
    assert "Bianchi Anna" not in riep                      # solo righe di formazione ricevuta
    assert riep["Totale (1)"][0] == "16,00" and riep["Totale (1)"][-1] == "460,00"
    # l'unica trasferta è quella del 6 ottobre; il 5 (solo formazione) non è una trasferta
    det = re.search(r'id="trasferte".*?</section>', html, re.S).group(0)
    assert "06/10/2026" in det and "05/10/2026" not in det and "Santarcangelo" not in det
    # nota trasparente sulle righe escluse: 5 righe (4 + 8 + 8 + 8 + 8 ore)
    assert "Non contate: 5 righe di «Formazione ricevuta» (36,00 ore)" in html


def test_formazione_ricevuta_in_tutte_le_viste(app):
    c = accedi(app)
    carica(c, FORMAZIONE)
    crea_gruppo(c, "Team A", ["Rossi Mario", "Bianchi Anna"])
    g = righe_tabella(pagina_mese(c), "gruppi")
    assert g["Team A"][:7] == ["1", "16,00", "16:00", "8,00", "8,00", "2", "1"]
    assert g["Team A"][7:] == ["180,00", "280,00", "460,00"]
    mesi = righe_tabella(c.get("/anni/2026").text, "mesi-anno")
    assert mesi["Ottobre"] == ["1", "16,00", "2", "1", "180,00", "280,00", "460,00"]
    assert "Bianchi Anna" not in c.get("/lavoratori").text               # nessuna ora contata
    html = c.get("/lavoratore", params={"nome": "Rossi Mario"}).text
    assert righe_tabella(html, "anno-2026")["Ottobre"][0] == "16,00"
    # una città presente solo in righe di formazione ricevuta non richiede una zona
    zone = c.get("/zone").text
    assert "Fonni" in zone and "Santarcangelo" not in zone
    # l'Excel mensile coincide con la pagina
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/mesi/1/esporta.xlsx").content))
    righe_x = {row[0]: row for row in wb["Riepilogo"].iter_rows(min_row=2, values_only=True)}
    assert righe_x["Rossi Mario"][1] == 16 and "Bianchi Anna" not in righe_x


def test_formazione_ricevuta_utente_semplice(app):
    adm = accedi(app)
    carica(adm, FORMAZIONE)
    c = accedi(app, "mario")
    html = pagina_mese(c)
    assert righe_tabella(html, "riepilogo")["Rossi Mario"] == ["16,00", "16:00", "8,00", "8,00", "2", "1"]
    assert "Non contate: 5 righe" in html                    # solo ore: nessun importo
    for x in ("€", "Importo", "460,00", "280,00"):
        assert x not in html, x


def test_formazione_non_ricevuta_e_file_senza_colonna(app):
    c = accedi(app)
    # «Formazione» (erogata) conta; un file senza la colonna Tipologia Attività non cambia
    carica(c, csv_att(ra_("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00", "Formazione"),
                      ra_("2026-10-02", "Rossi Mario", "Cagliari", "09:00", "17:00", "Formazione Ricevuta ")))
    assert righe_tabella(pagina_mese(c), "riepilogo")["Rossi Mario"][0] == "8,00"
    c2 = accedi(app)
    carica(c2, OTTOBRE, nome="o.csv", sostituisci="on")
    html = pagina_mese(c2)
    assert "730,00" in html and "Non contate" not in html


def test_database_senza_colonna_tipologia_attivita(tmp_path):
    """Un database creato prima di questa funzione viene aggiornato da solo all'avvio."""
    import sqlite3
    from sqlalchemy import inspect
    from app.db import crea_session_factory
    if tuple(map(int, sqlite3.sqlite_version.split("."))) < (3, 35):
        pytest.skip("SQLite troppo vecchio per simulare il vecchio schema")
    url = f"sqlite:///{tmp_path/'vecchio.db'}"
    eng = crea_session_factory(url, seed_zone=False).kw["bind"]
    with eng.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE righe DROP COLUMN tipologia_attivita")
        conn.exec_driver_sql("DROP TABLE alembic_version")         # database «di prima delle migrazioni»
    assert "tipologia_attivita" not in {c["name"] for c in inspect(eng).get_columns("righe")}
    eng.dispose()
    eng2 = crea_session_factory(url, seed_zone=False).kw["bind"]          # riapertura = migrazione
    assert "tipologia_attivita" in {c["name"] for c in inspect(eng2).get_columns("righe")}


# ------------------------------------------------- costo dipendenti (PDF, solo admin)
def pdf_costi(dipendenti, mese=7, anno=2026, ditta=("403", "NT TEST SRL"), periodo_a=None):
    """PDF sintetico che imita il tabulato: etichette e cifre sono blocchi di testo separati.

    dipendenti: [dict(codice, nome, dare, avere=None, pagine=1, senza_g=False)]
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)

    def intestazione(d):
        c.setFont("Helvetica", 9)
        for x, t in ((40, "Ditta"), (80, ditta[0]), (130, ditta[1]), (380, "Mese da"),
                     (440, f"{mese}/{anno}"), (490, "a"), (505, periodo_a or f"{mese}/{anno}")):
            c.drawString(x, 800, t)
        for x, t in ((40, "Dipendente"), (120, d["codice"]), (170, d["nome"])):
            c.drawString(x, 785, t)

    for d in dipendenti:
        for pagina in range(d.get("pagine", 1)):
            intestazione(d)
            ultima = pagina == d.get("pagine", 1) - 1
            if pagina == 0:         # righe di dettaglio con altre cifre: NON devono essere salvate
                for y, (etichetta, cifra) in zip((700, 680, 660), (("A01 COMPETENZE C/DITTA", "2.501,39"),
                                                                    ("A37 RETRIBUZIONI NETTE", "2.095,00"),
                                                                    ("C01 CONTRIBUTI INPS C/DITTA", "509,64"))):
                    c.drawString(40, y, etichetta)
                    c.drawString(300, y, cifra)
            if ultima and not d.get("senza_g"):
                c.drawString(40, 100, "G")
                c.drawString(60, 100, "TOTALI GENERALI")
                c.drawString(300, 100, d["dare"])
                c.drawString(400, 100, d.get("avere") or d["dare"])
            c.showPage()
    if not dipendenti:
        c.rect(50, 50, 100, 100)
        c.showPage()
    c.save()
    return buf.getvalue()


DIP = [dict(codice="117", nome="ROSSI MARIO", dare="3.027,04"),
       dict(codice="1779", nome="BIANCHI ANNA", dare="2.640,75"),
       dict(codice="1743", nome="VERDI LUCA", dare="750,00")]


def carica_pdf(c, contenuto, nome="costi.pdf", **extra):
    return c.post("/costi/carica", data={"csrf": token(c, "/costi"), **extra},
                  files={"file": (nome, contenuto, "application/pdf")})


def test_lettura_righe_del_tabulato():
    from app.costi import ErroreCosti, a_centesimi, interpreta_righe
    assert a_centesimi("3.027,04") == 302704 and a_centesimi("750,00") == 75000
    assert a_centesimi("12,34", negativo=True) == -1234 and a_centesimi("1.234.567,89") == 123456789
    righe = [["Ditta 403 NT TEST SRL Mese da 7/2026 a 7/2026", "Dipendente 117 ROSSI MARIO",
              "A01 COMPETENZE C/DITTA 2.501,39", "G TOTALI GENERALI 3.027,04 3.027,04"],
             ["Dipendente 5 BIANCHI ANNA", "G TOTALI GENERALI 12,34- 12,34-"]]
    r = interpreta_righe(righe)
    assert (r["anno"], r["mese"], r["ditta_codice"], r["ditta_nome"]) == (2026, 7, "403", "NT TEST SRL")
    assert [(v["codice"], v["nome"], v["totale_cent"]) for v in r["voci"]] == [
        ("5", "BIANCHI ANNA", -1234), ("117", "ROSSI MARIO", 302704)]       # ordinati per nome
    base = "Ditta 403 NT TEST SRL Mese da 7/2026 a 7/2026"
    problemi = {
        "manca la riga G": [[base, "Dipendente 1 A B"]],
        "sono diversi": [[base, "Dipendente 1 A B", "G TOTALI GENERALI 1,00 2,00"]],
        "più volte": [[base, "Dipendente 1 A B", "G TOTALI GENERALI 1,00 1,00", "G TOTALI GENERALI 1,00 1,00"]],
        "nessuna cifra": [[base, "Dipendente 1 A B", "G TOTALI GENERALI"]],
        "prima di un dipendente": [[base, "G TOTALI GENERALI 1,00 1,00", "Dipendente 1 A B"]],
        "due nomi": [[base, "Dipendente 1 A B", "Dipendente 1 C D", "G TOTALI GENERALI 1,00 1,00"]],
        "più mesi": [[base, "Dipendente 1 A B", "G TOTALI GENERALI 1,00 1,00"],
                     ["Ditta 403 NT TEST SRL Mese da 8/2026 a 8/2026"]],
        "più ditte": [[base, "Dipendente 1 A B", "G TOTALI GENERALI 1,00 1,00"],
                      ["Ditta 404 ALTRA SRL Mese da 7/2026 a 7/2026"]],
        "un solo mese": [["Ditta 403 X Mese da 7/2026 a 8/2026", "Dipendente 1 A B", "G TOTALI GENERALI 1,00 1,00"]],
        "nessun dipendente": [[base]],
        "Non trovo il mese": [["Dipendente 1 A B", "G TOTALI GENERALI 1,00 1,00"]],
    }
    for atteso, pagine in problemi.items():
        with pytest.raises(ErroreCosti, match=atteso):
            interpreta_righe(pagine)


def test_carica_pdf_e_mostra_solo_il_totale(app):
    c = accedi(app)
    resp = carica_pdf(c, pdf_costi(DIP))
    assert resp.status_code == 303 and resp.headers["location"] == "/costi/1"
    html = c.get("/costi/1").text
    voci = righe_tabella(html, "costi-dipendenti")
    assert voci["117"][:2] == ["ROSSI MARIO", "3.027,04"] and voci["1779"][:2] == ["BIANCHI ANNA", "2.640,75"]
    assert voci["1743"][:2] == ["VERDI LUCA", "750,00"]
    assert "Luglio 2026" in html and "NT TEST SRL" in html and "Totale (3 dipendenti)" in html
    assert "6.417,79" in html                                    # 3.027,04 + 2.640,75 + 750,00
    # nessun'altra cifra del PDF è stata salvata o mostrata
    for altra in ("2.501,39", "2.095,00", "509,64"):
        assert altra not in html and altra not in c.get("/costi").text
    with app.state.Session() as db:
        for tabella in ("costi_mesi", "costi_dipendenti"):
            righe = db.connection().exec_driver_sql(f"SELECT * FROM {tabella}").fetchall()
            assert not any(str(x) in ("250139", "209500", "50964") for r_ in righe for x in r_)
        cent = db.connection().exec_driver_sql("SELECT totale_cent FROM costi_dipendenti ORDER BY nome").fetchall()
        assert [x[0] for x in cent] == [264075, 302704, 75000]
    assert "Caricato Luglio 2026 (NT TEST SRL): 3 dipendenti, totale € 6.417,79" in html


def test_dipendente_su_piu_pagine_e_importi_negativi(app):
    c = accedi(app)
    pdf = pdf_costi([dict(codice="9", nome="NERI SARA", dare="1.000,50", pagine=2),
                     dict(codice="10", nome="GIALLI PIA", dare="12,34-")])
    assert carica_pdf(c, pdf).headers["location"] == "/costi/1"
    voci = righe_tabella(c.get("/costi/1").text, "costi-dipendenti")
    assert voci["9"][:2] == ["NERI SARA", "1.000,50"] and voci["10"][:2] == ["GIALLI PIA", "-12,34"]


def test_pdf_non_validi(app):
    c = accedi(app)
    casi = [
        (b"non e un pdf", "Il file non è un PDF"),
        (pdf_costi([]), "non contiene testo"),                                    # nessun testo (scansione)
        (pdf_costi([dict(codice="1", nome="A B", dare="1,00", senza_g=True)]), "manca la riga G TOTALI GENERALI"),
        (pdf_costi([dict(codice="1", nome="A B", dare="1,00", avere="2,00")]), "sono diversi"),
        (pdf_costi(DIP, periodo_a="8/2026"), "un solo mese"),
    ]
    for contenuto, atteso in casi:
        carica_pdf(c, contenuto)
        assert atteso in c.get("/costi").text, atteso
    assert "Nessun mese caricato" in c.get("/costi").text            # nulla è stato salvato
    assert carica_pdf(c, b"").headers["location"] == "/costi"        # file vuoto
    # un PDF qualunque (testo non riconosciuto)
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    pg = canvas.Canvas(buf)
    pg.drawString(50, 700, "Fattura 123 totale 10,00")
    pg.save()
    carica_pdf(c, buf.getvalue())
    assert "Non ho trovato nessun dipendente" in c.get("/costi").text


def test_pdf_troppo_grande(app, monkeypatch):
    monkeypatch.setenv("RIEPILOGHI_MAX_PDF_MB", "0")
    c = accedi(app)
    carica_pdf(c, pdf_costi(DIP))
    assert "File troppo grande" in c.get("/costi").text


def test_mesi_di_costi_duplicati_e_sostituzione(app):
    c = accedi(app)
    carica_pdf(c, pdf_costi(DIP))
    carica_pdf(c, pdf_costi([dict(codice="117", nome="ROSSI MARIO", dare="1,00")]))   # stesso mese
    assert "è già presente" in c.get("/costi").text
    assert "ROSSI MARIO" in c.get("/costi/1").text and "VERDI LUCA" in c.get("/costi/1").text
    nuovo = carica_pdf(c, pdf_costi([dict(codice="117", nome="ROSSI MARIO", dare="1,00")]),
                       sostituisci="on").headers["location"]
    pagina = c.get(nuovo).text                                      # il mese è stato sostituito
    assert "ROSSI MARIO" in pagina and "VERDI LUCA" not in pagina and "BIANCHI ANNA" not in pagina
    with app.state.Session() as db:
        assert db.connection().exec_driver_sql("SELECT COUNT(*) FROM costi_mesi").scalar() == 1
        assert db.connection().exec_driver_sql("SELECT COUNT(*) FROM costi_dipendenti").scalar() == 1
    carica_pdf(c, pdf_costi(DIP, mese=8))                           # un altro mese convive
    elenco = c.get("/costi").text
    assert "Agosto 2026" in elenco and "Luglio 2026" in elenco
    assert elenco.index("Agosto 2026") < elenco.index("Luglio 2026")   # il più recente per primo


def test_costi_solo_amministratori(app):
    adm = accedi(app)
    carica_pdf(adm, pdf_costi(DIP))
    c = accedi(app, "mario")
    t = token(c, "/mesi")
    for url in ("/costi", "/costi/1", "/costi/1/esporta.xlsx", "/costi/1/esporta.csv"):
        assert c.get(url).status_code == 403, url
    assert c.post("/costi/carica", data={"csrf": t},
                  files={"file": ("c.pdf", pdf_costi(DIP), "application/pdf")}).status_code == 403
    assert c.post("/costi/1/elimina", data={"csrf": t}).status_code == 403
    for pagina in ("/mesi", "/lavoratori", "/gruppi"):
        assert 'href="/costi"' not in c.get(pagina).text
    assert 'href="/costi"' in adm.get("/mesi").text
    anonimo = client(app)
    assert anonimo.get("/costi").status_code == 303 and anonimo.get("/costi/1").status_code == 303
    assert adm.get("/costi/1").status_code == 200                  # nulla è stato toccato


def test_costi_csrf_e_id_inesistente(app):
    c = accedi(app)
    carica_pdf(c, pdf_costi(DIP))
    assert c.post("/costi/carica", data={}, files={"file": ("c.pdf", pdf_costi(DIP), "application/pdf")}).status_code == 403
    assert c.post("/costi/1/elimina", data={"csrf": "falso"}).status_code == 403
    assert c.get("/costi/1").status_code == 200
    assert c.get("/costi/99").status_code == 404
    assert c.post("/costi/99/elimina", data={"csrf": token(c, "/costi")}).status_code == 404
    assert c.get("/costi/1/esporta.pdf").status_code == 404


def test_esporta_costi(app):
    c = accedi(app)
    carica_pdf(c, pdf_costi([dict(codice="1", nome="=EVIL()", dare="100,50"),
                             dict(codice="2", nome="ROSSI MARIO", dare="3.027,04")]))
    x = c.get("/costi/1/esporta.xlsx")
    assert "Costo_dipendenti_2026-07.xlsx" in x.headers["content-disposition"]
    ws = openpyxl.load_workbook(io.BytesIO(x.content))["Costo dipendenti"]
    righe_x = [row for row in ws.iter_rows(values_only=True)]
    assert righe_x[0] == ("Matricola", "Dipendente", "G TOTALI GENERALI")
    assert ("1", "'=EVIL()", 100.5) in righe_x and ("2", "ROSSI MARIO", 3027.04) in righe_x
    assert righe_x[-1] == (None, "Totale", 3127.54) or righe_x[-1] == ("", "Totale", 3127.54)
    assert ws["C2"].number_format == "#,##0.00"
    testo = c.get("/costi/1/esporta.csv").content.decode("utf-8-sig")
    assert testo.splitlines()[0] == "Matricola;Dipendente;G TOTALI GENERALI"
    assert "2;ROSSI MARIO;3027,04" in testo and "'=EVIL()" in testo


def test_elimina_costi(app):
    c = accedi(app)
    carica_pdf(c, pdf_costi(DIP))
    assert c.post("/costi/1/elimina", data={"csrf": token(c, "/costi/1")}).status_code == 303
    assert c.get("/costi/1").status_code == 404
    with app.state.Session() as db:
        assert db.connection().exec_driver_sql("SELECT COUNT(*) FROM costi_dipendenti").scalar() == 0


# -------------------------------------- costi abbinati ai lavoratori (ore e importi)
SIMI_LUGLIO = csv(
    r("2026-07-01", "Rossi Mario", "Cagliari", "09:00", "17:00"),
    r("2026-07-02", "Rossi Mario", "Cagliari", "09:00", "17:00"),
    r("2026-07-01", "Bianchi Anna", "Cagliari", "09:00", "17:00"),
    r("2026-07-01", "Neri Sara", "Cagliari", "09:00", "13:00"),
)


def prepara_costi(adm, simi=SIMI_LUGLIO):
    carica(adm, simi)
    carica_pdf(adm, pdf_costi(DIP))
    return adm


def test_abbinamento_per_nome():
    from app.costi import abbina, chiave_nome
    assert chiave_nome("RODA CHIARA") == chiave_nome("Chiara Roda") == chiave_nome(" chiara  RODA ")
    assert chiave_nome("D'Angelo Èva") == chiave_nome("eva d angelo")
    voci = [("1", "RODA CHIARA"), ("2", "ROSSI MARIO"), ("3", "BIANCHI ANNA"), ("4", "VERDI LUCA")]
    noti = ["Chiara Roda", "Rossi Mario", "Mario Rossi", "Bianchi Anna"]
    assert abbina(voci, noti, {}) == {"1": "Chiara Roda", "2": None, "3": "Bianchi Anna", "4": None}  # 2: ambiguo
    # il manuale ha la precedenza; vuoto = nessun abbinamento anche se quello automatico c'è
    assert abbina(voci, noti, {"2": "Mario Rossi", "3": ""}) == {
        "1": "Chiara Roda", "2": "Mario Rossi", "3": None, "4": None}


def test_confronto_costo_ore_importi(app):
    c = prepara_costi(accedi(app))
    html = c.get("/costi/1").text
    r_ = righe_tabella(html, "costi-dipendenti")
    # costo, lavoratore, ore, importo, costo orario, importo - costo
    assert r_["117"] == ["ROSSI MARIO", "3.027,04", "Rossi Mario", "16,00", "360,00", "189,19", "-2.667,04"]
    assert r_["1779"] == ["BIANCHI ANNA", "2.640,75", "Bianchi Anna", "8,00", "180,00", "330,09", "-2.460,75"]
    assert r_["1743"] == ["VERDI LUCA", "750,00", "–", "–", "–", "–", "–"]          # nessun lavoratore abbinato
    assert r_[""] == ["Totale (3 dipendenti)", "6.417,79", "2 abbinati", "24,00", "540,00", "236,16", "-5.127,79"]
    assert 'href="/lavoratore?nome=Rossi%20Mario"' in html and "manca il mese" not in html
    assert righe_tabella(html, "abbinamenti")["117"][:2] == ["ROSSI MARIO", "Rossi Mario automatico"]
    assert '<option value="Neri Sara"' in html and '<option value="__nessuno__"' in html


def test_costi_senza_il_mese_dei_lavoratori(app):
    c = accedi(app)
    carica(c, SIMI_LUGLIO)
    carica_pdf(c, pdf_costi(DIP, mese=8))                  # agosto: nessun mese SIMI
    html = c.get("/costi/1").text
    assert "manca il mese Agosto 2026" in html
    r_ = righe_tabella(html, "costi-dipendenti")
    assert r_["117"] == ["ROSSI MARIO", "3.027,04", "Rossi Mario", "–", "–", "–", "–"]   # abbinato, ma senza ore


def test_abbinamento_manuale(app):
    c = prepara_costi(accedi(app))
    t = token(c, "/costi/1")
    # VERDI LUCA -> Neri Sara (4 h, 90 €)
    assert c.post("/costi/1/abbina", data={"csrf": t, "codice": "1743", "collaboratore": "Neri Sara"}).status_code == 303
    html = c.get("/costi/1").text
    assert righe_tabella(html, "costi-dipendenti")["1743"] == ["VERDI LUCA", "750,00", "Neri Sara", "4,00", "90,00", "187,50", "-660,00"]
    assert "manuale" in html and "3 abbinati" in html
    # «Nessuno» blocca l'abbinamento automatico
    c.post("/costi/1/abbina", data={"csrf": t, "codice": "117", "collaboratore": "__nessuno__"})
    html = c.get("/costi/1").text
    assert righe_tabella(html, "costi-dipendenti")["117"][2:] == ["–", "–", "–", "–", "–"]
    assert "nessuno" in righe_tabella(html, "abbinamenti")["117"][1]
    # «Automatico» ripristina
    c.post("/costi/1/abbina", data={"csrf": t, "codice": "117", "collaboratore": "__auto__"})
    c.post("/costi/1/abbina", data={"csrf": t, "codice": "1743", "collaboratore": "__auto__"})
    r_ = righe_tabella(c.get("/costi/1").text, "costi-dipendenti")
    assert r_["117"][2] == "Rossi Mario" and r_["1743"][2] == "–"
    # il manuale vale anche negli altri mesi della stessa matricola
    c.post("/costi/1/abbina", data={"csrf": t, "codice": "1743", "collaboratore": "Neri Sara"})
    carica_pdf(c, pdf_costi(DIP, mese=8))
    assert righe_tabella(c.get("/costi/2").text, "costi-dipendenti")["1743"][2] == "Neri Sara"


def test_abbinamento_ordine_diverso_e_validazioni(app):
    c = accedi(app)
    carica(c, csv(r("2026-07-01", "Chiara Roda", "Cagliari", "09:00", "17:00")))
    carica_pdf(c, pdf_costi([dict(codice="968", nome="RODA CHIARA", dare="1.600,00")]))
    assert righe_tabella(c.get("/costi/1").text, "costi-dipendenti")["968"][2:] == ["Chiara Roda", "8,00", "180,00", "200,00", "-1.420,00"]
    t = token(c, "/costi/1")
    assert c.post("/costi/1/abbina", data={"csrf": t, "codice": "999", "collaboratore": "Chiara Roda"}).status_code == 400
    assert c.post("/costi/1/abbina", data={"csrf": t, "codice": "968", "collaboratore": "Sconosciuto"}).status_code == 400
    assert c.post("/costi/1/abbina", data={"codice": "968", "collaboratore": "Chiara Roda"}).status_code == 403
    assert c.post("/costi/9/abbina", data={"csrf": t, "codice": "968", "collaboratore": "Chiara Roda"}).status_code == 404


def test_costo_nella_scheda_del_lavoratore(app):
    adm = prepara_costi(accedi(app))
    carica_pdf(adm, pdf_costi(DIP, mese=8))               # agosto: costo ma nessuna ora SIMI
    html = adm.get("/lavoratore", params={"nome": "Rossi Mario"}).text
    costo = righe_tabella(html, "costo-lavoratore")
    assert costo["Agosto 2026"] == ["3.027,04", "–", "–", "–", "–"]
    assert costo["Luglio 2026"] == ["3.027,04", "16,00", "189,19", "360,00", "-2.667,04"]
    assert html.index("Agosto 2026") < html.index("Luglio 2026")                # più recente per primo
    # un lavoratore senza costo abbinato non ha la sezione
    assert "costo-lavoratore" not in adm.get("/lavoratore", params={"nome": "Neri Sara"}).text
    # gli utenti semplici non vedono né il costo né il collegamento
    c = accedi(app, "mario")
    for url in (("/lavoratore", {"nome": "Rossi Mario"}), ("/lavoratori", {}), ("/mesi", {})):
        h = c.get(url[0], params=url[1]).text
        for x in ("Costo del lavoro", "3.027,04", "189,19", "costo-lavoratore", "G TOTALI"):
            assert x not in h, (url, x)


def test_esporta_costi_con_confronto(app):
    c = prepara_costi(accedi(app))
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/costi/1/esporta.xlsx").content))
    assert wb.sheetnames == ["Costo dipendenti", "Confronto con ore"]
    intest = [x.value for x in wb["Confronto con ore"][1]]
    righe_x = {row[0]: dict(zip(intest, row)) for row in wb["Confronto con ore"].iter_rows(min_row=2, values_only=True)}
    assert righe_x["117"]["Lavoratore"] == "Rossi Mario" and righe_x["117"]["Ore lavorate"] == 16
    assert righe_x["117"]["Costo orario"] == 189.19 and righe_x["117"]["Importo - costo"] == -2667.04
    assert righe_x["1743"]["Lavoratore"] in ("", None) and righe_x["1743"]["Ore lavorate"] in (None, "")


# ------------------------------------------------------------------ logo aziendale
def immagine(formato="PNG", dim=(1200, 400), colore=(200, 30, 30, 255), **salva):
    from PIL import Image
    buf = io.BytesIO()
    img = Image.new("RGBA" if formato != "JPEG" else "RGB", dim, colore if formato != "JPEG" else colore[:3])
    img.save(buf, formato, **salva)
    return buf.getvalue()


def carica_logo(c, contenuto, nome="logo.png", tipo="image/png", csrf=True):
    dati = {"csrf": token(c, "/impostazioni")} if csrf else {}
    return c.post("/impostazioni/logo", data=dati, files={"file": (nome, contenuto, tipo)})


def test_senza_logo(app):
    c = accedi(app)
    assert c.get("/logo").status_code == 404
    assert 'class="logo-img"' not in c.get("/mesi").text and 'rel="icon"' not in c.get("/mesi").text
    assert "logo-login" not in client(app).get("/login").text
    assert "Nessun logo caricato" in c.get("/impostazioni").text


def test_carica_logo_e_viene_mostrato_ovunque(app):
    from PIL import Image
    c = accedi(app)
    assert carica_logo(c, immagine()).status_code == 303
    r_ = c.get("/logo")
    assert r_.status_code == 200 and r_.headers["content-type"] == "image/png"
    assert r_.content.startswith(b"\x89PNG") and "max-age" in r_.headers["cache-control"]
    img = Image.open(io.BytesIO(r_.content))
    assert img.format == "PNG" and img.size[0] <= 800 and img.size[1] <= 300 and img.size == (800, 267)
    pagina = c.get("/mesi").text
    versione = re.search(r'src="/logo\?v=(\d+)"', pagina)
    assert versione and 'rel="icon"' in pagina and "Logo aggiornato" in pagina
    assert c.get("/mesi").headers["cache-control"] == "no-store"             # le pagine restano non in cache
    assert "logo-login" in client(app).get("/login").text                    # visibile anche senza accesso
    assert client(app).get("/logo").status_code == 200
    assert 'class="logo-img"' in accedi(app, "mario").get("/mesi").text       # e agli utenti semplici
    assert "logo-anteprima" in c.get("/impostazioni").text
    # sostituzione: la versione cambia e non restano file temporanei
    time.sleep(0.01)
    carica_logo(c, immagine(dim=(100, 100)))
    assert re.search(r'src="/logo\?v=(\d+)"', c.get("/mesi").text).group(1) != versione.group(1)
    assert Image.open(io.BytesIO(c.get("/logo").content)).size == (100, 100)
    assert not list((app.state.data_dir).glob("*.tmp"))


def test_logo_metadati_tolti_e_altri_formati(app):
    from PIL import Image, PngImagePlugin
    c = accedi(app)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Comment", "segreto-da-non-conservare")
    carica_logo(c, immagine(pnginfo=meta))
    assert b"segreto-da-non-conservare" not in c.get("/logo").content
    # JPEG (con EXIF) e WEBP diventano PNG
    from PIL import Image as _I
    exif = _I.Exif(); exif[270] = "descrizione-segreta"
    carica_logo(c, immagine("JPEG", exif=exif), "logo.jpg", "image/jpeg")
    assert c.get("/logo").content.startswith(b"\x89PNG") and b"descrizione-segreta" not in c.get("/logo").content
    carica_logo(c, immagine("WEBP"), "logo.webp", "image/webp")
    assert Image.open(io.BytesIO(c.get("/logo").content)).format == "PNG"


def test_logo_non_validi(app):
    c = accedi(app)
    from PIL import Image
    animata = io.BytesIO()
    Image.new("RGBA", (20, 20), (255, 0, 0, 255)).save(
        animata, "PNG", save_all=True, append_images=[Image.new("RGBA", (20, 20), (0, 255, 0, 255))])
    casi = [
        (b"", "Seleziona un'immagine"),
        (b"non e un'immagine", "non è un'immagine valida"),
        (immagine("PNG")[:60], "non è un'immagine valida"),                      # PNG troncato
        (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "non è un'immagine valida"),
        (immagine("GIF", dim=(10, 10)), "Formato non supportato"),
        (immagine("PNG", dim=(5000, 5000)), "troppi pixel"),
        (animata.getvalue(), "animate"),
        (immagine("PNG") + b"0" * (3 * 1024 * 1024), "troppo grande"),
    ]
    import html as _html
    for contenuto, atteso in casi:
        carica_logo(c, contenuto)
        assert atteso in _html.unescape(c.get("/impostazioni").text), atteso      # Jinja scrive «'» come &#39;
    assert c.get("/logo").status_code == 404                                       # nessuno è stato salvato
    # modulo senza file: pagina di errore leggibile, non JSON
    r_ = c.post("/impostazioni/logo", data={"csrf": token(c, "/impostazioni")})
    assert r_.status_code == 400 and "Richiesta non valida" in r_.text and r_.headers["content-type"].startswith("text/html")


def test_logo_permessi_csrf_e_rimozione(app):
    adm = accedi(app)
    carica_logo(adm, immagine())
    c = accedi(app, "mario")
    t = token(c, "/mesi")
    assert c.post("/impostazioni/logo", data={"csrf": t},
                  files={"file": ("l.png", immagine(), "image/png")}).status_code == 403
    assert c.post("/impostazioni/logo/elimina", data={"csrf": t}).status_code == 403
    assert carica_logo(adm, immagine(), csrf=False).status_code == 403
    assert adm.post("/impostazioni/logo/elimina", data={"csrf": "falso"}).status_code == 403
    assert adm.get("/logo").status_code == 200                                     # nulla è cambiato
    assert adm.post("/impostazioni/logo/elimina", data={"csrf": token(adm, "/impostazioni")}).status_code == 303
    assert adm.get("/logo").status_code == 404 and 'class="logo-img"' not in adm.get("/mesi").text
    assert adm.post("/impostazioni/logo/elimina", data={"csrf": token(adm, "/impostazioni")}).status_code == 303   # idempotente


# ------------------------------------------------ grafici e costo-ricavo annuale
def test_grafici_svg():
    import xml.etree.ElementTree as ET
    from app import grafici
    assert grafici.asse(0, 12345) == (0.0, 12500.0, [0.0, 2500.0, 5000.0, 7500.0, 10000.0, 12500.0])
    basso, alto, tacche = grafici.asse(-300, 1000)
    assert basso <= -300 and alto >= 1000 and 0 in tacche
    assert grafici.asse(0, 0)[1] == 1.0                                      # tutto a zero: scala valida
    et = ["Gen", "Feb", "Mar"]
    serie = [dict(nome="Importo", classe="g-importo", valori=[100.0, None, 50.0]),
             dict(nome="Costo", classe="g-costo", valori=[80.0, 60.0, -20.0])]
    svg = grafici.barre(et, serie, "Prova", " €")
    ET.fromstring(svg)                                                       # XML ben formato
    assert svg.count("<title>") == 1 + 5 and svg.count("</svg>") == 1        # titolo + 5 barre (la 2ª dell'importo manca)
    assert "style=" not in svg and "<script" not in svg
    assert "Feb – Costo: 60,00 €" in svg and "Gen – Importo: 100,00 €" in svg
    assert grafici.barre(et, [dict(nome="x", classe="g-importo", valori=[None] * 3)], "vuoto") == ""
    # il testo viene sempre escapato
    pericoloso = grafici.barre(["<b>"], [dict(nome="<script>x</script>", classe='a"b', valori=[1.0])], '"><script>')
    ET.fromstring(pericoloso)
    assert "<script>" not in pericoloso and "&lt;script&gt;" in pericoloso
    # le linee si interrompono dove manca il dato
    linee = grafici.linee(et + ["Apr"], [dict(nome="Costo", classe="g-costo", valori=[1.0, 2.0, None, 3.0])], "Linee")
    ET.fromstring(linee)
    assert linee.count("<polyline") == 1 and linee.count("<circle") == 3        # un tratto da 2 punti + punto isolato
    # i valori negativi stanno sotto lo zero
    zero_y = float(re.search(r'<line class="g-zero"[^>]* y1="([\d.]+)"', svg).group(1))
    neg = re.search(r'<rect class="g-barra g-costo" x="[\d.]+" y="([\d.]+)"[^>]*><title>Mar', svg)
    assert abs(float(neg.group(1)) - zero_y) < 0.2                          # parte dalla linea dello zero e scende


def test_calcoli_costo_ricavo():
    from app import redditivita as rd
    assert rd.metriche(100.0, 0.0, 50.0)["costo_ora"] is None and rd.metriche(100.0, 0.0, 50.0)["diff"] == -50.0
    m = rd.metriche(300.0, 12.0, 120.0)
    assert (m["costo_ora"], m["importo_ora"], m["diff"]) == (25.0, 10.0, -180.0)
    righe = [dict(mese=2, lavoratore="B", costo=100.0, ore=10.0, importo=50.0),
             dict(mese=1, lavoratore="A", costo=200.0, ore=20.0, importo=300.0),
             dict(mese=2, lavoratore="A", costo=200.0, ore=20.0, importo=300.0)]
    gruppi = {"G1": {"A"}, "G2": {"A", "B", "C"}, "Vuoto": {"Z"}}
    assert [x["mese"] for x in rd.per_mese(righe)] == [1, 2]                    # in ordine di calendario
    assert rd.per_mese(righe, {2: 7.0})[1]["non_confrontato"] == 7.0
    assert [x["lavoratore"] for x in rd.per_lavoratore(righe)] == ["A", "B"]
    assert [x["gruppo"] for x in rd.per_gruppo(righe, gruppi)] == ["G1", "G2"]  # il gruppo senza dati non compare
    assert rd.totale(righe)["lavoratori"] == 2 and rd.totale(righe)["costo"] == 500.0
    assert rd.scopo_valido("g:G1", righe, gruppi) == "g:G1" and rd.scopo_valido("l:A", righe, gruppi) == "l:A"
    assert rd.scopo_valido("l:Nessuno", righe, gruppi) == "" and rd.scopo_valido("x", righe, gruppi) == ""
    assert len(rd.filtra(righe, "l:A", gruppi)) == 2 and len(rd.filtra(righe, "g:G2", gruppi)) == 3
    s = rd.serie_mensili(rd.per_mese(righe), "costo")
    assert len(s) == 12 and s[0] == 200.0 and s[1] == 300.0 and s[2:] == [None] * 10


SIMI_AGOSTO = csv(
    r("2026-08-03", "Rossi Mario", "Cagliari", "09:00", "17:00"),
    r("2026-08-04", "Rossi Mario", "Cagliari", "09:00", "17:00"),
    r("2026-08-05", "Rossi Mario", "Cagliari", "09:00", "17:00"),
    r("2026-08-03", "Bianchi Anna", "Cagliari", "09:00", "17:00"),
)
DIP_AGOSTO = [dict(codice="117", nome="ROSSI MARIO", dare="3.100,00"),
              dict(codice="1779", nome="BIANCHI ANNA", dare="2.700,00"),
              dict(codice="1743", nome="VERDI LUCA", dare="800,00")]


def prepara_anno(adm):
    """Luglio e agosto 2026: ore (Mesi) e costi (PDF) per Rossi e Bianchi; Verdi non ha ore né abbinamento."""
    carica(adm, SIMI_LUGLIO)
    carica(adm, SIMI_AGOSTO)
    carica_pdf(adm, pdf_costi(DIP))
    carica_pdf(adm, pdf_costi(DIP_AGOSTO, mese=8))
    return adm


def test_costo_ricavo_annuale(app):
    c = prepara_anno(accedi(app))
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    crea_gruppo(c, "Team B", ["Rossi Mario", "Bianchi Anna", "Neri Sara"])
    html = c.get("/costi/anno/2026").text
    mesi = righe_tabella(html, "per-mese")
    # lavoratori, ore, importo, costo, costo orario, importo orario, importo − costo, costo non confrontato
    assert mesi["Luglio"] == ["2", "24,00", "540,00", "5.667,79", "236,16", "22,50", "-5.127,79", "750,00"]
    assert mesi["Agosto"] == ["2", "32,00", "720,00", "5.800,00", "181,25", "22,50", "-5.080,00", "800,00"]
    assert mesi["Anno 2026"] == ["2", "56,00", "1.260,00", "11.467,79", "204,78", "22,50", "-10.207,79", "1.550,00"]
    lav = righe_tabella(html, "per-lavoratore")
    assert lav["Rossi Mario"] == ["2", "40,00", "900,00", "6.127,04", "153,18", "22,50", "-5.227,04"]
    assert lav["Bianchi Anna"] == ["2", "16,00", "360,00", "5.340,75", "333,80", "22,50", "-4.980,75"]
    assert "Verdi Luca" not in lav and "Neri Sara" not in lav                       # senza abbinamento o senza costo
    gr = righe_tabella(html, "per-gruppo")
    assert gr["Team A"] == ["1", "2", "40,00", "900,00", "6.127,04", "153,18", "22,50", "-5.227,04"]
    assert gr["Team B"] == ["2", "2", "56,00", "1.260,00", "11.467,79", "204,78", "22,50", "-10.207,79"]
    # grafici: barre solo per i mesi con dati (2 mesi x 2 serie) e 4 punti nel grafico degli orari
    sez = re.search(r'id="grafici".*?</section>', html, re.S).group(0)
    assert sez.count("</svg>") == 2 and "Lug – Importo: 540,00 €" in sez and "Ago – Costo: 5.800,00 €" in sez
    assert len(re.findall(r"<rect[^>]*><title>", sez)) == 4 and sez.count('<circle class="g-punto') == 4
    assert "Lug – Costo orario: 236,16 €/h" in sez and "style=" not in sez and "<script" not in sez
    assert "copertura" not in html                                               # nessun avviso: tutto coperto


def test_costo_ricavo_per_gruppo_o_lavoratore(app):
    c = prepara_anno(accedi(app))
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    html = c.get("/costi/anno/2026", params={"scopo": "l:Rossi Mario"}).text
    mesi = righe_tabella(html, "per-mese")
    assert mesi["Luglio"] == ["1", "16,00", "360,00", "3.027,04", "189,19", "22,50", "-2.667,04"]   # senza «non confrontato»
    assert mesi["Agosto"] == ["1", "24,00", "540,00", "3.100,00", "129,17", "22,50", "-2.560,00"]
    assert list(righe_tabella(html, "per-lavoratore")) == ["Rossi Mario"]
    assert '<option value="l:Rossi Mario" selected>' in html and "Costo non confrontato" not in html
    assert righe_tabella(html, "per-gruppo")["Team A"][0] == "1"                   # i gruppi si vedono sempre
    gruppo = c.get("/costi/anno/2026", params={"scopo": "g:Team A"}).text
    assert righe_tabella(gruppo, "per-mese")["Anno 2026"][1:4] == ["40,00", "900,00", "6.127,04"]
    assert '<option value="g:Team A" selected>' in gruppo
    # scelta non valida: si torna a «tutti»
    for scopo in ("l:Nessuno", "g:Nessuno", "x", "g:" + "a" * 400):
        h = c.get("/costi/anno/2026", params={"scopo": scopo}).text
        assert righe_tabella(h, "per-mese")["Anno 2026"][0] == "2", scopo


def test_costo_ricavo_mesi_mancanti(app):
    c = prepara_anno(accedi(app))
    carica_pdf(c, pdf_costi(DIP, mese=9))                                # costi di settembre, ma nessun mese SIMI
    carica(c, csv(r("2026-10-01", "Rossi Mario", "Cagliari", "09:00", "17:00")))   # ottobre, ma nessun PDF
    html = c.get("/costi/anno/2026").text
    assert "manca il mese in" in html and "Settembre" in html and "manca il PDF dei costi: Ottobre" in html
    assert "Settembre" not in righe_tabella(html, "per-mese") and "Ottobre" not in righe_tabella(html, "per-mese")
    assert righe_tabella(html, "per-mese")["Anno 2026"][1] == "56,00"            # i totali non cambiano


def test_costo_ricavo_nessun_confronto_possibile(app):
    c = accedi(app)
    carica_pdf(c, pdf_costi(DIP))                                        # solo costi, nessuna ora
    html = c.get("/costi/anno/2026").text
    assert "Nessun confronto possibile" in html and 'id="grafici"' not in html and "manca il mese" in html


def test_costo_ricavo_permessi_e_collegamenti(app):
    adm = prepara_anno(accedi(app))
    assert adm.get("/costi/anno/1999").status_code == 404
    assert adm.get("/costi/anno/1999/esporta.xlsx").status_code == 404
    assert adm.get("/costi/anno/abc").status_code == 400
    assert 'href="/costi/anno/2026"' in adm.get("/costi").text and "Costo-ricavo 2026" in adm.get("/costi/1").text
    c = accedi(app, "mario")
    assert c.get("/costi/anno/2026").status_code == 403 and c.get("/costi/anno/2026/esporta.xlsx").status_code == 403
    anonimo = client(app)
    assert anonimo.get("/costi/anno/2026").status_code == 303
    assert anonimo.get("/costi/anno/2026/esporta.xlsx").status_code == 303


def test_costo_ricavo_nomi_pericolosi_escapati(app):
    adm = accedi(app)
    carica(adm, csv(r("2026-07-01", "<b>X</b> Mario", "Cagliari", "09:00", "17:00")))
    carica_pdf(adm, pdf_costi([dict(codice="5", nome="MARIO <B>X</B>", dare="100,00")]))
    crea_gruppo(adm, "<i>G</i>", ["<b>X</b> Mario"])
    html = adm.get("/costi/anno/2026").text
    assert "&lt;b&gt;X&lt;/b&gt; Mario" in html and "<b>X</b>" not in html and "<i>G</i>" not in html


def test_esporta_costo_ricavo(app):
    c = prepara_anno(accedi(app))
    crea_gruppo(c, "Team A", ["Rossi Mario"])
    x = c.get("/costi/anno/2026/esporta.xlsx")
    assert "Costo_ricavo_2026.xlsx" in x.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Per mese", "Per lavoratore", "Per gruppo"]
    ws = wb["Per mese"]
    intest = [h.value for h in ws[1]]
    righe_x = {row[0]: dict(zip(intest, row)) for row in ws.iter_rows(min_row=2, values_only=True)}
    assert righe_x["Luglio"]["Ore lavorate"] == 24 and righe_x["Luglio"]["Importo"] == 540
    assert righe_x["Luglio"]["Costo"] == 5667.79 and righe_x["Luglio"]["Costo orario"] == 236.16
    assert righe_x["Agosto"]["Importo - costo"] == -5080 and righe_x["Agosto"]["Costo non confrontato"] == 800
    lav = {row[0]: row for row in wb["Per lavoratore"].iter_rows(min_row=2, values_only=True)}
    assert lav["Rossi Mario"][1:] == (40, 900, 6127.04, 153.18, 22.5, -5227.04)
    assert wb["Per gruppo"]["A2"].value == "Team A"
    assert wb["Per mese"]["D2"].number_format == "#,##0.00"
