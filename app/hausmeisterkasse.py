"""Hausmeisterkasse: Kleinbeträge, die der Hausmeister privat auslegt (Buchungen mit bezahlt = 'bar'), und ihre
Erstattung. Die Ausgaben sind ganz normale Buchungen und werden wie jede andere umgelegt; die Erstattung ist keine
neue Buchung (sonst stünden die Kosten doppelt in der Abrechnung), sondern nur das Datum „erstattet“ an den Buchungen.
Eine Erstattung = alle Auslagen mit demselben Erstattungsdatum."""
from datetime import date

from flask import flash, redirect, render_template, request, send_file, url_for

import dateien
from calc import de_num, parse_date, rund
from core import NAME, URL, admin_noetig, app, einstellung, exe, one, person_name, row, rows

AUSLAGE = "b.immobilie_id = ? AND b.art = 'ausgabe' AND b.bezahlt = 'bar'"


def hausmeister(immo):
    return one("SELECT * FROM benutzer WHERE id = ?", (immo["hausmeister_id"],)) if immo.get("hausmeister_id") else None


def auslagen(iid, offen=True, erstattet=None, ids=None):
    """Auslagen der Immobilie (alle Jahre): offene, die einer Erstattung (Datum) oder bestimmte (ids)."""
    sql = ("SELECT b.*, ka.name AS kostenart, d.mime, d.pfad, d.titel AS beleg_titel FROM buchung b "
           "LEFT JOIN kostenart ka ON ka.id = b.kostenart_id LEFT JOIN dokument d ON d.id = b.dokument_id WHERE " + AUSLAGE)
    args = [iid]
    if erstattet:
        sql += " AND b.erstattet = ?"
        args.append(erstattet)
    elif offen:
        sql += " AND b.erstattet IS NULL"
    if ids is not None:
        sql += f" AND b.id IN ({', '.join('?' * len(ids)) or 'NULL'})"
        args += list(ids)
    return rows(sql + " ORDER BY b.datum, b.id", args)


def kasse(immo, j):
    """Daten für den Reiter: offene Auslagen, bisherige Erstattungen, Kennzahlen."""
    offen = auslagen(immo["id"])
    erstattungen = rows("SELECT b.erstattet AS datum, COUNT(*) AS anzahl, SUM(b.betrag) AS summe FROM buchung b "
                        "WHERE " + AUSLAGE + " AND b.erstattet IS NOT NULL GROUP BY b.erstattet ORDER BY b.erstattet DESC",
                        (immo["id"],))
    return {"hausmeister": hausmeister(immo), "offen": offen, "summe": rund(sum(b["betrag"] for b in offen)),
            "ohne_beleg": sum(1 for b in offen if not b["dokument_id"]), "erstattungen": erstattungen,
            "erstattet_jahr": rund(sum(e["summe"] for e in erstattungen if e["datum"][:4] == str(j))),
            "letzte": erstattungen[0] if erstattungen else None, "vorlage": {}}


def reiter_sichtbar(immo):
    """Reiter nur, wenn ein Hausmeister eingetragen ist oder es schon Auslagen gibt (eigenes Haus ohne Hausmeister: nein)."""
    return bool(immo.get("hausmeister_id")) or bool(one("SELECT 1 FROM buchung b WHERE " + AUSLAGE, (immo["id"],)))


@app.post("/immobilien/<int:iid>/hausmeisterkasse/erstatten")
@admin_noetig
def kasse_erstatten(iid):
    row("SELECT id FROM immobilie WHERE id = ?", (iid,))
    ids = {int(x) for x in request.form.getlist("auslage") if x.isdigit()}
    datum = request.form.get("datum") or date.today().isoformat()
    if not parse_date(datum):
        raise ValueError("Bitte ein gültiges Datum für die Erstattung angeben.")
    liste = auslagen(iid, ids=ids)
    if not liste:
        raise ValueError("Bitte mindestens eine offene Auslage anhaken.")
    for b in liste:
        exe("UPDATE buchung SET erstattet = ? WHERE id = ?", (datum, b["id"]))
    flash(f"{len(liste)} Auslage(n) über {de_num(rund(sum(b['betrag'] for b in liste)))} € als erstattet am "
          f"{parse_date(datum):%d.%m.%Y} eingetragen. Die Erstattungsliste (PDF) steht unten unter „Erstattungen“.")
    return redirect(url_for("immobilie", iid=iid, reiter="kasse") + "#erstattungen")


@app.post("/immobilien/<int:iid>/hausmeisterkasse/rueckgaengig")
@admin_noetig
def kasse_rueckgaengig(iid):
    datum = request.form.get("datum", "")
    n = len(auslagen(iid, erstattet=datum)) if parse_date(datum) else 0
    if not n:
        raise ValueError("Zu diesem Datum gibt es keine Erstattung.")
    exe("UPDATE buchung SET erstattet = NULL WHERE immobilie_id = ? AND art = 'ausgabe' AND bezahlt = 'bar' "
        "AND erstattet = ?", (iid, datum))
    flash(f"Erstattung vom {parse_date(datum):%d.%m.%Y} zurückgenommen – {n} Auslage(n) sind wieder offen.")
    return redirect(url_for("immobilie", iid=iid, reiter="kasse"))


@app.get("/immobilien/<int:iid>/hausmeisterkasse/liste")
@admin_noetig
def kasse_liste(iid):
    """Erstattungsliste: ?datum=JJJJ-MM-TT (eine Erstattung) oder ohne Datum alle offenen Auslagen; ?pdf=1 als PDF
    mit den Belegen als Anlage."""
    immo = row("SELECT * FROM immobilie WHERE id = ?", (iid,))
    datum = request.args.get("datum", "")
    if datum and not parse_date(datum):
        raise ValueError("Ungültiges Datum.")
    liste = auslagen(iid, erstattet=datum or None)
    hm = hausmeister(immo)
    adresse = [x for x in (" ".join(x for x in (immo.get("strasse"), immo.get("hausnummer")) if x),
                           " ".join(x for x in (immo.get("plz"), immo.get("ort")) if x)) if x]
    d = {"immo": immo, "adresse": adresse, "hausmeister": person_name(hm) if hm else "", "liste": liste,
         "summe": rund(sum(b["betrag"] for b in liste)), "datum": parse_date(datum) if datum else None,
         "heute": date.today(), "ohne_beleg": sum(1 for b in liste if not b["dokument_id"]),
         "jahre": sorted({b["jahr"] for b in liste}),
         "fusszeile": (f"Erstellt mit {NAME}" + (f" · {URL}" if URL else "")
                       if einstellung("brief_fusszeile", "1") == "1" else "")}
    belege = list({b["dokument_id"]: b for b in liste if b["dokument_id"] and b["pfad"]}.values())
    html = render_template("export/hausmeisterkasse.html", d=d, vorschau=not request.args.get("pdf"),
                           mit_belegen=bool(belege))
    if not request.args.get("pdf"):
        return html
    from export import pdf_mit_anlagen
    titel = f"Erstattung {d['datum']:%Y-%m-%d}" if d["datum"] else f"Offene Auslagen {d['heute']:%Y-%m-%d}"
    name = dateien.ordnername(f"Hausmeisterkasse {titel} - {immo['name']}")
    return send_file(pdf_mit_anlagen(html, belege), mimetype="application/pdf", download_name=f"{name}.pdf",
                     as_attachment=bool(request.args.get("download")))


@app.route("/einstellungen/admin/hausmeisterkasse", methods=["GET", "POST"])
@admin_noetig
def hausmeisterkasse_admin():
    immobilien = rows("SELECT * FROM immobilie WHERE archiviert = 0 ORDER BY name COLLATE NATUERLICH")
    benutzer = rows("SELECT * FROM benutzer ORDER BY name COLLATE NATUERLICH, vorname")
    if request.method == "POST":
        erlaubt = {b["id"] for b in benutzer}
        for i in immobilien:
            wert = request.form.get(f"hm_{i['id']}", "")
            hid = int(wert) if wert.isdigit() and int(wert) in erlaubt else None
            exe("UPDATE immobilie SET hausmeister_id = ? WHERE id = ?", (hid, i["id"]))
        flash("Hausmeister gespeichert.")
        return redirect(url_for("hausmeisterkasse_admin"))
    return render_template("einstellungen/hausmeisterkasse.html", bereich="admin_hausmeister",
                           immobilien=immobilien, benutzer=benutzer)
