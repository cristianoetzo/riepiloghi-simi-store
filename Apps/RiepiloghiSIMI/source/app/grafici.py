"""Grafici SVG generati dal server.

Niente JavaScript né librerie: il sito non ammette script esterni o inline (CSP). I colori e i
tratti sono definiti nel foglio di stile tramite classi (nessun attributo style). Il testo che
finisce nell'SVG è sempre escapato.
"""
import math
from html import escape

COSTANTI = dict(m_sx=66, m_dx=14, m_su=40, m_giu=30)


def it(x: float, decimali: int = 2) -> str:
    return f"{x:,.{decimali}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def asse(minimo: float, massimo: float, n: int = 5):
    """Estremi e tacche «tonde» per l'asse verticale. Restituisce (basso, alto, [tacche])."""
    minimo, massimo = min(0.0, float(minimo)), max(0.0, float(massimo))
    if massimo - minimo < 1e-9:
        massimo = minimo + 1.0
    grezzo = (massimo - minimo) / n
    mag = 10 ** math.floor(math.log10(grezzo))
    passo = next(m * mag for m in (1, 2, 2.5, 5, 10) if grezzo <= m * mag + 1e-12)
    basso = math.floor(minimo / passo + 1e-9) * passo
    alto = math.ceil(massimo / passo - 1e-9) * passo
    k = int(round((alto - basso) / passo))
    return basso, alto, [round(basso + i * passo, 10) for i in range(k + 1)]


def _base(titolo: str, larghezza: int, altezza: int) -> list[str]:
    t = escape(titolo, quote=True)
    return [f'<svg class="grafico" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {larghezza} {altezza}" '
            f'role="img" aria-label="{t}"><title>{t}</title>']


def _griglia(parti, ticks, y, larghezza, c, unita):
    for t in ticks:
        yy = y(t)
        classe = "g-zero" if abs(t) < 1e-9 else "g-griglia"
        parti.append(f'<line class="{classe}" x1="{c["m_sx"]}" y1="{yy:.1f}" '
                     f'x2="{larghezza - c["m_dx"]}" y2="{yy:.1f}"/>')
        parti.append(f'<text class="g-asse" x="{c["m_sx"] - 6}" y="{yy + 4:.1f}" text-anchor="end">'
                     f'{escape(it(t, 0))}{escape(unita)}</text>')


def _legenda(parti, serie, c):
    x = c["m_sx"]
    for s in serie:
        parti.append(f'<rect class="g-barra {escape(s["classe"])}" x="{x}" y="10" width="11" height="11" rx="2"/>')
        parti.append(f'<text class="g-legenda" x="{x + 16}" y="20">{escape(s["nome"])}</text>')
        x += 24 + 7 * len(s["nome"])


def barre(etichette: list[str], serie: list[dict], titolo: str, unita: str = "",
          larghezza: int = 760, altezza: int = 300) -> str:
    """Barre raggruppate. serie = [{nome, classe, valori: [numero | None] * len(etichette)}].
    Restituisce una stringa vuota se non c'è nessun dato."""
    valori = [v for s in serie for v in s["valori"] if v is not None]
    if not valori:
        return ""
    c = COSTANTI
    basso, alto, ticks = asse(min(valori), max(valori))
    w, h = larghezza - c["m_sx"] - c["m_dx"], altezza - c["m_su"] - c["m_giu"]
    y = lambda v: c["m_su"] + h * (alto - v) / (alto - basso)
    parti = _base(titolo, larghezza, altezza)
    _griglia(parti, ticks, y, larghezza, c, unita)
    slot = w / len(etichette)
    largo = min(28.0, slot * 0.8 / len(serie))
    for i, et in enumerate(etichette):
        x0 = c["m_sx"] + i * slot + (slot - largo * len(serie)) / 2
        for k, s in enumerate(serie):
            v = s["valori"][i]
            if v is None or v == 0:
                continue
            cima, fondo = y(max(v, 0)), y(min(v, 0))
            parti.append(
                f'<rect class="g-barra {escape(s["classe"])}" x="{x0 + k * largo:.1f}" y="{cima:.1f}" '
                f'width="{largo - 2:.1f}" height="{max(fondo - cima, 0.5):.1f}">'
                f'<title>{escape(et)} – {escape(s["nome"])}: {escape(it(v))}{escape(unita)}</title></rect>')
        parti.append(f'<text class="g-etichetta" x="{c["m_sx"] + i * slot + slot / 2:.1f}" '
                     f'y="{altezza - 10}" text-anchor="middle">{escape(et)}</text>')
    _legenda(parti, serie, c)
    parti.append("</svg>")
    return "".join(parti)


def linee(etichette: list[str], serie: list[dict], titolo: str, unita: str = "",
          larghezza: int = 760, altezza: int = 280) -> str:
    """Linee con punti. Un valore None interrompe la linea. Stessa struttura di `barre`."""
    valori = [v for s in serie for v in s["valori"] if v is not None]
    if not valori:
        return ""
    c = COSTANTI
    basso, alto, ticks = asse(min(valori), max(valori))
    w, h = larghezza - c["m_sx"] - c["m_dx"], altezza - c["m_su"] - c["m_giu"]
    y = lambda v: c["m_su"] + h * (alto - v) / (alto - basso)
    slot = w / len(etichette)
    xc = lambda i: c["m_sx"] + i * slot + slot / 2
    parti = _base(titolo, larghezza, altezza)
    _griglia(parti, ticks, y, larghezza, c, unita)
    for i, et in enumerate(etichette):
        parti.append(f'<text class="g-etichetta" x="{xc(i):.1f}" y="{altezza - 10}" '
                     f'text-anchor="middle">{escape(et)}</text>')
    for s in serie:
        segmento = []
        tratti = []
        for i, v in enumerate(s["valori"]):
            if v is None:
                if segmento:
                    tratti.append(segmento)
                segmento = []
            else:
                segmento.append((xc(i), y(v)))
        if segmento:
            tratti.append(segmento)
        for t in tratti:
            if len(t) > 1:
                punti = " ".join(f"{px:.1f},{py:.1f}" for px, py in t)
                parti.append(f'<polyline class="g-linea {escape(s["classe"])}" points="{punti}"/>')
        for i, v in enumerate(s["valori"]):
            if v is not None:
                parti.append(
                    f'<circle class="g-punto {escape(s["classe"])}" cx="{xc(i):.1f}" cy="{y(v):.1f}" r="3.5">'
                    f'<title>{escape(etichette[i])} – {escape(s["nome"])}: {escape(it(v))}{escape(unita)}'
                    f'</title></circle>')
    _legenda(parti, serie, c)
    parti.append("</svg>")
    return "".join(parti)
