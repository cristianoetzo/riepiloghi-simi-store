"""Costo-ricavo: confronto tra costo del personale (PDF) e importi (ore × tariffe).

Funzioni pure: lavorano su righe già preparate, una per lavoratore e mese in cui esistono sia
il costo (G TOTALI GENERALI) sia le ore caricate. Ogni riga: {mese, lavoratore, costo, ore, importo}.
"""


def metriche(costo: float, ore: float, importo: float) -> dict:
    """Costo orario = costo ÷ ore; importo orario = importo ÷ ore; differenza = importo − costo."""
    return dict(costo=round(costo, 2), ore=round(ore, 2), importo=round(importo, 2),
                costo_ora=(costo / ore if ore else None),
                importo_ora=(importo / ore if ore else None),
                diff=round(importo - costo, 2))


def _somma(righe: list[dict]) -> dict:
    return metriche(sum(r["costo"] for r in righe), sum(r["ore"] for r in righe),
                    sum(r["importo"] for r in righe))


def scopo_valido(scopo: str, righe: list[dict], gruppi: dict) -> str:
    """Restituisce lo scopo se esiste («g:nome gruppo» o «l:nome lavoratore»), altrimenti ''."""
    tipo, _, nome = scopo.partition(":")
    if tipo == "g" and nome in gruppi:
        return scopo
    if tipo == "l" and any(r["lavoratore"] == nome for r in righe):
        return scopo
    return ""


def filtra(righe: list[dict], scopo: str, gruppi: dict) -> list[dict]:
    tipo, _, nome = scopo.partition(":")
    if tipo == "g":
        return [r for r in righe if r["lavoratore"] in gruppi.get(nome, set())]
    if tipo == "l":
        return [r for r in righe if r["lavoratore"] == nome]
    return list(righe)


def per_mese(righe: list[dict], non_confrontato: dict | None = None) -> list[dict]:
    """Un elemento per ogni mese con dati, in ordine di calendario."""
    out = []
    for mese in sorted({r["mese"] for r in righe}):
        sel = [r for r in righe if r["mese"] == mese]
        out.append(dict(mese=mese, lavoratori=len({r["lavoratore"] for r in sel}), **_somma(sel),
                        non_confrontato=round((non_confrontato or {}).get(mese, 0.0), 2)))
    return out


def per_lavoratore(righe: list[dict]) -> list[dict]:
    out = []
    for nome in sorted({r["lavoratore"] for r in righe}, key=str.casefold):
        sel = [r for r in righe if r["lavoratore"] == nome]
        out.append(dict(lavoratore=nome, mesi=len({r["mese"] for r in sel}), **_somma(sel)))
    return out


def per_gruppo(righe: list[dict], gruppi: dict) -> list[dict]:
    """Totali per gruppo (i gruppi con dati). Un lavoratore in più gruppi compare in ciascuno."""
    out = []
    for nome in sorted(gruppi, key=str.casefold):
        sel = [r for r in righe if r["lavoratore"] in gruppi[nome]]
        if sel:
            out.append(dict(gruppo=nome, lavoratori=len({r["lavoratore"] for r in sel}),
                            mesi=len({r["mese"] for r in sel}), **_somma(sel)))
    return out


def totale(righe: list[dict]) -> dict:
    return dict(lavoratori=len({r["lavoratore"] for r in righe}), **_somma(righe))


def serie_mensili(per_mese_: list[dict], chiave: str) -> list:
    """Valori per i 12 mesi (None dove non ci sono dati), per i grafici."""
    per = {m["mese"]: m[chiave] for m in per_mese_}
    return [per.get(i) for i in range(1, 13)]
