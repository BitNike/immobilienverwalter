"""Dokumentenübersicht: Abrechnungsbelege und Ablage aller Immobilien an einer Stelle, mit Suche, Filtern und Sortierung."""
import os

from flask import g, redirect, render_template, request, url_for

from core import ablage_kategorien, app, exe, ist_admin, person_name, row, rows, wohnung_bearbeitbar
from db import _natuerlich_schluessel
from immobilien import _ablage_laden, _dokument_laden, ablage_speichern

SPALTEN = {"titel": "Dokument", "notiz": "Kommentar", "immobilie": "Immobilie", "wohnung": "Mietobjekt",
           "art": "Art", "jahr": "Jahr", "datum": "Hochgeladen am"}
ABLAGEORT = {"mieter": "Mieter", "vermieter": "Vermieter"}


def _alle_dokumente():
    """Belege und Ablage in einheitlicher Form, gefiltert auf das, was der Benutzer sehen darf."""
    belege = rows("""SELECT d.*, COALESCE(d.wohnung_id, m.wohnung_id) AS wid, i.name AS immobilie, i.archiviert,
                            w.bezeichnung AS wohnung, w.eigentuemer_id, m.ordner AS mv_ordner, ka.name AS kostenart,
                            b.vorname, b.name AS b_name, b.benutzername
                     FROM dokument d JOIN immobilie i ON i.id = d.immobilie_id
                     LEFT JOIN mietverhaeltnis m ON m.id = d.mv_id
                     LEFT JOIN wohnung w ON w.id = COALESCE(d.wohnung_id, m.wohnung_id)
                     LEFT JOIN kostenart ka ON ka.id = d.kostenart_id
                     LEFT JOIN benutzer b ON b.id = d.hochgeladen_von""")
    an_buchungen = {r["dokument_id"]: r["n"] for r in
                    rows("SELECT dokument_id, COUNT(*) AS n FROM buchung WHERE dokument_id IS NOT NULL GROUP BY dokument_id")}
    ablage = rows("""SELECT a.*, a.wohnung_id AS wid, i.name AS immobilie, i.archiviert, w.bezeichnung AS wohnung,
                            w.eigentuemer_id, v.art AS vertrag, b.vorname, b.name AS b_name, b.benutzername
                     FROM ablage a JOIN immobilie i ON i.id = a.immobilie_id
                     LEFT JOIN wohnung w ON w.id = a.wohnung_id
                     LEFT JOIN vertrag v ON v.id = a.vertrag_id
                     LEFT JOIN benutzer b ON b.id = a.hochgeladen_von""")
    admin = ist_admin()
    if not admin:
        eigene = rows("SELECT id, immobilie_id FROM wohnung WHERE eigentuemer_id = ?", (g.user["id"],))
        eigene_w = {w["id"] for w in eigene}
        eigene_i = {w["immobilie_id"] for w in eigene}

    kategorien = ablage_kategorien()
    erg = []
    for d in belege:
        if not admin and not (d["wid"] in eigene_w if d["wid"] else
                              d["bereich"] == "mieter" and d["immobilie_id"] in eigene_i):
            continue
        ort = d["mv_ordner"] if d["bereich"] == "mieterordner" else ABLAGEORT.get(d["bereich"], "")
        erg.append({**_gemeinsam(d), "typ": "beleg", "art_schluessel": "belege",
                    "art": " · ".join(x for x in (f"Beleg {d['jahr']}", ort, d["kostenart"]) if x),
                    "link": url_for("dokument_anzeigen", did=d["id"]),
                    "loeschen_frage": _frage(d["titel"], f"Das Dokument ist Beleg von {an_buchungen[d['id']]} Buchung(en); dort "
                                             "steht danach wieder „fehlt“." if d["id"] in an_buchungen else ""),
                    "loeschen_url": url_for("dokument_loeschen", did=d["id"])})
    for a in ablage:
        if not admin and (a["intern"] or not (a["wid"] in eigene_w if a["wid"] else a["immobilie_id"] in eigene_i)):
            continue
        erg.append({**_gemeinsam(a), "typ": "ablage", "art_schluessel": a["kategorie"],
                    "art": f"Ablage · {kategorien.get(a['kategorie'], a['kategorie'])}",
                    "kategorie": a["kategorie"], "intern": a["intern"],
                    "link": url_for("ablage_anzeigen", aid=a["id"]),
                    "loeschen_frage": _frage(a["titel"], f"Es ist mit dem Vertrag „{a['vertrag']}“ verbunden."
                                             if a["vertrag"] else ""),
                    "loeschen_url": url_for("ablage_loeschen", aid=a["id"])})
    return erg


def _frage(titel, zusatz):
    return f"„{titel}“ endgültig löschen? Die Datei wird entfernt." + (f"\n\n{zusatz}" if zusatz else "")


def _gemeinsam(d):
    return {"id": d["id"], "schluessel": None, "titel": d["titel"], "notiz": d["notiz"], "jahr": d["jahr"],
            "datum": (d["hochgeladen_am"] or "")[:10], "von": person_name({"vorname": d["vorname"], "name": d["b_name"],
                                                                         "benutzername": d["benutzername"] or ""}),
            "immobilie_id": d["immobilie_id"], "immobilie": d["immobilie"], "archiviert": d["archiviert"],
            "wohnung_id": d["wid"], "wohnung": d["wohnung"] or "", "dateiname": os.path.basename(d["pfad"]),
            "groesse": d["groesse"], "mime": d["mime"],
            "darf": wohnung_bearbeitbar({"eigentuemer_id": d["eigentuemer_id"]}) if d["wid"] else ist_admin()}


def _sortierschluessel(spalte, absteigend):
    if spalte in ("jahr",):
        return lambda d: ((d["jahr"] is None) != absteigend, d["jahr"] or 0)  # ohne Jahr immer am Ende
    if spalte == "datum":
        return lambda d: d["datum"]
    return lambda d: _natuerlich_schluessel(d.get(spalte) or "")


@app.get("/dokumente")
def dokumente_uebersicht():
    alle = _alle_dokumente()
    for d in alle:
        d["schluessel"] = f"{d['typ']}-{d['id']}"
    a = request.args
    q = a.get("q", "").strip().casefold()
    immobilie = a.get("immobilie", type=int)
    wohnung = a.get("wohnung", type=int)
    art = a.get("art", "")
    jahr = a.get("jahr", type=int)

    treffer = [d for d in alle
               if (not q or any(q in (d[k] or "").casefold() for k in ("titel", "notiz", "dateiname", "art")))
               and (not immobilie or d["immobilie_id"] == immobilie)
               and (not wohnung or d["wohnung_id"] == wohnung)
               and (not art or (art == "ablage" and d["typ"] == "ablage") or d["art_schluessel"] == art)
               and (not jahr or d["jahr"] == jahr)]
    sort = a.get("sort", "datum") if a.get("sort", "datum") in SPALTEN else "datum"
    absteigend = a.get("richtung", "ab" if sort == "datum" else "auf") == "ab"
    treffer.sort(key=_sortierschluessel(sort, absteigend), reverse=absteigend)

    def sortier_link(spalte):
        neu = a.to_dict()
        neu.pop("bearbeiten", None)
        neu["sort"] = spalte
        neu["richtung"] = "auf" if spalte == sort and absteigend else ("ab" if spalte == sort or spalte == "datum" else "auf")
        return url_for("dokumente_uebersicht", **neu)

    immobilien = sorted({(d["immobilie_id"], d["immobilie"], d["archiviert"]) for d in alle},
                        key=lambda x: _natuerlich_schluessel(x[1]))
    wohnungen = sorted({(d["wohnung_id"], d["immobilie"], d["wohnung"]) for d in alle
                        if d["wohnung_id"] and (not immobilie or d["immobilie_id"] == immobilie)},
                       key=lambda x: (_natuerlich_schluessel(x[1]), _natuerlich_schluessel(x[2])))
    jahre = sorted({d["jahr"] for d in alle if d["jahr"]}, reverse=True)
    return render_template("dokumente.html", treffer=treffer, anzahl=len(alle), immobilien=immobilien,
                           wohnungen=wohnungen, jahre=jahre, spalten=SPALTEN, sort=sort,
                           arten={"belege": "Abrechnungsbelege", "ablage": "Ablage (alle Kategorien)",
                                  **{k: f"Ablage · {t}" for k, t in ablage_kategorien().items()}},
                           absteigend=absteigend, sortier_link=sortier_link, filter_aktiv=any(
                               a.get(k) for k in ("q", "immobilie", "wohnung", "art", "jahr")),
                           bearbeiten=a.get("bearbeiten", ""), upload_ziele=_upload_ziele(),
                           upload_vorwahl=f"w{wohnung}" if wohnung else (f"i{immobilie}" if immobilie else ""))


def _upload_ziele():
    """Wohin der Benutzer in die Ablage hochladen darf: (Wert, Text) – Admin alle aktiven Immobilien und Mietobjekte,
    sonst die Mietobjekte, die er bearbeiten darf."""
    erg = []
    for i in rows("SELECT id, name FROM immobilie WHERE archiviert = 0 ORDER BY name COLLATE NATUERLICH"):
        if ist_admin():
            erg.append((f"i{i['id']}", f"{i['name']} – ganze Immobilie"))
        for w in rows("SELECT * FROM wohnung WHERE immobilie_id = ? ORDER BY bezeichnung COLLATE NATUERLICH", (i["id"],)):
            if wohnung_bearbeitbar(w):
                erg.append((f"w{w['id']}", f"{i['name']} – {w['bezeichnung']}"))
    return erg


@app.post("/dokumente/hochladen")
def dokumente_hochladen():
    ziel = request.form.get("ziel", "")
    if ziel not in {z for z, _ in _upload_ziele()}:
        raise ValueError("Bitte wählen, zu welcher Immobilie bzw. welchem Mietobjekt die Dateien gehören.")
    if ziel.startswith("w"):
        w = row("SELECT * FROM wohnung WHERE id = ?", (int(ziel[1:]),))
        return ablage_speichern(w["immobilie_id"], w["id"])
    return ablage_speichern(int(ziel[1:]), None)


@app.post("/dokumente/<typ>/<int:did>/bearbeiten")
def dokument_bearbeiten(typ, did):
    f = request.form
    titel = f.get("titel", "").strip()
    if not titel:
        raise ValueError("Bitte einen Titel angeben.")
    if typ == "beleg":
        _dokument_laden(did, bearbeiten=True)
        exe("UPDATE dokument SET titel = ?, notiz = ? WHERE id = ?", (titel, f.get("notiz", "").strip(), did))
    elif typ == "ablage":
        _ablage_laden(did, bearbeiten=True)
        kategorie = f.get("kategorie")
        if kategorie not in ablage_kategorien():
            raise ValueError("Bitte eine Kategorie wählen.")
        jahr = int(f["jahr"]) if f.get("jahr", "").strip() else None
        exe("UPDATE ablage SET titel = ?, notiz = ?, kategorie = ?, jahr = ? WHERE id = ?",
            (titel, f.get("notiz", "").strip(), kategorie, jahr, did))
        if ist_admin() and "intern_feld" in f:  # Haken „nur für Administrator“ (nur der Admin sieht ihn)
            exe("UPDATE ablage SET intern = ? WHERE id = ?", (1 if f.get("intern") else 0, did))
    else:
        raise ValueError("Unbekannte Dokumentart.")
    ziel = f.get("next", "")
    return redirect(ziel if ziel.startswith("/") and not ziel.startswith("//") else url_for("dokumente_uebersicht"))
