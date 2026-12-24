"""Anzeige der Liste „Bitte prüfen“: Fehler zuerst, Hinweise je Jahr ausblendbar, Startjahr der Prüfung je Immobilie
(immobilie.pruefen_ab) und Erinnerung an Offenes aus dem Vorjahr. Die Prüfpunkte selbst liefert immobilien.pruefungen()."""
from datetime import date

from flask import flash, redirect, request, url_for

from core import admin_noetig, app, exe, immobilie_laden, ist_admin, one, rows
from immobilien import berechnung, pruefungen


def aufbereiten(immo, j, punkte, startjahr=True):
    """{punkte, ausgeblendet, …} für das Makro pruefliste. Fehler lassen sich nicht ausblenden. startjahr=False (Export):
    auch Jahre vor dem Startjahr werden geprüft, denn dort wird gerade wirklich abgerechnet."""
    if startjahr and immo["pruefen_ab"] and j < immo["pruefen_ab"]:
        punkte = []
    weg = {r["text"] for r in rows("SELECT text FROM pruefung_ausgeblendet WHERE immobilie_id = ? AND jahr = ?", (immo["id"], j))}
    versteckt = [p for p in punkte if p["art"] == "hinweis" and p["text"] in weg]
    sichtbar = sorted((p for p in punkte if p not in versteckt), key=lambda p: p["art"] != "fehler")
    # Knopf „<Vorjahr> nicht mehr beachten“, solange kein Startjahr gewählt ist und es überhaupt ein Vorjahr gibt
    vorjahr = not immo["pruefen_ab"] and j <= date.today().year and one(
        "SELECT 1 FROM kosten WHERE immobilie_id = ? AND jahr = ?", (immo["id"], j - 1))
    return {"punkte": sichtbar, "ausgeblendet": versteckt, "iid": immo["id"], "jahr": j, "darf": ist_admin(),
            "vorjahr": bool(vorjahr)}


def vorjahr_offen(immo, j):
    """Ein Prüfpunkt, solange in der Liste des Vorjahres noch etwas steht (nur mit Startjahr und ab diesem)."""
    if not immo["pruefen_ab"] or not immo["pruefen_ab"] <= j - 1 < date.today().year:
        return []
    erg = berechnung(immo, j - 1)
    n = len(aufbereiten(immo, j - 1, pruefungen(immo, erg, set(erg["wohnungen"]), ganze_immobilie=True, j=j - 1))["punkte"])
    if not n:
        return []
    return [{"text": f"{j - 1} ist noch nicht fertig: {n} {'Punkt' if n == 1 else 'Punkte'} in der Liste „Bitte prüfen“ {j - 1}.",
             "art": "hinweis", "link": url_for("immobilie", iid=immo["id"], jahr=j - 1)}]


@app.post("/immobilien/<int:iid>/pruefliste")
@admin_noetig
def pruefliste_aendern(iid):
    immobilie_laden(iid)
    f = request.form
    j, text, aktion = int(f["jahr"]), f.get("text", ""), f.get("aktion")
    if aktion == "startjahr":
        exe("UPDATE immobilie SET pruefen_ab = ? WHERE id = ?", (j, iid))
        flash(f"Die Liste „Bitte prüfen“ beachtet jetzt erst Jahre ab {j}. Ändern kannst du das in den Stammdaten der Immobilie.")
    elif aktion == "einblenden":
        exe("DELETE FROM pruefung_ausgeblendet WHERE immobilie_id = ? AND jahr = ? AND text = ?", (iid, j, text))
    elif text:
        exe("INSERT OR IGNORE INTO pruefung_ausgeblendet (immobilie_id, jahr, text) VALUES (?, ?, ?)", (iid, j, text))
    ziel = f.get("next", "")
    if not ziel.startswith("/") or ziel.startswith("//"):
        ziel = url_for("immobilie", iid=iid)
    return redirect(ziel)
