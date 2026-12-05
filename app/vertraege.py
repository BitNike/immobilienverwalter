"""Verträge je Immobilie oder Mietobjekt (Laufzeit, Kündigungsfrist, Preisgarantie, Tarif), Erinnerung per Mail.
Die Berechnung des Kündigungstermins stammt aus der Vertragsübersicht (rechnung.termin)."""
import calendar
import logging
import os
import threading
import time
from datetime import date

from flask import abort, flash, g, redirect, render_template, request, url_for

import dateien
import mail
from calc import de_num, parse_date, parse_num, rund, verbrauch_zeitraum
from core import (ablage_kategorie_anlegen, ablage_kategorien, admin_noetig, app, einstellung, einstellung_setzen, exe,
                  ist_admin, jahr, one, person_name, row, rows, wohnung_laden)

ZAHLWEISEN = {"monatlich": ("monatlich", 12, "monat"), "vierteljaehrlich": ("vierteljährlich", 4, "quartal"),
              "halbjaehrlich": ("halbjährlich", 2, "halbjahr"), "jaehrlich": ("jährlich", 1, "jahr"),
              "einmalig": ("einmalig", 0, None)}
VERLAENGERUNG = {12: "um 1 Jahr", 1: "monatlich", 24: "um 2 Jahre", 36: "um 3 Jahre", 60: "um 5 Jahre",
                 0: "keine (endet automatisch)"}
FRIST = {0: "jederzeit zum Ablauf", 1: "1 Monat", 2: "2 Monate", 3: "3 Monate", 6: "6 Monate"}
ARTEN = ["Strom (Allgemeinstrom)", "Gas", "Wasser / Abwasser", "Gebäudeversicherung", "Haftpflichtversicherung",
         "Hausmeister", "Gartenpflege", "Wartung Heizung", "Schornsteinfeger", "Müllentsorgung", "Internet / TV",
         "Aufzug", "Rauchmelder", "Sonstiges"]
STATUS = {"laeuft": "läuft", "bald": "bald kündigen", "endet": "endet", "gekuendigt": "gekündigt", "beendet": "beendet",
          "unbekannt": "Laufzeit fehlt"}
MIETARTEN = {"": "ohne Anpassung", "staffel": "Staffelmiete", "index": "Indexmiete"}
log = logging.getLogger(__name__)


# ---------- Berechnung (wie in der Vertragsübersicht) ----------

def plus_monate(d, n):
    m = d.month - 1 + n
    j, m = d.year + m // 12, m % 12 + 1
    return date(j, m, min(d.day, calendar.monthrange(j, m)[1]))


def termin(beginn, ablauf, verlaengerung, frist, gekuendigt_zum, heute, vorlauf):
    """Nächstes Vertragsende, zu dem noch gekündigt werden kann. Ohne Ablauf gilt der erste Jahrestag des Beginns.
    Ist die Frist für das aktuelle Ende verstrichen, wird um die Verlängerung weitergezählt (immer von der Basis aus).
    Nach der Mindestlaufzeit mit monatlicher Verlängerung ist der Vertrag laufend kündbar („flexibel“, nie „bald“)."""
    beginn, ablauf, gekuendigt_zum = parse_date(beginn), parse_date(ablauf), parse_date(gekuendigt_zum)
    leer = {"ende": None, "kuendigen_bis": None, "tage": None, "flexibel": False}
    if gekuendigt_zum:
        return {**leer, "status": "beendet" if gekuendigt_zum < heute else "gekuendigt", "ende": gekuendigt_zum}
    basis = ablauf or (plus_monate(beginn, 12) if beginn else None)
    if basis is None:
        return {**leer, "status": "unbekannt"}
    if not verlaengerung:
        return {**leer, "status": "beendet" if basis < heute else "endet", "ende": basis}
    ende, k = basis, 0
    while plus_monate(ende, -frist) < heute:
        k += 1
        ende = plus_monate(basis, k * verlaengerung)
    bis = plus_monate(ende, -frist)
    tage = (bis - heute).days
    flexibel = k > 0 and verlaengerung < 12
    return {"status": "bald" if tage <= vorlauf and not flexibel else "laeuft", "ende": ende, "kuendigen_bis": bis,
            "tage": tage, "flexibel": flexibel}


def stichtag(datum, heute, vorlauf):
    """Einzelnes Datum (Preisgarantie, Befristung, Mietanpassung): Tage bis dahin und ob es im Vorlauf liegt."""
    d = parse_date(datum)
    if d is None:
        return None
    tage = (d - heute).days
    return {"datum": d, "tage": tage, "bald": 0 <= tage <= vorlauf, "vorbei": tage < 0}


def vorlauf():
    try:
        return max(1, int(einstellung("erinnerung_vorlauf", "30")))
    except ValueError:
        return 30


def jahresbetrag(v):
    return rund((v["betrag"] or 0) * ZAHLWEISEN.get(v["zahlweise"], ZAHLWEISEN["monatlich"])[1])


# ---------- Preisverlauf ----------

def preise(vid):
    """Preise eines Vertrags, älteste zuerst (ab NULL = von Beginn an)."""
    return rows("SELECT * FROM vertrag_preis WHERE vertrag_id = ? ORDER BY ab IS NOT NULL, ab, id", (vid,))


def preis_am(liste, tag):
    """Preis, der am Tag (ISO-Text) gilt; liegt der Tag vor allen Preisen, der älteste."""
    gueltig = [p for p in liste if not p["ab"] or p["ab"] <= tag]
    return gueltig[-1] if gueltig else (liste[0] if liste else None)


def jahresbetrag_im_jahr(v, liste, j):
    """Kosten im Jahr j aus Zahlweise und Preisverlauf; ändert sich der Preis im Jahr, anteilig nach Monaten."""
    n = ZAHLWEISEN.get(v["zahlweise"], ZAHLWEISEN["monatlich"])[1]
    if not liste:
        return jahresbetrag(v)
    return rund(sum((preis_am(liste, f"{j}-{m:02d}-01")["betrag"] or 0) * n / 12 for m in range(1, 13)))


def _preis_sync(vid):
    """Neuesten Preis in die Vertragszeile schreiben (Erinnerungsmail, Rückweg auf ältere Versionen)."""
    p = preise(vid)[-1]
    exe("UPDATE vertrag SET betrag = ?, arbeitspreis = ?, grundpreis = ? WHERE id = ?",
        (p["betrag"], p["arbeitspreis"], p["grundpreis"], vid))


def _preis_speichern(vid, vals):
    """Betrag/Arbeitspreis/Grundpreis aus dem Formular: mit „preis_ab“ als neuer Preis ab diesem Datum (gleiches Datum
    = überschreiben), sonst Korrektur des angezeigten Preises („preis_id“). Haken „preis_loeschen“ entfernt Preise."""
    f = request.form
    werte = (vals["betrag"], vals["arbeitspreis"], vals["grundpreis"])
    liste = preise(vid)
    ids = {p["id"] for p in liste}
    loeschen = {int(x) for x in f.getlist("preis_loeschen") if x.isdigit()} & ids
    ab = f.get("preis_ab") or None
    if ab and not parse_date(ab):
        raise ValueError("Bitte ein gültiges Datum für „Neuer Preis ab“ angeben.")
    if ids and not ab and not ids - loeschen:
        raise ValueError("Ein Vertrag braucht mindestens einen Preis – bitte nicht alle Preise löschen.")
    for pid in loeschen:
        exe("DELETE FROM vertrag_preis WHERE id = ?", (pid,))
    liste = [p for p in liste if p["id"] not in loeschen]
    if ab:
        gleich = next((p for p in liste if p["ab"] == ab), None)
        if gleich:
            exe("UPDATE vertrag_preis SET betrag = ?, arbeitspreis = ?, grundpreis = ? WHERE id = ?", (*werte, gleich["id"]))
        else:
            exe("INSERT INTO vertrag_preis (vertrag_id, ab, betrag, arbeitspreis, grundpreis) VALUES (?, ?, ?, ?, ?)",
                (vid, ab, *werte))
    else:
        pid = int(f["preis_id"]) if f.get("preis_id", "").isdigit() else None
        if pid is None and liste:  # ohne Angabe: der Preis, der im angezeigten Jahr gilt
            pid = preis_am(liste, f"{jahr()}-12-31")["id"]
        if pid in ids and pid not in loeschen:
            exe("UPDATE vertrag_preis SET betrag = ?, arbeitspreis = ?, grundpreis = ? WHERE id = ?", (*werte, pid))
        elif not liste:  # neuer Vertrag (oder Bestand ohne Preis)
            exe("INSERT INTO vertrag_preis (vertrag_id, ab, betrag, arbeitspreis, grundpreis) VALUES (?, NULL, ?, ?, ?)",
                (vid, *werte))
    _preis_sync(vid)


def vertraege(iid, wid=None, heute=None, nur_sichtbare=True, j=None):
    """Verträge einer Immobilie (wid=None: alle, auch die der Mietobjekte) bzw. eines Mietobjekts, mit Termin und
    verbundenen Zählern (mit Jahr j zusätzlich deren Verbrauch im Jahr)."""
    heute = heute or date.today()
    sql = ("SELECT v.*, w.bezeichnung AS wohnung, w.eigentuemer_id, ka.name AS kostenart FROM vertrag v "
           "LEFT JOIN wohnung w ON w.id = v.wohnung_id LEFT JOIN kostenart ka ON ka.id = v.kostenart_id "
           "WHERE v.immobilie_id = ?")
    args = [iid]
    if wid is not None:
        sql += " AND v.wohnung_id = ?"
        args.append(wid)
    erg = rows(sql + " ORDER BY v.gekuendigt_zum IS NOT NULL, v.art COLLATE NATUERLICH, v.anbieter", args)
    if nur_sichtbare and not ist_admin():
        erg = [v for v in erg if not v["wohnung_id"] or v["eigentuemer_id"] == g.user["id"]]
    tage = vorlauf()
    for v in erg:
        v["termin"] = termin(v["beginn"], v["ablauf"], v["verlaengerung"], v["frist"], v["gekuendigt_zum"], heute, tage)
        v["preis"] = stichtag(v["preisgarantie_bis"], heute, tage)
        # Preis des angezeigten Jahres (Stand 31.12.; ohne Jahr: heute), dazu Vorgänger und bekannte künftige Preise
        liste = v["preise"] = preise(v["id"])
        stand = preis_am(liste, f"{j}-12-31" if j else heute.isoformat())
        v["preis_id"] = v["preis_ab"] = v["preis_vorher"] = None
        v["preis_kuenftig"], v["preis_frueher"] = [], False
        if stand:
            v.update(betrag=stand["betrag"], arbeitspreis=stand["arbeitspreis"], grundpreis=stand["grundpreis"],
                     preis_id=stand["id"], preis_ab=stand["ab"])
            i = next(k for k, p in enumerate(liste) if p["id"] == stand["id"])
            if stand["ab"] and stand["ab"][:4] == str(j or heute.year) and i > 0 and liste[i - 1]["betrag"] != stand["betrag"]:
                v["preis_vorher"] = liste[i - 1]
            v["preis_kuenftig"] = liste[i + 1:]
            # gilt der angezeigte Preis auch schon in früheren Jahren? Dann fragt das Formular bei einer Änderung nach
            v["preis_frueher"] = bool(j) and (stand["ab"] or v["beginn"] or "0000") < f"{j}-01-01"
        v["jahr"] = jahresbetrag_im_jahr(v, liste, j) if j else jahresbetrag(v)
        v["aktiv"] = v["termin"]["status"] not in ("beendet",)
        v["tarif"] = rund(v["verbrauch"] * v["arbeitspreis"] / 100 + (v["grundpreis"] or 0) * 12) \
            if v["verbrauch"] is not None and v["arbeitspreis"] is not None else None
        v["zaehler"] = rows("SELECT * FROM zaehler WHERE vertrag_id = ? ORDER BY ausgebaut IS NOT NULL, "
                            "bezeichnung COLLATE NATUERLICH, id", (v["id"],))
        v["zaehler_verbrauch"] = None
        if j and v["zaehler"]:
            for z in v["zaehler"]:
                z["staende"] = [(s["datum"], s["stand"]) for s in
                                rows("SELECT datum, stand FROM zaehlerstand WHERE zaehler_id = ?", (z["id"],))]
            v["zaehler_verbrauch"] = verbrauch_zeitraum(v["zaehler"], date(j, 1, 1), date(j, 12, 31))
        # Vertrag der Immobilie mit Kostenart: was im Jahr dazu gebucht ist (der Vertragsbetrag selbst bucht nichts)
        v["gebucht"] = v["dauerauftrag"] = v["soll"] = None
        v["angleichen"] = False
        if j and not v["wohnung_id"] and v["kostenart_id"]:
            v["gebucht"] = rund(one("SELECT COALESCE(SUM(CASE art WHEN 'einnahme' THEN -betrag ELSE betrag END), 0) AS s "
                                    "FROM buchung WHERE immobilie_id = ? AND jahr = ? AND kostenart_id = ?",
                                    (iid, j, v["kostenart_id"]))["s"])
            v["dauerauftrag"] = bool(one("SELECT 1 FROM dauerauftrag WHERE immobilie_id = ? AND jahr = ? AND kostenart_id = ?",
                                         (iid, j, v["kostenart_id"])))
            # weicht das Gebuchte vom Vertragspreis ab (z. B. nach einer Preisänderung)? Nur anzeigen, nie selbst ändern
            if v["gebucht"]:
                try:
                    soll = vertragssumme(v, j)[0]
                except ValueError:
                    soll = None
                if soll is not None and soll != v["gebucht"]:
                    v["soll"] = soll
                    v["angleichen"] = bool(_angleich_buchung(v, j))
        # Belege der Buchungen dieser Kostenart (nur Admin, wie bei den Buchungen) und Buchungen des Jahres ohne Beleg
        v["belege"] = v["ohne_beleg"] = []
        if nur_sichtbare and ist_admin() and not v["wohnung_id"] and v["kostenart_id"]:
            # mit Jahr nur die Belege dieses Jahres, sonst die letzten drei
            v["belege"] = rows("SELECT b.jahr, b.datum, d.id AS dokument_id, d.titel, d.mime FROM buchung b "
                               "JOIN dokument d ON d.id = b.dokument_id WHERE b.immobilie_id = ? AND b.kostenart_id = ? "
                               + ("AND b.jahr = ? " if j else "") + "ORDER BY b.jahr DESC, b.datum DESC, b.id DESC LIMIT "
                               + ("20" if j else "3"), (iid, v["kostenart_id"], *([j] if j else [])))
            if j:
                v["ohne_beleg"] = buchungen_ohne_beleg(iid, v["kostenart_id"], j)
        alle = rows("SELECT * FROM ablage WHERE vertrag_id = ?" + ("" if ist_admin() else " AND intern = 0")
                    + " ORDER BY titel COLLATE NATUERLICH", (v["id"],)) if nur_sichtbare else []
        # Unterlagen ohne Jahr (Police, Bedingungen) immer, sonst nur die des angezeigten Jahres
        v["unterlagen"] = [a for a in alle if not j or not a["jahr"] or a["jahr"] == j]
        v["unterlagen_andere"] = len(alle) - len(v["unterlagen"])
    return erg


def buchungen_ohne_beleg(iid, kostenart_id, j):
    """Buchungen einer Kostenart im Jahr j ohne Beleg – Auswahl „Auch als Beleg für …“ beim Hochladen am Vertrag."""
    return rows("SELECT * FROM buchung WHERE immobilie_id = ? AND kostenart_id = ? AND jahr = ? AND dokument_id IS NULL "
                "ORDER BY datum, id", (iid, kostenart_id, j))


def ablage_zur_auswahl(iid, wid):
    """Ablage-Einträge derselben Stelle (Immobilie bzw. Mietobjekt), die man einem Vertrag zuordnen kann."""
    sql = "SELECT * FROM ablage WHERE immobilie_id = ? AND " + ("wohnung_id = ?" if wid else "wohnung_id IS NULL")
    args = [iid, wid] if wid else [iid]
    if not ist_admin():
        sql += " AND intern = 0"
    return rows(sql + " ORDER BY titel COLLATE NATUERLICH", args)


def kennzahlen(liste):
    aktiv = [v for v in liste if v["aktiv"]]
    naechste = sorted((v for v in aktiv if v["termin"]["kuendigen_bis"] and not v["termin"]["flexibel"]),
                      key=lambda v: v["termin"]["kuendigen_bis"])
    return {"anzahl": len(aktiv), "jahr": rund(sum(v["jahr"] for v in aktiv)),
            "naechste": naechste[0] if naechste else None,
            "bald": sum(1 for v in aktiv if v["termin"]["status"] == "bald" or (v["preis"] and v["preis"]["bald"]))}


def mietvertraege(wid, heute=None):
    """Mietverhältnisse eines Mietobjekts mit Vertragsangaben (Kaltmiete, Befristung, nächste Mietanpassung)."""
    heute = heute or date.today()
    erg = rows("SELECT * FROM mietverhaeltnis WHERE wohnung_id = ? ORDER BY von DESC", (wid,))
    for mv in erg:
        mv["personen"] = rows("SELECT * FROM mieter_person WHERE mv_id = ? ORDER BY id", (mv["id"],))
        mv["laufend"] = not mv["bis"] or mv["bis"] >= heute.isoformat()
        mv["befristung"] = stichtag(mv["befristet_bis"], heute, vorlauf()) if mv["laufend"] else None
        mv["anpassung"] = stichtag(mv["anpassung_am"], heute, vorlauf()) if mv["laufend"] else None
    return erg


# ---------- Pflege ----------

def _recht(immobilie_id, wohnung_id):
    if wohnung_id:
        w = wohnung_laden(wohnung_id, bearbeiten=True)
        if w["immobilie_id"] != immobilie_id:
            abort(400)
    elif not ist_admin():
        abort(403)


def _werte():
    f = request.form

    def zahl(name):
        return parse_num(f.get(name), None) if f.get(name, "").strip() else None

    vals = {"art": f.get("art", "").strip(), "anbieter": f.get("anbieter", "").strip(),
            "vertragsnummer": f.get("vertragsnummer", "").strip(), "kundennummer": f.get("kundennummer", "").strip(),
            "beginn": f.get("beginn") or None,
            "ablauf": f.get("ablauf") or None, "verlaengerung": int(f.get("verlaengerung") or 12),
            "frist": int(f.get("frist") or 0), "gekuendigt_zum": f.get("gekuendigt_zum") or None,
            "preisgarantie_bis": f.get("preisgarantie_bis") or None, "betrag": parse_num(f.get("betrag")),
            "zahlweise": f.get("zahlweise", "monatlich"), "arbeitspreis": zahl("arbeitspreis"),
            "grundpreis": zahl("grundpreis"), "verbrauch": zahl("verbrauch"), "kontakt": f.get("kontakt", "").strip(),
            "notiz": f.get("notiz", "").strip(), "erinnern": 1 if f.get("erinnern") else 0,
            "kostenart_id": int(f["kostenart_id"]) if f.get("kostenart_id") else None}
    if not vals["art"]:
        raise ValueError("Bitte angeben, was für ein Vertrag es ist (z. B. „Strom (Allgemeinstrom)“).")
    if vals["zahlweise"] not in ZAHLWEISEN or vals["verlaengerung"] not in VERLAENGERUNG or vals["frist"] not in FRIST:
        raise ValueError("Bitte Zahlweise, Verlängerung und Kündigungsfrist wählen.")
    if vals["kostenart_id"]:
        row("SELECT id FROM kostenart WHERE id = ?", (vals["kostenart_id"],))
    return vals


def _zurueck(v):
    if request.form.get("seite") == "wohnung" and v["wohnung_id"]:
        return redirect(url_for("wohnung", wid=v["wohnung_id"], reiter="vertraege"))
    return redirect(url_for("immobilie", iid=v["immobilie_id"], reiter="vertraege"))


def _jahr_feld(name):
    """Jahr aus einem Formularfeld; leer oder ungültig = None (gilt für alle Jahre)."""
    w = request.form.get(name, "").strip()
    return int(w) if w.isdigit() and 1990 <= int(w) <= 2200 else None


def _unterlagen_speichern(vid, iid, wid, art, kostenart_id=None):
    """Hochgeladene Dateien als Ablage-Einträge (Kategorie „Verträge & Versicherungen“) mit dem Vertrag verbinden;
    angehakte vorhandene Ablage-Einträge zuordnen, abgewählte lösen (sie bleiben in der Ablage). Mit „beleg_buchung“
    wird die erste Datei zusätzlich als Beleg an diese Buchung gehängt (eigene Kopie, damit Löschen an einer Stelle
    die andere nicht trifft)."""
    f = request.form
    if "unterlagen_auswahl" in f:
        gewaehlt = {int(a) for a in f.getlist("unterlagen") if a.isdigit()}
        passend = {a["id"] for a in ablage_zur_auswahl(iid, wid)}
        if gewaehlt - passend:
            raise ValueError("Ein gewähltes Dokument gehört nicht zu diesem Vertrag.")
        for aid in passend:
            if aid in gewaehlt:
                exe("UPDATE ablage SET vertrag_id = ? WHERE id = ?", (vid, aid))
                if f"unterlagen_jahr_{aid}" in f:  # Jahr der Unterlage (leer = alle Jahre)
                    exe("UPDATE ablage SET jahr = ? WHERE id = ?", (_jahr_feld(f"unterlagen_jahr_{aid}"), aid))
            else:
                exe("UPDATE ablage SET vertrag_id = NULL WHERE id = ? AND vertrag_id = ?", (aid, vid))
    dateiliste = [d for d in request.files.getlist("unterlagen_neu") if d and d.filename]
    if not dateiliste:
        return 0
    kategorie = "vertraege" if "vertraege" in ablage_kategorien() else ablage_kategorie_anlegen("Verträge & Versicherungen")
    immo = row("SELECT * FROM immobilie WHERE id = ?", (iid,))
    ordner = [immo["ordner"], "Ablage"]
    if wid:
        ordner.append(dateien.ordnername(row("SELECT bezeichnung FROM wohnung WHERE id = ?", (wid,))["bezeichnung"]))
    ordner.append(dateien.ordnername(ablage_kategorien()[kategorie]))
    buchung = None
    if f.get("beleg_buchung", "").isdigit() and ist_admin() and not wid and kostenart_id:
        buchung = one("SELECT * FROM buchung WHERE id = ? AND immobilie_id = ? AND kostenart_id = ? AND dokument_id IS NULL",
                      (int(f["beleg_buchung"]), iid, kostenart_id))
        if not buchung:
            raise ValueError("Die gewählte Buchung passt nicht zu diesem Vertrag oder hat schon einen Beleg.")
    neu_jahr = _jahr_feld("unterlagen_jahr")
    for d in dateiliste:
        pfad, mime, groesse = dateien.dokument_speichern(d, os.path.join(*ordner))
        exe("INSERT INTO ablage (immobilie_id, wohnung_id, kategorie, titel, notiz, pfad, mime, groesse, hochgeladen_von, "
            "vertrag_id, jahr) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (iid, wid, kategorie, os.path.splitext(d.filename)[0], f"Vertrag: {art}", pfad, mime, groesse, g.user["id"], vid,
             neu_jahr))
        if buchung:
            d.stream.seek(0)
            pfad, mime, groesse = dateien.dokument_speichern(d, os.path.join(immo["ordner"], str(buchung["jahr"]), "Vermieter"))
            dok = exe("INSERT INTO dokument (immobilie_id, jahr, bereich, kostenart_id, titel, pfad, mime, groesse, "
                      "hochgeladen_von) VALUES (?, ?, 'vermieter', ?, ?, ?, ?, ?, ?)",
                      (iid, buchung["jahr"], kostenart_id, buchung["text"], pfad, mime, groesse, g.user["id"]))
            exe("UPDATE buchung SET dokument_id = ? WHERE id = ?", (dok, buchung["id"]))
            flash(f"„{d.filename}“ ist auch als Beleg an der Buchung „{buchung['text']}“ ({buchung['jahr']}) gespeichert.")
            buchung = None
    return len(dateiliste)


def _zaehler_setzen(vid, iid, wid):
    """Angehakte Zähler aus dem Vertragsformular verbinden, abgewählte lösen. Nur Zähler derselben Stelle: Hauptzähler
    der Immobilie bzw. Zähler der Wohnung. Ohne das Feld im Formular bleibt alles, wie es ist."""
    if "zaehler_auswahl" not in request.form:
        return
    gewaehlt = {int(z) for z in request.form.getlist("zaehler") if z.isdigit()}
    passend = {z["id"] for z in (rows("SELECT id FROM zaehler WHERE wohnung_id = ?", (wid,)) if wid else
                                 rows("SELECT id FROM zaehler WHERE immobilie_id = ?", (iid,)))}
    if gewaehlt - passend:
        raise ValueError("Ein gewählter Zähler gehört nicht zu diesem Vertrag.")
    for zid in passend:
        if zid in gewaehlt:
            exe("UPDATE zaehler SET vertrag_id = ? WHERE id = ?", (vid, zid))
        else:
            exe("UPDATE zaehler SET vertrag_id = NULL WHERE id = ? AND vertrag_id = ?", (zid, vid))


@app.post("/immobilien/<int:iid>/vertraege")
def vertrag_neu(iid):
    row("SELECT id FROM immobilie WHERE id = ?", (iid,))
    wid = int(request.form["wohnung_id"]) if request.form.get("wohnung_id") else None
    _recht(iid, wid)
    vals = _werte()
    vid = exe(f"INSERT INTO vertrag (immobilie_id, wohnung_id, {', '.join(vals)}) VALUES (?, ?, {', '.join('?' * len(vals))})",
              [iid, wid, *vals.values()])
    _preis_speichern(vid, vals)
    _zaehler_setzen(vid, iid, wid)
    n = _unterlagen_speichern(vid, iid, wid, vals["art"], vals.get("kostenart_id"))
    flash(f"Vertrag „{vals['art']}“ angelegt." + (f" {n} Unterlage(n) in der Ablage gespeichert." if n else ""))
    return _zurueck({"immobilie_id": iid, "wohnung_id": wid})


@app.post("/vertraege/<int:vid>")
def vertrag_speichern(vid):
    v = row("SELECT * FROM vertrag WHERE id = ?", (vid,))
    _recht(v["immobilie_id"], v["wohnung_id"])
    vals = _werte()
    exe(f"UPDATE vertrag SET {', '.join(k + ' = ?' for k in vals)} WHERE id = ?", [*vals.values(), vid])
    _preis_speichern(vid, vals)
    _zaehler_setzen(vid, v["immobilie_id"], v["wohnung_id"])
    n = _unterlagen_speichern(vid, v["immobilie_id"], v["wohnung_id"], vals["art"], vals.get("kostenart_id"))
    if n:
        flash(f"{n} Unterlage(n) in der Ablage gespeichert und mit dem Vertrag verbunden.")
    return _zurueck(v)


@app.post("/vertraege/<int:vid>/loeschen")
def vertrag_loeschen(vid):
    v = row("SELECT * FROM vertrag WHERE id = ?", (vid,))
    _recht(v["immobilie_id"], v["wohnung_id"])
    exe("DELETE FROM vertrag WHERE id = ?", (vid,))
    flash(f"Vertrag „{v['art']}“ gelöscht.")
    return _zurueck(v)


def _zahltermine(v, j):
    """Zahltermine des Vertrags im Jahr j, gruppiert nach Preis: (Zahlweise, letzter Tag, [(Preis, [Termine])]).
    Einmalige Verträge haben einen Termin (Beginn), wenn er in j liegt."""
    zw = ZAHLWEISEN.get(v["zahlweise"], ZAHLWEISEN["monatlich"])
    liste = preise(v["id"])
    if v["wohnung_id"] or not v["kostenart_id"] or not any(p["betrag"] for p in liste):
        raise ValueError("Das geht nur für Verträge der Immobilie mit Kostenart und Betrag.")
    von = max(parse_date(v["beginn"]) or date(j, 1, 1), date(j, 1, 1))
    ende = parse_date(v["gekuendigt_zum"]) or (parse_date(v["ablauf"]) if not v["verlaengerung"] else None)
    bis = min(ende, date(j, 12, 31)) if ende else date(j, 12, 31)
    if von.year != j or bis < von:
        raise ValueError(f"Der Vertrag läuft {j} nicht.")
    if not zw[1]:  # einmalig
        beginn = parse_date(v["beginn"])
        if not beginn or beginn.year != j:
            raise ValueError(f"Die einmalige Zahlung liegt nicht in {j}.")
        termine = [beginn]
    else:  # Termine im Rhythmus ab Vertragsbeginn (jährlich zum 01.03. bleibt 01.03.), nur die im Jahr j
        start, schritt, termine, k = parse_date(v["beginn"]) or von, 12 // zw[1], [], 0
        while (d := plus_monate(start, k * schritt)) <= bis:
            if d >= von:
                termine.append(d)
            k += 1
        if not termine:
            raise ValueError(f"Im Jahr {j} ist keine Zahlung dieses Vertrags fällig.")
    gruppen = []  # [(Preis, [Termine])], aufeinanderfolgende Termine mit demselben Preis
    for d in termine:
        p = preis_am(liste, d.isoformat())
        if gruppen and gruppen[-1][0]["id"] == p["id"]:
            gruppen[-1][1].append(d)
        else:
            gruppen.append((p, [d]))
    return zw, bis, gruppen


def vertragssumme(v, j):
    """Was der Vertrag im Jahr j kostet: (Betrag, Kommentar mit Rechenweg, Zahltermine, Preisgruppen).
    Preiswechsel im Jahr sind berücksichtigt. ValueError, wenn der Vertrag in j nichts kostet."""
    zw, _, gruppen = _zahltermine(v, j)
    gruppen = [(p, ds) for p, ds in gruppen if p["betrag"]]
    if not gruppen:
        raise ValueError(f"Für {j} ist kein Betrag hinterlegt.")
    betrag = rund(sum(p["betrag"] * len(ds) for p, ds in gruppen))
    termine = [d for _, ds in gruppen for d in ds]
    if len(termine) == 1:
        rechenweg = f"{zw[0]}"
    else:
        rechenweg = " + ".join(f"{len(ds)} × {de_num(p['betrag'])} €" for p, ds in gruppen) + f" = {de_num(betrag)} € ({zw[0]})"
    notiz = f"{rechenweg}, aus Vertrag" + (f" {v['vertragsnummer']}" if v["vertragsnummer"] else "")
    return betrag, notiz, termine, gruppen


@app.post("/vertraege/<int:vid>/buchen")
@admin_noetig
def vertrag_buchen(vid):
    """Eine Buchung fürs angezeigte Jahr aus dem Vertrag: Summe aller Zahltermine (Preiswechsel im Jahr berücksichtigt),
    Rechenweg im Kommentar, Unterlage des Vertrags für dieses Jahr als Beleg (eigene Kopie). Danach ganz normal
    bearbeitbar – weicht die Rechnung ab, einfach den Betrag ändern."""
    from immobilien import kosten_aus_buchungen, kostenposition

    v = row("SELECT * FROM vertrag WHERE id = ?", (vid,))
    immo = row("SELECT * FROM immobilie WHERE id = ?", (v["immobilie_id"],))
    j = jahr()
    betrag, notiz, termine, _ = vertragssumme(v, j)
    text = " · ".join(x for x in (v["art"], v["anbieter"]) if x) + f" {j}"
    # Unterlage des Vertrags für dieses Jahr (neueste) als Beleg übernehmen
    dok = None
    a = one("SELECT * FROM ablage WHERE vertrag_id = ? AND jahr = ? ORDER BY id DESC LIMIT 1", (vid, j))
    if a:
        pfad, groesse = dateien.dokument_kopieren(a["pfad"], os.path.join(immo["ordner"], str(j), "Vermieter"))
        dok = exe("INSERT INTO dokument (immobilie_id, jahr, bereich, kostenart_id, titel, pfad, mime, groesse, "
                  "hochgeladen_von) VALUES (?, ?, 'vermieter', ?, ?, ?, ?, ?, ?)",
                  (immo["id"], j, v["kostenart_id"], text, pfad, a["mime"], groesse, g.user["id"]))
    kid = kostenposition(immo, j, v["kostenart_id"], "")
    bid = exe("INSERT INTO buchung (immobilie_id, jahr, datum, text, art, kostenart_id, kosten_id, betrag, bezahlt, notiz, "
              "dokument_id) VALUES (?, ?, ?, ?, 'ausgabe', ?, ?, ?, 'konto', ?, ?)",
              (immo["id"], j, termine[-1].isoformat(), text, v["kostenart_id"], kid, betrag, notiz, dok))
    kosten_aus_buchungen(kid)
    flash(f"Buchung „{text}“ über {de_num(betrag)} € angelegt" + (" (mit Beleg aus den Vertragsunterlagen)" if dok else "")
          + ". Weicht die Rechnung ab, den Betrag über den Stift anpassen.")
    return redirect(url_for("immobilie", iid=immo["id"], reiter="buchungen", buchung=bid) + f"#b-{bid}")


@app.post("/vertraege/<int:vid>/angleichen")
@admin_noetig
def vertrag_angleichen(vid):
    """Die eine Buchung des angezeigten Jahres zur Kostenart des Vertrags auf den Vertragspreis setzen (nach einer
    Preisänderung). Nur auf Klick; stammt die Buchung aus einem Dauerauftrag (Jahressumme), wird dessen Betrag mit
    angepasst, damit er keine Abweichung meldet."""
    from immobilien import kosten_aus_buchungen

    v = row("SELECT * FROM vertrag WHERE id = ?", (vid,))
    j = jahr()
    betrag, notiz, _, gruppen = vertragssumme(v, j)
    b = _angleich_buchung(v, j)
    if not b:
        raise ValueError("Es gibt nicht genau eine Buchung dieses Vertrags im Jahr – bitte bei den Buchungen anpassen.")
    alt = (b["notiz"] or "").strip()
    if alt and "aus Vertrag" not in alt:
        notiz = f"{alt} · {notiz}"
    exe("UPDATE buchung SET betrag = ?, notiz = ? WHERE id = ?", (betrag, notiz, b["id"]))
    kosten_aus_buchungen(b["kosten_id"])
    zusatz = ""
    if b["dauerauftrag_id"]:
        da = one("SELECT * FROM dauerauftrag WHERE id = ?", (b["dauerauftrag_id"],))
        if da and not da["einzeln"] and len(gruppen) == 1 and da["rhythmus"] == ZAHLWEISEN.get(v["zahlweise"], ("", 0, ""))[2]:
            exe("UPDATE dauerauftrag SET betrag = ? WHERE id = ?", (gruppen[0][0]["betrag"], da["id"]))
            zusatz = " Der Dauerauftrag ist mit angepasst."
        elif da:
            zusatz = " Bitte auch den Dauerauftrag anpassen, sonst meldet er eine Abweichung."
    flash(f"Buchung „{b['text']}“ von {de_num(b['betrag'])} € auf {de_num(betrag)} € (laut Vertrag) gesetzt.{zusatz}")
    return redirect(url_for("immobilie", iid=v["immobilie_id"], reiter="vertraege") + f"#vertrag-{vid}")


def _angleich_buchung(v, j):
    """Die Buchung, die „angleichen“ ändern darf: genau eine Ausgabe-Buchung der Kostenart im Jahr (sonst None)."""
    liste = rows("SELECT * FROM buchung WHERE immobilie_id = ? AND jahr = ? AND kostenart_id = ?",
                 (v["immobilie_id"], j, v["kostenart_id"]))
    return liste[0] if len(liste) == 1 and liste[0]["art"] == "ausgabe" else None


@app.post("/vertraege/<int:vid>/dauerauftrag")
@admin_noetig
def vertrag_dauerauftrag(vid):
    """Dauerauftrag fürs angezeigte Jahr aus dem Vertrag anlegen – nur ein Vorschlag, gebucht wird bei den Buchungen.
    Ändert sich der Preis im Jahr, entsteht je Preis ein Dauerauftrag; die Termine bleiben im ursprünglichen Rhythmus."""
    v = row("SELECT * FROM vertrag WHERE id = ?", (vid,))
    j = jahr()
    zw, bis, gruppen = _zahltermine(v, j)
    rhythmus = zw[2]
    if not rhythmus:
        raise ValueError("Ein Dauerauftrag geht nur bei regelmäßiger Zahlweise.")
    text = " · ".join(x for x in (v["art"], v["anbieter"]) if x)
    notiz = f"aus Vertrag {v['vertragsnummer']}".strip()
    for i, (p, ds) in enumerate(gruppen):
        if not p["betrag"]:
            continue
        exe("INSERT INTO dauerauftrag (immobilie_id, jahr, text, art, kostenart_id, betrag, rhythmus, von, bis, notiz) "
            "VALUES (?, ?, ?, 'ausgabe', ?, ?, ?, ?, ?, ?)",
            (v["immobilie_id"], j, text, v["kostenart_id"], p["betrag"], rhythmus, ds[0].isoformat(),
             (bis if i == len(gruppen) - 1 else ds[-1]).isoformat(),
             notiz + (f", Preis ab {parse_date(p['ab']):%d.%m.%Y}" if len(gruppen) > 1 and p["ab"] else "")))
    if len(gruppen) > 1:
        flash(f"{len(gruppen)} Daueraufträge „{text}“ für {j} angelegt, weil sich der Preis im Jahr ändert – "
              "bitte bei den Buchungen prüfen und buchen.")
    else:
        flash(f"Dauerauftrag „{text}“ für {j} angelegt – bitte bei den Buchungen prüfen und buchen.")
    return redirect(url_for("immobilie", iid=v["immobilie_id"], reiter="buchungen") + "#dauerauftraege")


# ---------- Erinnerung ----------

def _posten(art, eigentuemer, datum, titel, ort, zeilen, merker):
    """Ein Termin für die Erinnerung. zeilen: [(Bezeichnung, Wert, hervorheben)]; text = Fassung für reine Text-Mails."""
    text = f"{titel} ({ort})\n" + "\n".join(f"  {a}: {b}" for a, b, _ in zeilen)
    return {"art": art, "eigentuemer": eigentuemer, "datum": datum, "titel": titel, "ort": ort, "zeilen": zeilen,
            "text": text, "merker": merker}


def faellige(heute=None):
    """Alle Termine im Vorlauf, für die noch keine Mail ging (Kündigung, Preisgarantie, Befristung, Mietanpassung).
    merker = (Tabelle, Spalte, id, Wert) zum Abhaken nach dem Versand."""
    heute = heute or date.today()
    erg = []
    for immo in rows("SELECT * FROM immobilie WHERE archiviert = 0"):
        for v in vertraege(immo["id"], heute=heute, nur_sichtbare=False):
            if not v["erinnern"]:
                continue
            titel = " · ".join(x for x in (v["art"], v["anbieter"]) if x)
            ort = " · ".join(x for x in (immo["name"], v["wohnung"],
                                         f"Vertragsnummer {v['vertragsnummer']}" if v["vertragsnummer"] else "") if x)
            t = v["termin"]
            if t["status"] == "bald" and v["erinnert_fuer"] != t["kuendigen_bis"].isoformat():
                zeilen = [("Kündigen bis", f"{t['kuendigen_bis']:%d.%m.%Y} · noch {t['tage']} Tage", True),
                          ("Vertragsende", f"{t['ende']:%d.%m.%Y}, sonst Verlängerung {VERLAENGERUNG[v['verlaengerung']]}",
                           False)]
                if v["jahr"]:
                    zeilen.append(("Kosten", f"{de_num(v['jahr'])} € pro Jahr", False))
                if v["kontakt"]:
                    zeilen.append(("Kontakt", v["kontakt"], False))
                erg.append(_posten("kuendigung", v["eigentuemer_id"], t["kuendigen_bis"], titel, ort, zeilen,
                                   ("vertrag", "erinnert_fuer", v["id"], t["kuendigen_bis"].isoformat())))
            p = v["preis"]
            if p and p["bald"] and v["erinnert_preis"] != p["datum"].isoformat():
                zeilen = [("Preisgarantie bis", f"{p['datum']:%d.%m.%Y} · noch {p['tage']} Tage", True),
                          ("Tipp", "Guter Zeitpunkt, neue Konditionen zu vergleichen.", False)]
                erg.append(_posten("preis", v["eigentuemer_id"], p["datum"], titel, ort, zeilen,
                                   ("vertrag", "erinnert_preis", v["id"], p["datum"].isoformat())))
        for w in rows("SELECT * FROM wohnung WHERE immobilie_id = ?", (immo["id"],)):
            for mv in mietvertraege(w["id"], heute):
                titel = "Mietvertrag " + (", ".join(person_name(x) for x in mv["personen"]) or "ohne Namen")
                ort = f"{immo['name']} · {w['bezeichnung']}"
                b, a = mv["befristung"], mv["anpassung"]
                if b and b["bald"] and mv["erinnert_befristung"] != b["datum"].isoformat():
                    erg.append(_posten("befristung", w["eigentuemer_id"], b["datum"], titel, ort,
                                       [("Befristung endet", f"{b['datum']:%d.%m.%Y} · noch {b['tage']} Tage", True)],
                                       ("mietverhaeltnis", "erinnert_befristung", mv["id"], b["datum"].isoformat())))
                if a and a["bald"] and mv["erinnert_anpassung"] != a["datum"].isoformat():
                    zeilen = [("Mietanpassung ab", f"{a['datum']:%d.%m.%Y} · noch {a['tage']} Tage", True),
                              ("Art", MIETARTEN.get(mv["mietart"], "") +
                               (f", Kaltmiete derzeit {de_num(mv['kaltmiete'])} €" if mv["kaltmiete"] else ""), False)]
                    erg.append(_posten("anpassung", w["eigentuemer_id"], a["datum"], titel, ort, zeilen,
                                       ("mietverhaeltnis", "erinnert_anpassung", mv["id"], a["datum"].isoformat())))
    return sorted(erg, key=lambda x: x["datum"])


# Abschnitte der Mail: (Art, Überschrift, Farbe am linken Rand, Satz für die reine Textfassung)
ABSCHNITTE = [("kuendigung", "Kündigungsfrist läuft ab", "#8a5300",
               "Hier läuft bald die Kündigungsfrist ab. Ohne Kündigung verlängern sich die Verträge:"),
              ("preis", "Preisgarantie endet", "#17325c",
               "Hier endet bald die Preisgarantie – ein guter Zeitpunkt, neue Konditionen auszuhandeln:"),
              ("befristung", "Mietverträge: Befristung endet", "#1d6b3a", "Hier endet bald die Befristung eines Mietvertrags:"),
              ("anpassung", "Mietverträge: Mietanpassung", "#1d6b3a",
               "Hier ist bald eine Mietanpassung möglich (Staffel- oder Indexmiete):")]


def empfaenger(posten):
    """{E-Mail: (Benutzer, [Posten])}: Benutzer mit Haken „Erinnerungen“ bekommen alles; Eigentümer (falls
    eingeschaltet) die Termine ihrer Mietobjekte."""
    an = {}
    for b in rows("SELECT * FROM benutzer WHERE erinnerung = 1 AND email <> ''"):
        an.setdefault(b["email"], (b, []))[1].extend(posten)
    if einstellung("erinnerung_eigentuemer", "0") == "1":
        for p in posten:
            b = one("SELECT * FROM benutzer WHERE id = ? AND email <> ''", (p["eigentuemer"],)) if p["eigentuemer"] else None
            if b and p not in an.get(b["email"], (None, []))[1]:
                an.setdefault(b["email"], (b, []))[1].append(p)
    return an


def mail_inhalt(empfaenger_b, liste, url=""):
    """(Betreff, Text, HTML, Bilder) für eine Erinnerungsmail."""
    logo = mail.logo_fuer_mail()
    anzahl = len(liste)
    betreff = f"Erinnerung: {anzahl} Termin{'e' if anzahl != 1 else ''} bei Verträgen"
    anrede = f"Hallo {empfaenger_b['vorname']}" if empfaenger_b and empfaenger_b.get("vorname") else "Guten Tag"
    einleitung = "bei diesen Verträgen ist bald etwas zu tun." if anzahl != 1 else "bei diesem Vertrag ist bald etwas zu tun."
    if any(p["art"] == "kuendigung" for p in liste):
        einleitung += " Ohne Kündigung verlängern sie sich automatisch."
    gruppen = [{"titel": titel, "farbe": farbe, "posten": [p for p in liste if p["art"] == art]}
               for art, titel, farbe, _ in ABSCHNITTE if any(p["art"] == art for p in liste)]
    teile = [satz + "\n\n" + "\n\n".join("- " + p["text"] for p in liste if p["art"] == art)
             for art, _, _, satz in ABSCHNITTE if any(p["art"] == art for p in liste)]
    text = f"{anrede},\n\n" + "\n\n\n".join(teile) + (f"\n\nImmobilienverwalter: {url}" if url else "") + \
        "\n\nDiese Erinnerung kommt einmal je Termin."
    html = render_template("mail/erinnerung.html", betreff=betreff, anrede=anrede, einleitung=einleitung,
                           ueberschrift=f"{anzahl} Termin{'e' if anzahl != 1 else ''} {'stehen' if anzahl != 1 else 'steht'} an",
                           gruppen=gruppen, url=url, logo=bool(logo), logo_breite=logo[2] if logo else 0,
                           logo_text=einstellung("logo_text", "Immobilienverwalter"))
    return betreff, text, html, ({"logo": logo[:2]} if logo else {})


def pruefen(heute=None):
    """Schickt je Empfänger eine Sammel-Mail mit allen neu fälligen Terminen; gibt die Anzahl der Termine zurück."""
    if einstellung("erinnerung_aktiv", "1") != "1" or not mail.konfiguriert():
        return 0
    posten = faellige(heute)
    if not posten:  # nichts Neues – keine (leere) Mail
        return 0
    an = {adresse: (b, liste) for adresse, (b, liste) in empfaenger(posten).items() if liste}
    if not an:
        return 0
    url = os.environ.get("APP_URL", "")
    for adresse, (benutzer, liste) in an.items():
        betreff, text, html, bilder = mail_inhalt(benutzer, liste, url)
        mail.senden(adresse, betreff, text, html=html, bilder=bilder)
    gemeldet = {id(p) for _, liste in an.values() for p in liste}
    for p in posten:
        if id(p) in gemeldet:
            tabelle, spalte, pid, wert = p["merker"]
            exe(f"UPDATE {tabelle} SET {spalte} = ? WHERE id = ?", (wert, pid))
    return len(gemeldet)


def _schleife():
    while True:
        try:
            with app.app_context():
                n = pruefen(date.today())
                if n:
                    log.warning("Erinnerung für %d Termine gesendet", n)
        except Exception:  # noqa: BLE001 – der Thread darf nicht sterben
            log.exception("Erinnerung fehlgeschlagen")
        time.sleep(6 * 3600)


def starten():
    """Hintergrund-Prüfung alle 6 Stunden (gunicorn läuft mit genau einem Worker). NK_ERINNERUNG=aus schaltet sie ab."""
    if os.environ.get("NK_ERINNERUNG", "an") != "aus":
        threading.Thread(target=_schleife, name="erinnerung", daemon=True).start()


@app.route("/einstellungen/admin/erinnerungen", methods=["GET", "POST"])
@admin_noetig
def erinnerungen_admin():
    if request.method == "POST":
        if request.form.get("aktion") == "beispiel":
            # Vorschau im eigenen Postfach: anstehende Termine bzw. ein Muster; es wird nichts als „erinnert“ markiert
            if not g.user["email"]:
                raise ValueError("Bitte zuerst im Profil eine E-Mail-Adresse eintragen.")
            liste = faellige() or [_posten("kuendigung", None, date.today(), "Strom (Allgemeinstrom) · Muster-Energie",
                                           "Beispiel-Immobilie · Vertragsnummer 12345",
                                           [("Kündigen bis", f"{date.today():%d.%m.%Y} · noch 10 Tage", True),
                                            ("Kosten", "960,00 € pro Jahr", False)], None)]
            betreff, text, html, bilder = mail_inhalt(g.user, liste, os.environ.get("APP_URL", ""))
            try:
                mail.senden(g.user["email"], "[Beispiel] " + betreff, text, html=html, bilder=bilder)
                flash(f"Beispiel-Erinnerung an {g.user['email']} gesendet.")
            except Exception as e:  # noqa: BLE001
                flash(f"Versand fehlgeschlagen: {e}", "fehler")
            return redirect(url_for("erinnerungen_admin"))
        if request.form.get("aktion") == "jetzt":
            try:
                n = pruefen(date.today())
                flash(f"{n} Termin(e) gemeldet." if n else "Keine neuen Termine zu melden (oder kein Empfänger).")
            except Exception as e:  # noqa: BLE001
                flash(f"Versand fehlgeschlagen: {e}", "fehler")
            return redirect(url_for("erinnerungen_admin"))
        einstellung_setzen("erinnerung_aktiv", "1" if request.form.get("aktiv") else "0")
        einstellung_setzen("erinnerung_eigentuemer", "1" if request.form.get("eigentuemer") else "0")
        einstellung_setzen("erinnerung_vorlauf", str(max(1, min(365, int(parse_num(request.form.get("vorlauf"), 30))))))
        ids = {int(x) for x in request.form.getlist("empfaenger")}
        for b in rows("SELECT id FROM benutzer"):
            exe("UPDATE benutzer SET erinnerung = ? WHERE id = ?", (1 if b["id"] in ids else 0, b["id"]))
        flash("Einstellungen für Erinnerungen gespeichert.")
        return redirect(url_for("erinnerungen_admin"))
    return render_template("einstellungen/erinnerungen.html", bereich="admin_erinnerungen",
                           aktiv=einstellung("erinnerung_aktiv", "1") == "1",
                           eigentuemer=einstellung("erinnerung_eigentuemer", "0") == "1", vorlauf=vorlauf(),
                           benutzer=rows("SELECT * FROM benutzer WHERE rolle <> 'ohne_zugang' ORDER BY name, vorname"),
                           konfiguriert=mail.konfiguriert(), faellig=faellige())


app.jinja_env.globals.update(VERTRAG_STATUS=STATUS, ZAHLWEISEN=ZAHLWEISEN, VERLAENGERUNG=VERLAENGERUNG, FRIST=FRIST,
                             VERTRAGSARTEN=ARTEN, MIETARTEN=MIETARTEN, vertrag_ablage=ablage_zur_auswahl)
