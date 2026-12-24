"""Ausgleich der Eigentümer-Abrechnungen einer WEG: Nachzahlungen und Guthaben je Eigentümer und Abrechnungsjahr mit
Zahlungseingang bzw. Auszahlung – das Gegenstück zur Nachzahlung im Mietkonto. Zählt weder als Hausgeld noch als Kosten."""
from datetime import date

from flask import flash, redirect, request, url_for

from calc import de_num, parse_date, parse_num, rund
from core import admin_noetig, app, exe, immobilie_laden, jahr, one, person_name, row, rows
from immobilien import berechnung


def _gleich(a, b):
    return abs((a or 0) - (b or 0)) < 0.005


def ergebnisse(immo, erg):
    """Ergebnis der Eigentümer-Abrechnung je Eigentümer (mehrere Wohnungen zusammen): {id: {name, betrag, wohnungen}}.
    Wohnungen ohne eingetragenes Hausgeld haben noch kein Ergebnis; dann fehlt der ganze Eigentümer."""
    je, unfertig = {}, set()
    for wid, r in erg["wohnungen"].items():
        eid = r["wohnung"]["eigentuemer_id"]
        if not eid:
            continue
        if (wid, None) not in erg["vz_gespeichert"]:
            unfertig.add(eid)
            continue
        e = je.setdefault(eid, {"betrag": 0.0, "wohnungen": []})
        e["betrag"] = rund(e["betrag"] + r["saldo"])
        e["wohnungen"].append({"bezeichnung": r["wohnung"]["bezeichnung"], "saldo": r["saldo"]})
    for eid, e in je.items():
        e["name"] = person_name(one("SELECT * FROM benutzer WHERE id = ?", (eid,)) or {})
    return {eid: e for eid, e in je.items() if eid not in unfertig}


def _vorschlaege(iid, j, erg_je):
    da = rows("SELECT eigentuemer_id, name FROM ausgleich WHERE immobilie_id = ? AND jahr = ?", (iid, j))
    ids, namen = {a["eigentuemer_id"] for a in da}, {a["name"] for a in da}
    return [{"id": eid, **e} for eid, e in erg_je.items()
            if eid not in ids and e["name"] not in namen and not _gleich(e["betrag"], 0)]


def _offen(a):
    """Offener Betrag, immer aus Sicht der Zeile: > 0 = fehlt noch, < 0 = zu viel gezahlt."""
    a["guthaben"] = a["betrag"] < 0
    a["offen"] = rund(abs(a["betrag"]) - (a["gezahlt"] or 0))
    return a


def daten(immo, erg, j):
    """Für die Übersicht der Immobilie: Zeilen des Abrechnungsjahres j und noch nicht übernommene Ergebnisse."""
    erg_je = ergebnisse(immo, erg)
    zeilen = [_offen(a) for a in rows("SELECT * FROM ausgleich WHERE immobilie_id = ? AND jahr = ? "
                                      "ORDER BY name COLLATE NATUERLICH, id", (immo["id"], j))]
    for a in zeilen:
        e = erg_je.get(a["eigentuemer_id"]) if a["uebernommen"] else None
        a["wohnungen"] = e["wohnungen"] if e else []
        a["neu"] = e["betrag"] if e and not _gleich(e["betrag"], a["betrag"]) else None
    return {"zeilen": zeilen, "abgeschlossen": j < date.today().year,
            "vorschlaege": _vorschlaege(immo["id"], j, erg_je) if j < date.today().year else [],
            "offen_ein": rund(sum(a["offen"] for a in zeilen if not a["guthaben"])),
            "offen_aus": rund(sum(a["offen"] for a in zeilen if a["guthaben"]))}


def _link(iid, j):
    return url_for("immobilie", iid=iid, jahr=j) + "#ausgleich"


def pruefpunkte(immo, d, j):
    """Offene Nachzahlungen und Guthaben (auch aus Vorjahren) sowie Ergebnisse, die noch nicht übernommen sind."""
    iid, punkte = immo["id"], []
    for a in rows("SELECT * FROM ausgleich WHERE immobilie_id = ? AND jahr <= ? ORDER BY jahr, name COLLATE NATUERLICH", (iid, j)):
        _offen(a)
        if a["offen"] < 0.005:
            continue
        text = (f"Guthaben {a['jahr']} für {a['name']}: {de_num(a['offen'])} € noch nicht ausgezahlt." if a["guthaben"] else
                f"Nachzahlung {a['jahr']} von {a['name']}: {de_num(a['offen'])} € noch offen.")
        punkte.append({"text": text, "art": "hinweis", "link": _link(iid, a["jahr"])})
    nicht = [(j, d["vorschlaege"])]
    # Im Folgejahr ab dem Startjahr der Prüfung; ohne Startjahr nur, wenn der Ausgleich schon genutzt wird (alte Probejahre)
    ab = immo["pruefen_ab"]
    if j <= date.today().year and (j - 1 >= ab if ab else one("SELECT 1 FROM ausgleich WHERE immobilie_id = ?", (iid,))):
        nicht.append((j - 1, _vorschlaege(iid, j - 1, ergebnisse(immo, berechnung(immo, j - 1)))))
    for jj, v in nicht:
        if v:
            punkte.append({"text": f"Eigentümer-Abrechnung {jj}: Ergebnis von {', '.join(e['name'] for e in v)} noch nicht "
                                   "übernommen. Nach dem Versand der Abrechnung übernehmen, dann erinnert die App an die Zahlung.",
                           "art": "hinweis", "link": _link(iid, jj)})
    return punkte


# ---------- Routen ----------

def _betrag(wert, art):
    b = abs(parse_num(wert))
    if _gleich(b, 0):
        raise ValueError("Bitte einen Betrag eingeben.")
    return -b if art == "guthaben" else b


def _zahlung(f, p, betrag):
    """Gezahlter Betrag und Datum. Nur ein Datum = vollständig bezahlt."""
    datum = f.get(p + "datum") or None
    if datum:
        parse_date(datum)  # ungültiges Datum → ValueError
    gezahlt = parse_num(f.get(p + "gezahlt"), None)
    if gezahlt is None:
        return (abs(betrag) if datum else None), datum
    return abs(gezahlt), datum


@app.post("/immobilien/<int:iid>/ausgleich")
@admin_noetig
def ausgleich_speichern(iid):
    immobilie_laden(iid)
    f, j = request.form, int(request.form["jahr"])
    for a in rows("SELECT * FROM ausgleich WHERE immobilie_id = ? AND jahr = ?", (iid, j)):
        p = f"a{a['id']}_"
        if p + "betrag" not in f:
            continue
        betrag = _betrag(f[p + "betrag"], f.get(p + "art"))
        gezahlt, datum = _zahlung(f, p, betrag)
        exe("UPDATE ausgleich SET betrag = ?, gezahlt = ?, datum = ?, notiz = ?, uebernommen = ? WHERE id = ?",
            (betrag, gezahlt, datum, f.get(p + "notiz", "").strip(),
             int(a["uebernommen"] and _gleich(betrag, a["betrag"])), a["id"]))
    flash("Nachzahlungen und Guthaben gespeichert.")
    return redirect(_link(iid, j))


@app.post("/immobilien/<int:iid>/ausgleich/neu")
@admin_noetig
def ausgleich_neu(iid):
    immo = immobilie_laden(iid)
    f, j = request.form, int(request.form["jahr"])
    if f.get("aktion") == "abrechnung":
        if j >= date.today().year:
            raise ValueError(f"Das Jahr {j} ist noch nicht abgeschlossen.")
        v = _vorschlaege(iid, j, ergebnisse(immo, berechnung(immo, j)))
        if f.get("eigentuemer"):
            v = [e for e in v if e["id"] == int(f["eigentuemer"])]
        for e in v:
            exe("INSERT INTO ausgleich (immobilie_id, jahr, eigentuemer_id, name, betrag, uebernommen) VALUES (?, ?, ?, ?, ?, 1)",
                (iid, j, e["id"], e["name"], e["betrag"]))
        flash(f"{len(v)} Ergebnis{'se' if len(v) != 1 else ''} übernommen." if v else "Es gibt nichts zu übernehmen.")
        return redirect(_link(iid, j))
    name = f.get("name", "").strip()
    if not name:
        raise ValueError("Bitte den Namen des Eigentümers angeben.")
    if one("SELECT 1 FROM ausgleich WHERE immobilie_id = ? AND jahr = ? AND name = ?", (iid, j, name)):
        raise ValueError(f"{name} ist für {j} schon eingetragen. Bitte die vorhandene Zeile ändern.")
    eid = next((b["id"] for b in rows("SELECT DISTINCT b.* FROM benutzer b JOIN wohnung w ON w.eigentuemer_id = b.id "
                                      "WHERE w.immobilie_id = ?", (iid,)) if person_name(b) == name), None)
    betrag = _betrag(f.get("betrag"), f.get("art"))
    gezahlt, datum = _zahlung(f, "", betrag)
    exe("INSERT INTO ausgleich (immobilie_id, jahr, eigentuemer_id, name, betrag, gezahlt, datum, notiz) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (iid, j, eid, name, betrag, gezahlt, datum, f.get("notiz", "").strip()))
    return redirect(_link(iid, j))


@app.post("/ausgleich/<int:aid>/loeschen")
@admin_noetig
def ausgleich_loeschen(aid):
    a = row("SELECT * FROM ausgleich WHERE id = ?", (aid,))
    exe("DELETE FROM ausgleich WHERE id = ?", (aid,))
    return redirect(_link(a["immobilie_id"], a["jahr"]))
