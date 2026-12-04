"""Demo-Daten für die Screenshots in README und Handbuch (nur erfundene Daten).

Aufruf aus dem Projektordner:
  docker run --rm -u 0 -v "$PWD:/t" -v "$PWD/screens:/out" -e STATIC_URL="file://$PWD/app/static/" nk-test python /t/design/screenshots-demo.py
Danach die HTML-Dateien in /out mit Chrome headless abfotografieren:
  --headless=new --hide-scrollbars --allow-file-access-from-files --force-device-scale-factor=2 --window-size=1366,1100
"""
import os, sys, tempfile, re
T = tempfile.mkdtemp(); os.environ["NK_DATA"] = T + "/d"; os.environ["NK_DOKUMENTE"] = T + "/k"; os.environ["NK_ERINNERUNG"] = "aus"; os.environ["NK_CSRF"] = "aus"; os.environ["NK_UPDATE_CHECK"] = "aus"
sys.path.insert(0, "/t/app")
from main import app
c = app.test_client()


def p(url, **kw):
    r = c.post(url, **kw)
    assert r.status_code in (200, 302), (url, r.status_code)
    return r


p("/einrichtung", data={"benutzername": "admin", "vorname": "Max", "name": "Vermieter", "passwort": "geheim123", "passwort2": "geheim123"})
p("/profil", data={"vorname": "Max", "name": "Vermieter", "strasse": "Musterweg", "hausnummer": "1", "plz": "12345", "ort": "Musterstadt", "email": ""})
p("/immobilien/neu", data={"name": "Musterhaus Lindenweg 7", "strasse": "Lindenweg", "hausnummer": "7", "plz": "12345", "ort": "Musterstadt",
                            "iban": "DE00 1234 5678 9000 0000 00", "schluessel": "flaeche"}, content_type="multipart/form-data")
for bez, fl in (("EG links", "68"), ("OG links", "68"), ("DG", "52")):
    p("/immobilien/1/wohnungen/neu", data={"bezeichnung": bez, "wohnflaeche": fl, "eigentuemer_id": "1", "wasser_nummer": "W-" + bez[:2]})
p("/wohnungen/1/mieter", data={"vorname": "Lea", "name": "Beispiel", "von": "2021-05-01", "vorauszahlung_monat": "210", "kaltmiete": "620", "kaution": "1.860"})
p("/wohnungen/2/mieter", data={"vorname": "Jonas", "name": "Probe", "von": "2023-09-01", "vorauszahlung_monat": "220", "kaltmiete": "640"})
p("/mieter/2/personen", data={"vorname": "Emma", "name": "Probe"})
p("/wohnungen/3/mieter", data={"vorname": "Paul", "name": "Muster", "von": "2025-03-01", "vorauszahlung_monat": "160", "kaltmiete": "480"})

# Wasserzähler je Wohnung
for zid, (a, b) in ((1, (310, 402)), (2, (512, 618)), (3, (88, 131))):
    p(f"/zaehler/{zid}/staende", data={"datum": "2024-12-31", "stand": str(a)})
    p(f"/zaehler/{zid}/staende", data={"datum": "2025-12-31", "stand": str(b)})

# Buchungen 2025 (Kostenart-IDs laut Standardliste)
c.get("/immobilien/1?jahr=2025")
for d, t, ka, betrag in (("2025-01-15", "Grundsteuer Q1–Q4", 7, "612,00"), ("2025-01-20", "Wohngebäudeversicherung", 4, "1.248,60"),
                         ("2025-01-20", "Haus- und Grundbesitzerhaftpflicht", 5, "96,00"), ("2025-02-10", "Schornsteinfeger", 14, "118,40"),
                         ("2025-03-31", "Müllgebühren", 11, "684,00"), ("2025-04-30", "Gartenpflege Frühjahr", 13, "340,00"),
                         ("2025-06-30", "Allgemeinstrom", 3, "214,30"), ("2025-11-30", "Straßenreinigung", 8, "156,00"),
                         ("2025-12-31", "Wasser / Abwasser", 10, "1.395,00"), ("2025-12-31", "Heizkosten laut Abrechnung", 1, "4.320,00")):
    p("/immobilien/1/buchungen", data={"datum": d, "text": t, "art": "ausgabe", "ziel": str(ka), "betrag": betrag, "bezahlt": "konto"})

# Verträge
p("/immobilien/1/vertraege", data={"art": "Gebäudeversicherung", "anbieter": "Muster Versicherung AG", "betrag": "1.248,60", "zahlweise": "jaehrlich",
                                   "beginn": "2019-01-01", "verlaengerung": "12", "frist": "3", "kostenart_id": "4", "erinnern": "on"})
p("/immobilien/1/vertraege", data={"art": "Strom (Allgemeinstrom)", "anbieter": "Stadtwerke Musterstadt", "betrag": "18", "zahlweise": "monatlich",
                                   "beginn": "2024-02-01", "ablauf": "2026-12-31", "verlaengerung": "12", "frist": "1", "erinnern": "on",
                                   "arbeitspreis": "31", "grundpreis": "9", "verbrauch": "420", "kostenart_id": "3", "seite": "immobilie"})
p("/immobilien/1/vertraege", data={"art": "Gartenpflege", "anbieter": "Grünservice Beispiel", "betrag": "340", "zahlweise": "jaehrlich",
                                   "beginn": "2022-04-01", "verlaengerung": "12", "frist": "3", "kostenart_id": "13"})

# Vorauszahlungen bestätigen
for wid, vz in ((1, "2.520"), (2, "2.640"), (3, "1.600")):
    p(f"/wohnungen/{wid}/vorauszahlungen", data={"vz_1": vz} if wid == 1 else {f"vz_{wid}": vz})

# Mietkonto Wohnung 2 (2026) mit Rückstand
d = {"jahr": "2026"}
for m, g, dt, n in ((1, "860", "2026-01-02", ""), (2, "860", "2026-02-03", ""), (3, "500", "2026-03-04", "Rest angekündigt"),
                    (4, "1220", "2026-04-02", "inkl. 360 € Rest März"), (5, "860", "2026-05-05", ""), (6, "0", "", "keine Zahlung, Erinnerung 12.06."),
                    (7, "860", "2026-07-03", ""), (8, "860", "2026-08-04", ""), (9, "430", "2026-09-03", "Teilzahlung"), (10, "860", "2026-10-02", "")):
    d.update({f"m{m}_gezahlt": g, f"m{m}_datum": dt, f"m{m}_notiz": n})
p("/mieter/2/mietkonto", data=d)

c.get("/")  # Meldungen abräumen
css = open("/t/app/static/style.css").read()
seiten = {
    "01_start": "/",
    "02_uebersicht": "/immobilien/1?jahr=2025",
    "03_buchungen": "/immobilien/1?jahr=2025&reiter=buchungen",
    "04_wohnung": "/wohnungen/3?jahr=2025",
    "05_brief": "/wohnungen/1/export/brief?partei=1&jahr=2025",
    "06_mietkonto": "/wohnungen/2?reiter=mietkonto&jahr=2026",
    "07_vertraege": "/immobilien/1?reiter=vertraege&jahr=2025",
    "08_zaehler": "/immobilien/1?reiter=zaehler&jahr=2025",
    "09_mietkonto_druck": "/mieter/2/mietkonto/druck?jahr=2026",
}
for name, url in seiten.items():
    r = c.get(url)
    assert r.status_code == 200, (url, r.status_code)
    h = r.get_data(as_text=True)
    open(f"/out/{name}.html", "w").write(re.sub(r'<link rel="stylesheet"[^>]*>', "<style>" + css + "</style>", h).replace('src="/static/', 'src="' + os.environ.get("STATIC_URL", "/static/")))
print("ok")
