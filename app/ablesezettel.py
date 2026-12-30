"""Ablesezettel zum Ausdrucken: alle eingebauten Zähler mit Ort, Nummer, letztem Stand und einem Feld für den neuen.

Für alle Immobilien zusammen, eine Immobilie (mit ihren Mietobjekten) oder ein einzelnes Mietobjekt."""
import io
from datetime import date

from flask import render_template, request, send_file

import dateien
from core import (NAME, URL, app, einstellung, immobilie_laden, ist_admin, one, rows, sichtbare_immobilien,
                  wohnung_laden, wohnungen_der_immobilie)


def _zaehler(spalte, wert, mit_vertrag):
    """Eingebaute Zähler einer Immobilie bzw. eines Mietobjekts mit der letzten Ablesung und dem Vertrag."""
    zs = rows(f"SELECT * FROM zaehler WHERE {spalte} = ? AND ausgebaut IS NULL "
              "ORDER BY art, bezeichnung COLLATE NATUERLICH, id", (wert,))
    for z in zs:
        z["letzter"] = one("SELECT datum, stand FROM zaehlerstand WHERE zaehler_id = ? ORDER BY datum DESC, id DESC", (z["id"],))
        z["vertrag"] = one("SELECT art, anbieter, kundennummer FROM vertrag WHERE id = ?", (z["vertrag_id"],)) \
            if mit_vertrag and z["vertrag_id"] else None
    return zs


def _blatt(immo, wohnungen, hauptzaehler=True):
    gruppen = []
    if hauptzaehler:
        # Verträge der Immobilie sieht nur der Administrator
        gruppen.append({"titel": "Hauptzähler", "zaehler": _zaehler("immobilie_id", immo["id"], ist_admin())})
    for w in wohnungen:
        titel = w["bezeichnung"] + (f" · {w['haus']}" if w["haus"] else "")
        gruppen.append({"titel": titel, "zaehler": _zaehler("wohnung_id", w["id"], True)})
    gruppen = [x for x in gruppen if x["zaehler"]]
    adresse = [x for x in (" ".join(x for x in (immo["strasse"], immo["hausnummer"]) if x),
                           " ".join(x for x in (immo["plz"], immo["ort"]) if x)) if x]
    return {"immo": immo, "adresse": adresse, "gruppen": gruppen, "anzahl": sum(len(x["zaehler"]) for x in gruppen)}


@app.get("/ablesezettel")
def ablesezettel():
    """?immobilie=<id> bzw. ?wohnung=<id> begrenzt den Zettel, ?pdf=1 liefert ihn als PDF."""
    iid, wid = request.args.get("immobilie", type=int), request.args.get("wohnung", type=int)
    name = "Ablesezettel"
    if wid:
        w = wohnung_laden(wid)
        blaetter = [_blatt(immobilie_laden(w["immobilie_id"]), [w], hauptzaehler=False)]
        name += f" - {w['bezeichnung']}"
    else:
        immobilien = [immobilie_laden(iid)] if iid else sichtbare_immobilien()
        blaetter = [_blatt(i, wohnungen_der_immobilie(i["id"])) for i in immobilien]
        if iid:
            name += f" - {immobilien[0]['name']}"
    blaetter = [b for b in blaetter if b["gruppen"]]
    pdf = bool(request.args.get("pdf"))
    fusszeile = f"Erstellt mit {NAME}" + (f" · {URL}" if URL else "") if einstellung("brief_fusszeile", "1") == "1" else ""
    html = render_template("export/ablesezettel.html", blaetter=blaetter, heute=date.today(), fusszeile=fusszeile,
                           vorschau=not pdf)
    if not pdf:
        return html
    from weasyprint import HTML
    return send_file(io.BytesIO(HTML(string=html, base_url=request.url_root).write_pdf()), mimetype="application/pdf",
                     download_name=f"{dateien.ordnername(f'{name} {date.today()}')}.pdf")
