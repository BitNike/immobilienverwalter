"""Unterlagen für die Kassenprüfung: alle Buchungen eines Jahres mit laufender Belegnummer, Summen je Kostenart,
Hausgeld der Eigentümer, Rücklage, Kontostände, Hausmeisterkasse und ein Prüfvermerk zum Unterschreiben. Als PDF
mit den Belegen als Anlage, jeder Beleg oben rechts mit seiner Nummer gestempelt.

Keine Kontobewegungen: Die stehen auf den Kontoauszügen der Bank (bewusst keine doppelte Buchführung)."""
from datetime import date

from flask import render_template, request, send_file

import dateien
from calc import rund
from core import NAME, URL, admin_noetig, app, einstellung, jahr, one, person_name, row, rows


def daten(immo, j):
    from immobilien import dauerauftraege, hausgeld_optionen, konten, ruecklage

    iid = immo["id"]
    alle = rows("SELECT b.*, ka.name AS kostenart, ka.umlagefaehig, d.pfad, d.mime FROM buchung b "
                "LEFT JOIN kostenart ka ON ka.id = b.kostenart_id LEFT JOIN dokument d ON d.id = b.dokument_id "
                "WHERE b.immobilie_id = ? AND b.jahr = ? ORDER BY b.datum IS NULL, b.datum, b.id", (iid, j))
    buchungen = [b for b in alle if not b["hausgeld_eigentuemer_id"]]

    # Belegnummer = laufende Nummer der Buchung; ein Beleg, den mehrere Buchungen nutzen, liegt nur einmal bei
    anlagen, erste = [], {}
    for nr, b in enumerate(buchungen, 1):
        b["nr"] = nr
        b["ziel"] = (b["kostenart"] or "Rücklage") + (f" ({b['haus']})" if b["haus"] else "")
        b["wert"] = b["betrag"] if b["art"] == "einnahme" else -b["betrag"]
        if b["dokument_id"] and b["pfad"]:
            if b["dokument_id"] in erste:
                b["beleg"] = f"s. Nr. {erste[b['dokument_id']]}"
            else:
                erste[b["dokument_id"]] = nr
                b["beleg"] = "Anlage"
                anlagen.append({"pfad": b["pfad"], "mime": b["mime"], "stempel": f"Beleg Nr. {nr} · {j}"})
        else:
            b["beleg"] = ""

    je_art = {}
    for b in buchungen:
        k = je_art.setdefault(b["ziel"], {"name": b["ziel"], "ausgaben": 0.0, "einnahmen": 0.0, "anzahl": 0})
        k["ausgaben" if b["art"] == "ausgabe" else "einnahmen"] += b["betrag"]
        k["anzahl"] += 1
    for k in je_art.values():
        k["ausgaben"], k["einnahmen"] = rund(k["ausgaben"]), rund(k["einnahmen"])
        k["saldo"] = rund(k["einnahmen"] - k["ausgaben"])

    # Hausgeld: Ist aus den Buchungen, Soll aus den Daueraufträgen (falls angelegt), je Eigentümer
    hausgeld = []
    hg_buchungen = [b for b in alle if b["hausgeld_eigentuemer_id"]]
    dauer = dauerauftraege(iid, j)
    for e in hausgeld_optionen(iid):
        ist = [b for b in hg_buchungen if b["hausgeld_eigentuemer_id"] == e["id"]]
        soll = [da for da in dauer if da["hausgeld_eigentuemer_id"] == e["id"]]
        if not ist and not soll:
            continue
        zeile = {"name": e["name"], "wohnungen": ", ".join(w["bezeichnung"] for w in e["wohnungen"]),
                 "anzahl": len(ist), "ist": rund(sum(b["betrag"] if b["art"] == "einnahme" else -b["betrag"] for b in ist)),
                 "soll": rund(sum(da["soll"] for da in soll)) if soll else None}
        zeile["differenz"] = None if zeile["soll"] is None else rund(zeile["ist"] - zeile["soll"])
        hausgeld.append(zeile)

    rl = ruecklage(iid, j)
    kt = konten(iid, j)
    erstattungen = rows("SELECT erstattet AS datum, COUNT(*) AS anzahl, SUM(betrag) AS summe FROM buchung "
                        "WHERE immobilie_id = ? AND art = 'ausgabe' AND bezahlt = 'bar' AND substr(erstattet, 1, 4) = ? "
                        "GROUP BY erstattet ORDER BY erstattet", (iid, str(j)))
    kasse_offen = [b for b in buchungen if b["bezahlt"] == "bar" and b["art"] == "ausgabe" and not b["erstattet"]]
    adresse = [x for x in (" ".join(x for x in (immo.get("strasse"), immo.get("hausnummer")) if x),
                           " ".join(x for x in (immo.get("plz"), immo.get("ort")) if x)) if x]
    hm = one("SELECT * FROM benutzer WHERE id = ?", (immo["hausmeister_id"],)) if immo.get("hausmeister_id") else None
    return {
        "immo": immo, "adresse": adresse, "jahr": j, "heute": date.today(), "buchungen": buchungen, "anlagen": anlagen,
        "ausgaben": rund(sum(b["betrag"] for b in buchungen if b["art"] == "ausgabe")),
        "einnahmen": rund(sum(b["betrag"] for b in buchungen if b["art"] == "einnahme")),
        "ohne_beleg": [b for b in buchungen if not b["beleg"]],
        "je_art": sorted(je_art.values(), key=lambda k: k["name"].casefold()),
        "hausgeld": hausgeld, "hausgeld_summe": rund(sum(h["ist"] for h in hausgeld)),
        "hausgeld_anzahl": len(hg_buchungen), "rl": rl, "konten": kt,
        "erstattungen": erstattungen, "kasse_offen": kasse_offen,
        "kasse_offen_summe": rund(sum(b["betrag"] for b in kasse_offen)),
        "hausmeister": person_name(hm) if hm else "",
        "fusszeile": (f"Erstellt mit {NAME}" + (f" · {URL}" if URL else "")
                      if einstellung("brief_fusszeile", "1") == "1" else ""),
    }


@app.get("/immobilien/<int:iid>/kassenpruefung")
@admin_noetig
def kassenpruefung(iid):
    """?pdf=1 als PDF mit den Belegen als Anlage, sonst HTML-Ansicht. Jahr = angezeigtes Jahr."""
    immo = row("SELECT * FROM immobilie WHERE id = ?", (iid,))
    j = jahr()
    d = daten(immo, j)
    pdf = bool(request.args.get("pdf"))
    html = render_template("export/kassenpruefung.html", d=d, vorschau=not pdf)
    if not pdf:
        return html
    from export import pdf_mit_anlagen
    name = dateien.ordnername(f"Kassenpruefung {j} - {immo['name']}")
    return send_file(pdf_mit_anlagen(html, d["anlagen"]), mimetype="application/pdf", download_name=f"{name}.pdf",
                     as_attachment=bool(request.args.get("download")))
