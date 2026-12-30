"""Ende-zu-Ende-Test über den Flask-Testclient: Einrichtung bis PDF-Export."""
import io
import os
import re
import sys
import tempfile

TMP = tempfile.mkdtemp()
os.environ["NK_DATA"] = os.path.join(TMP, "data")
os.environ["NK_DOKUMENTE"] = os.path.join(TMP, "dokumente")
os.environ["NK_ERINNERUNG"] = "aus"  # keine Hintergrund-Prüfung im Test
os.environ["NK_UPDATE_CHECK"] = "aus"  # keine Abfrage bei GitHub (nur in test_update)
os.environ["NK_CSRF"] = "aus"  # CSRF-Feld nur in test_csrf, sonst müsste jeder POST es mitschicken
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from PIL import Image  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402

from main import app  # noqa: E402

app.config["TESTING"] = True


def pdf_datei(name="beleg.pdf"):
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    w.write(buf)
    buf.seek(0)
    return buf, name


def bild_datei(name="foto.jpg", fmt="JPEG", mode="RGB", size=(800, 600)):
    buf = io.BytesIO()
    Image.new(mode, size, (200, 100, 50, 128) if mode == "RGBA" else (200, 100, 50)).save(buf, fmt)
    buf.seek(0)
    return buf, name


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.request.path, r.get_data(as_text=True)[:2000])
    return r


def post(c, url, code=302, **kw):
    """POST und prüfen, dass keine Fehlermeldung (Flash „fehler“) entstanden ist."""
    r = ok(c.post(url, **kw), code)
    with c.session_transaction() as s:
        fehler = [m for kat, m in s.get("_flashes", []) if kat == "fehler"]
    assert not fehler, (url, fehler)
    return r


def test_gesamter_ablauf():
    c = app.test_client()
    assert c.get("/").headers["Location"].endswith("/einrichtung")
    assert ok(c.get("/health")).get_json()["status"] == "ok"  # Healthcheck ohne Anmeldung, auch vor der Einrichtung
    post(c, "/einrichtung", data={"benutzername": "admin", "vorname": "Max", "name": "Vermieter",
                                    "passwort": "geheim123", "passwort2": "geheim123"})
    post(c, "/profil", data={"vorname": "Max", "name": "Vermieter", "strasse": "Musterweg", "hausnummer": "1",
                               "plz": "12345", "ort": "Musterstadt", "email": "", "notizen": "Notiz",
                               "foto": bild_datei()}, content_type="multipart/form-data")

    # Immobilie mit Dokument anlegen
    r = c.post("/immobilien/neu", data={"name": "Lindenhof 7", "strasse": "Lindenhof", "hausnummer": "7",
                                        "plz": "12345", "ort": "Musterstadt", "iban": "de00 1234", "weg": "on",
                                        "dateien": pdf_datei("Grundsteuerbescheid.pdf"), "dok_jahr": "2025",
                                        "bereich": "mieter"}, content_type="multipart/form-data")
    ok(r, 302)
    assert os.path.exists(os.path.join(TMP, "dokumente", "Lindenhof 7", "2025", "Mieter", "Grundsteuerbescheid.pdf"))

    # Zwei Mietobjekte
    post(c, "/immobilien/1/wohnungen/neu", data={"bezeichnung": "EG", "wohnflaeche": "65", "mea": "86,13/1.000",
                                                   "eigentuemer_id": "1", "wasser_nummer": "W-1",
                                                   "umlageschluessel": "Heizung nach Verbrauch"})
    post(c, "/einstellungen/admin/wohnungen/neu", data={"bezeichnung": "OG", "wohnflaeche": "50", "mea": "60",
                                                          "mea_basis": "1.000", "immobilie_id": "",
                                                          "wasser_nummer": "W-2"})
    post(c, "/immobilien/1/wohnungen/neu", data={"vorhandene": "2"})

    # Mieter mit zweiter Person, Einzug 01.04.2025
    post(c, "/wohnungen/1/mieter", data={"vorname": "Noah", "name": "Gerber", "von": "2025-04-01",
                                           "vorauszahlung_monat": "150"})
    post(c, "/mieter/1/personen", data={"vorname": "Mia", "name": "Muster"})

    # Zählerstände Wasser (Zähler 1 = EG, Zähler 2 = OG)
    for zid, staende in ((1, [("2024-12-31", "100"), ("2025-03-31", "105"), ("2025-12-31", "130")]),
                         (2, [("2024-12-31", "0"), ("2025-12-31", "20")])):
        for d, s in staende:
            post(c, f"/zaehler/{zid}/staende", data={"datum": d, "stand": s})

    # Kosten 2025
    c.get("/immobilien/1?jahr=2025")
    ka = {k: i + 1 for i, k in enumerate(["Heizkosten", "Warmwasser", "Allgemeinstrom", "Gebäudeversicherung",
                                          "Haftpflichtversicherung", "Hausmeister", "Grundsteuer"])}
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-03-01", "text": "Versicherung", "art": "ausgabe",
                                               "ziel": ka["Gebäudeversicherung"], "betrag": "1.000,00", "bezahlt": "konto"})
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-12-01", "text": "Stadtwerke", "art": "ausgabe",
                                               "ziel": "10", "betrag": "500", "bezahlt": "konto"})
    post(c, "/wohnungen/1/kosten", data={"kostenart_id": ka["Heizkosten"], "betrag": "712,37", "mv_id": "1"})
    post(c, "/wohnungen/1/kosten", data={"kostenart_id": ka["Grundsteuer"], "betrag": "103,54"})

    # Kosten bearbeiten: erst nach Klick auf den Stift sind die Felder offen
    assert 'form="k1"' not in ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert 'name="notiz" form="k1"' in ok(c.get("/immobilien/1?bearbeiten=1")).get_data(as_text=True)
    html = ok(c.get("/wohnungen/1?bearbeiten=3")).get_data(as_text=True)
    assert 'name="mv_id" form="k3"' in html
    assert "/immobilien/1?bearbeiten=1#kosten" in html  # Gebäudekosten: Stift führt zur Immobilie
    post(c, "/kosten/1", data={"kostenart_id": ka["Gebäudeversicherung"], "betrag": "9", "schluessel": "mea",
                               "notiz": "Police 2025\nZweite Zeile"})  # Betrag der Gebäudekosten kommt nur aus den Buchungen
    post(c, "/kosten/4", data={"kostenart_id": ka["Grundsteuer"], "betrag": "103,54", "mv_id": "", "notiz": "Bescheid"})
    assert "Police 2025" in ok(c.get("/immobilien/1")).get_data(as_text=True)

    html = ok(c.get("/wohnungen/1")).get_data(as_text=True)
    assert "Gerber" in html and "Noah Gerber, Mia Muster" in html
    assert "1.350,00" in html  # Soll-Vorauszahlung 9 × 150 als Platzhalter
    # Prüfliste: Vorauszahlung nur vorgeschlagen; Gebäudekosten nicht vollständig verteilt (OG noch nicht zugeordnet)
    assert "Bitte prüfen" in html and "noch nicht gespeichert" in html
    assert "Heizkosten ist direkt für Noah Gerber, Mia Muster (100 %) eingetragen" in html  # Mieter nur 9 Monate
    immo_html = ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert "keinem Mietobjekt zugeordnet" in immo_html and "Summe MEA" in immo_html
    assert "Trotzdem speichern" in ok(c.get("/wohnungen/1/export?partei=1")).get_data(as_text=True)

    # Brief prüfen: Grundsteuer 75 %, Heizkosten 100 %
    brief = ok(c.get("/wohnungen/1/export/brief?partei=1")).get_data(as_text=True)
    assert "77,66 €" in brief and "712,37 €" in brief and "75 %" in brief
    assert "Erstellt mit Immobilienverwalter" in brief  # Fußzeile standardmäßig an
    # eigenes Konto beim Mietobjekt gilt nur für die Mieter-Abrechnung, die Eigentümer-Abrechnung zahlt aufs Konto der Immobilie
    post(c, "/einstellungen/admin/wohnungen/1", data={"bezeichnung": "EG", "wohnflaeche": "65", "mea": "86,13/1.000",
                                                        "immobilie_id": "1", "eigentuemer_id": "1",
                                                        "umlageschluessel": "Heizung nach Verbrauch",
                                                        "iban": "DE89 3704 0044 0532 0130 00", "bank": "Meine Bank"})
    post(c, "/wohnungen/1/vorauszahlungen", data={"vz_1": "0"})  # Nachzahlung, damit die Bankverbindung im Brief steht
    assert "DE89 3704 0044 0532 0130 00" in ok(c.get("/wohnungen/1/export/brief?partei=1")).get_data(as_text=True)
    eig_brief = ok(c.get("/wohnungen/1/export/brief?partei=eigentuemer")).get_data(as_text=True)
    assert "DE89" not in eig_brief and "DE00 1234" in eig_brief
    from export import girocode, sepa_text
    assert sepa_text("Gartenstraße 5, Klara Krämer & Söhne") == "Gartenstrasse 5, Klara Kraemer Soehne"
    assert girocode("Max", "DE89 3704 0044 0532 0130 00", 162.43, "Nebenkosten").startswith("<svg")
    assert girocode("Max", "", 162.43, "x") is None and girocode("Max", "DE89", 0, "x") is None
    assert "Max Vermieter, Musterweg 1, 12345 Musterstadt" in brief
    assert "Nachzahlung" in brief or "Gutschrift" in brief

    post(c, "/wohnungen/1/vorauszahlungen", data={"vz_1": "1.350", "vz_eigentuemer": "500"})
    html = ok(c.get("/wohnungen/1")).get_data(as_text=True)
    assert "noch nicht gespeichert" not in html and "Eigentümer-Abrechnung (WEG)" in html
    # ohne WEG keine Eigentümer-Abrechnung, nur die Übersicht
    post(c, "/immobilien/1/stammdaten", data={"name": "Lindenhof 7", "strasse": "Lindenhof", "hausnummer": "7",
                                              "plz": "12345", "ort": "Musterstadt", "iban": "DE00 1234"})
    html = ok(c.get("/wohnungen/1")).get_data(as_text=True)
    assert "Eigentümer-Abrechnung (WEG)" not in html and "Der Eigentümer trägt selbst" in html
    post(c, "/immobilien/1/stammdaten", data={"name": "Lindenhof 7", "strasse": "Lindenhof", "hausnummer": "7",
                                              "plz": "12345", "ort": "Musterstadt", "iban": "DE00 1234", "weg": "on"})

    # Standard-Umlageschlüssel einer Immobilie gilt für Gebäudekosten, die aus einer Buchung neu entstehen
    post(c, "/immobilien/neu", data={"name": "Haus Test", "schluessel": "einheiten"})
    post(c, "/immobilien/2/buchungen", data={"datum": "2025-05-01", "text": "Versicherung", "art": "ausgabe",
                                               "ziel": ka["Gebäudeversicherung"], "betrag": "10", "bezahlt": "konto"})
    assert "<td>Wohneinheiten</td>" in ok(c.get("/immobilien/2")).get_data(as_text=True)
    # Archivieren blendet aus, Wiederherstellen holt zurück
    post(c, "/immobilien/2/wohnungen/neu", data={"bezeichnung": "Versehen", "wohnflaeche": "40"})
    post(c, "/immobilien/2/archiv", data={"archiviert": "1"})
    assert "Haus Test" not in ok(c.get("/")).get_data(as_text=True)
    assert "Haus Test" in ok(c.get("/archiv")).get_data(as_text=True)
    post(c, "/immobilien/2/archiv", data={"archiviert": "0"})
    assert "Archiv (" not in ok(c.get("/")).get_data(as_text=True)
    # Löschen entfernt die Immobilie samt Mietobjekten
    assert "Mietobjekt löschen" in ok(c.get("/wohnungen/3?reiter=stammdaten")).get_data(as_text=True)
    post(c, "/immobilien/2/loeschen")
    ok(c.get("/immobilien/2"), 404)
    ok(c.get("/einstellungen/admin/wohnungen/3"), 404)

    # Dokument in den Mieterordner
    post(c, "/immobilien/1/dokumente", data={"wohnung_id": "1", "dok_wohnung_id": "1", "dok_jahr": "2025",
                                               "bereich": "mieterordner", "mv_id": "1", "kostenart_id": "1",
                                               "dateien": bild_datei("Heizkosten.jpg")},
              content_type="multipart/form-data")
    assert os.path.exists(os.path.join(TMP, "dokumente", "Lindenhof 7", "2025", "Mieter", "001 - Gerber",
                                       "Heizkosten.jpg"))

    # Alle Seiten rendern
    for url in ["/", "/immobilien/1", "/wohnungen/1", "/wohnungen/2", "/immobilien/1/wohnungen/neu",
                "/wohnungen/1/export?partei=1", "/wohnungen/1/export?partei=eigentuemer",
                "/wohnungen/1/export/brief?partei=eigentuemer", "/einstellungen/vermieter",
                "/einstellungen/admin/vermieter/neu", "/einstellungen/admin/vermieter/1",
                "/einstellungen/admin/wohnungen", "/einstellungen/admin/wohnungen/1", "/einstellungen/admin/wohnungen/neu",
                "/einstellungen/admin/kostenarten", "/einstellungen/admin/ablage", "/einstellungen/info", "/einstellungen/admin/logo", "/einstellungen/admin/smtp",
                "/profil", "/profil/immobilien", "/profil/passwort", "/immobilien/neu", "/benutzer/1/foto",
                "/dokumente/1", "/dokumente/2"]:
        ok(c.get(url))

    # PDF mit beiden Anlagen
    r = post(c, "/wohnungen/1/export/pdf", 200, data={"partei": "1", "dokumente": ["1", "2"], "aktion": "speichern"})
    assert r.mimetype == "application/pdf" and "attachment" in r.headers["Content-Disposition"]
    assert len(PdfReader(io.BytesIO(r.data)).pages) == 4  # Brief (2 Seiten) + PDF-Beleg + JPG-Beleg
    r = post(c, "/wohnungen/1/export/pdf", 200, data={"partei": "eigentuemer", "aktion": "vorschau"})
    assert "inline" in r.headers.get("Content-Disposition", "inline")

    # Belege und Buchungen: mehrere Belege je Kostenart, Einnahmen mindern, Rücklage wird nicht umgelegt
    import sqlite3
    dbcon = sqlite3.connect(os.path.join(TMP, "data", "nebenkosten.sqlite"))

    def kosten(kostenart_id):
        r = dbcon.execute("SELECT betrag FROM kosten WHERE immobilie_id = 1 AND jahr = 2025 AND wohnung_id IS NULL "
                          "AND kostenart_id = ?", (kostenart_id,)).fetchall()
        return [x[0] for x in r]

    garten, hausmeister, zufuehrung = 13, 6, 20  # Zuführung: von Migration 12 angelegt
    c.get("/immobilien/1?jahr=2025")
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-09-19", "text": "Esso, Rasenmäher", "art": "ausgabe",
                                               "ziel": garten, "betrag": "18,01", "bezahlt": "bar"})
    r = post(c, "/immobilien/1/buchungen", data={"datum": "2025-11-24", "text": "Obi", "art": "ausgabe", "ziel": garten,
                                                   "betrag": "17,97", "bezahlt": "bar", "beleg": pdf_datei("Obi.pdf")},
             content_type="multipart/form-data")
    assert r.headers["Location"].endswith("reiter=buchungen&neu=1")
    assert os.path.exists(os.path.join(TMP, "dokumente", "Lindenhof 7", "2025", "Vermieter", "Obi.pdf"))
    assert kosten(garten) == [35.98]
    html = ok(c.get("/immobilien/1?reiter=buchungen&neu=1")).get_data(as_text=True)
    assert "offen</small>" in html and "zusammen 35,98 €" in html
    assert "aus 2 Buchungen" in ok(c.get("/immobilien/1")).get_data(as_text=True)  # Übersicht: Gebäudekosten
    assert 'value="2025-11-24" required autofocus' in html and f'<option value="{garten}" selected>' in html
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-12-10", "text": "Gutschrift", "art": "einnahme",
                                               "ziel": garten, "betrag": "5,98", "bezahlt": "konto"})
    assert kosten(garten) == [30.0]
    post(c, "/buchungen/3/erstattet")
    post(c, "/buchungen/4", data={"datum": "2025-11-24", "text": "Obi", "art": "ausgabe", "ziel": hausmeister,
                                  "betrag": "17,97", "bezahlt": "bar", "erstattet": "2025-12-01"})
    assert kosten(garten) == [12.03] and kosten(hausmeister) == [17.97]
    assert "offen</small>" not in ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    post(c, "/buchungen/3/loeschen")
    post(c, "/buchungen/5/loeschen")
    assert kosten(garten) == []  # ohne Buchungen fällt die Kostenposition weg
    # Belegdatum aus einem anderen Jahr: nach Rückfrage (Feld buchungsjahr) landet die Buchung dort, die Ansicht wechselt mit
    r = post(c, "/immobilien/1/buchungen", data={"datum": "2026-07-06", "text": "Tanken", "art": "ausgabe", "ziel": garten,
                                                 "betrag": "23,75", "bezahlt": "konto", "buchungsjahr": "2026"})
    assert "jahr=2026" in r.headers["Location"]
    tanken = dbcon.execute("SELECT id, jahr FROM buchung WHERE text = 'Tanken'").fetchone()
    assert tanken[1] == 2026 and kosten(garten) == []
    c.get("/immobilien/1?jahr=2025")
    post(c, f"/buchungen/{tanken[0]}", data={"datum": "2026-07-06", "text": "Tanken", "art": "ausgabe", "ziel": garten,
                                             "betrag": "23,75", "bezahlt": "konto", "buchungsjahr": "2025"})
    assert kosten(garten) == [23.75]  # bewusst im Jahr 2025 gelassen (z. B. Rechnung fürs Vorjahr)
    html = ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    assert "nicht 2025" in html and "Summe Ausgaben" in html
    # im Jahr 2026 erscheint ein Hinweis mit „nach 2026 holen“; ein Klick verschiebt die Buchung samt Gebäudekosten
    assert "→ 2026</button>" in html
    html = ok(c.get("/immobilien/1?jahr=2026&reiter=buchungen")).get_data(as_text=True)
    assert "1 Buchung mit Datum in 2026 steht in einem anderen Jahr" in html and "nach 2026 holen" in html
    post(c, f"/buchungen/{tanken[0]}/jahr")
    assert kosten(garten) == [] and dbcon.execute("SELECT jahr FROM buchung WHERE id = ?", (tanken[0],)).fetchone()[0] == 2026
    assert "nach 2026 holen" not in ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    c.get("/immobilien/1?jahr=2025")
    post(c, f"/buchungen/{tanken[0]}/loeschen")
    assert kosten(garten) == []
    # Erhaltungsrücklage: Zuführung über die Kostenart, PV-Einnahme hinein, Energieausweise heraus
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-12-31", "text": "Zuführung", "art": "ausgabe",
                                               "ziel": zufuehrung, "betrag": "1.900,00", "bezahlt": "konto"})
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-06-30", "text": "PV-Anlage", "art": "einnahme",
                                               "ziel": "ruecklage", "betrag": "700", "bezahlt": "konto"})
    post(c, "/immobilien/1/buchungen", data={"datum": "2025-05-09", "text": "Energieausweise", "art": "ausgabe",
                                               "ziel": "ruecklage", "betrag": "800,00", "bezahlt": "konto"})
    html = ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert "Der Anfangsbestand fehlt" in html
    r = post(c, "/immobilien/1/ruecklage", data={"anfang": "10.000,00"})
    assert r.headers["Location"].endswith("reiter=ruecklage")
    assert "Der Anfangsbestand fehlt" not in ok(c.get("/immobilien/1")).get_data(as_text=True)
    html = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "11.800,00 €" in html  # 10.000 + 1.900 + 700 − 800
    eig_brief = ok(c.get("/wohnungen/1/export/brief?partei=eigentuemer")).get_data(as_text=True)
    assert "Erhaltungsrücklage 2025" in eig_brief and "11.800,00 €" in eig_brief
    assert "1.016,33 €" in eig_brief  # Anteil 86,13/1.000 MEA
    assert "Energieausweise" in eig_brief and "Zuführung Erhaltungsrücklage" in eig_brief
    mieter_brief = ok(c.get("/wohnungen/1/export/brief?partei=1")).get_data(as_text=True)
    assert "Erhaltungsrücklage" not in mieter_brief and "Energieausweise" not in mieter_brief
    # Export-Auswahl: Belegliste als Zusatzseite, Rücklage abwählbar; Mieter sehen nur umlagefähige Belege
    seite = ok(c.get("/wohnungen/1/export?partei=eigentuemer")).get_data(as_text=True)
    assert "Belegliste 2025" in seite
    # Beleg der Buchung „Obi“ (jetzt Hausmeister, umlagefähig): Eigentümer vorausgewählt, Mieter nur zur Auswahl
    assert re.search(r'value="3" checked>\s*<span>Obi<br><small class="leise">Beleg zur Buchung', seite)
    assert re.search(r'value="3" >\s*<span>Obi<br>', ok(c.get("/wohnungen/1/export?partei=1")).get_data(as_text=True))
    html = ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    assert "5 von 6 Buchungen ohne Beleg" in html and html.count(">fehlt<") == 5

    def pdf_text(daten):
        r = post(c, "/wohnungen/1/export/pdf", 200, data={**daten, "aktion": "speichern"})
        seiten = PdfReader(io.BytesIO(r.data)).pages
        return len(seiten), " ".join(x.extract_text() for x in seiten)

    n, text = pdf_text({"partei": "eigentuemer", "teile": ["ruecklage", "belegliste"]})
    assert n == 3 and "Belegliste 2025" in text and "Energieausweise" in text and "Summe Gebäudeversicherung" in text
    n, text = pdf_text({"partei": "eigentuemer"})
    assert n == 2 and "Erhaltungsrücklage 2025" not in text
    n, text = pdf_text({"partei": "1", "teile": ["belegliste"]})
    assert n == 3 and "Versicherung" in text and "Energieausweise" not in text and "Zuführung" not in text

    # Vorjahr übernehmen in 2026, Rücklage wird fortgeschrieben
    c.get("/immobilien/1?jahr=2026")
    post(c, "/immobilien/1/vorjahr")
    html = ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert "Gebäudeversicherung" in html
    html = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "11.800,00 €" in html and "aus 2025 fortgeschrieben" in html
    # Rücklage als Kontoblatt: Einträge direkt im Reiter, mit Kommentar, bearbeitbar und löschbar
    r = post(c, "/immobilien/1/buchungen", data={"reiter": "ruecklage", "rl_art": "zufuehrung", "datum": "2026-01-31",
                                                 "text": "Bausparrate Januar", "notiz": "Vertrag 4711", "betrag": "100",
                                                 "bezahlt": "konto"})
    assert r.headers["Location"].endswith("reiter=ruecklage&neu=1")
    post(c, "/immobilien/1/buchungen", data={"reiter": "ruecklage", "rl_art": "einnahme", "datum": "2026-03-01",
                                               "text": "Zinsen", "betrag": "5", "bezahlt": "konto"})
    post(c, "/immobilien/1/buchungen", data={"reiter": "ruecklage", "rl_art": "entnahme", "datum": "2026-04-01",
                                               "text": "Dachrinne", "betrag": "50", "bezahlt": "bar"})
    html = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "Vertrag 4711" in html and "11.855,00 €" in html  # 11.800 + 100 + 5 − 50
    assert "11.900,00 €" in html and "11.905,00 €" in html  # laufender Stand
    zufuehrung_2026 = dbcon.execute("SELECT id, kostenart_id, kosten_id FROM buchung WHERE text = 'Bausparrate Januar'").fetchone()
    assert zufuehrung_2026[1] == zufuehrung and zufuehrung_2026[2]  # läuft über die Rücklage-Kostenart, wird umgelegt
    bid = zufuehrung_2026[0]
    assert 'name="rl_art"' in ok(c.get(f"/immobilien/1?reiter=ruecklage&buchung={bid}")).get_data(as_text=True)
    r = post(c, f"/buchungen/{bid}", data={"reiter": "ruecklage", "rl_art": "zufuehrung", "ziel": str(zufuehrung),
                                           "datum": "2026-01-31", "text": "Bausparrate Januar", "notiz": "geändert",
                                           "betrag": "120", "bezahlt": "konto"})
    assert r.headers["Location"].endswith("reiter=ruecklage")
    html = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "geändert" in html and "11.875,00 €" in html
    post(c, "/immobilien/1/ruecklage", data={"anfang": "100", "notiz": "Testeintrag"})
    html = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "Testeintrag" in html and "175,00 €" in html  # 100 + 120 + 5 − 50
    post(c, "/immobilien/1/ruecklage", data={"anfang": ""})  # eingetragenen Anfangsbestand wieder entfernen
    assert "11.875,00 €" in ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    post(c, f"/buchungen/{bid}/loeschen", data={"reiter": "ruecklage"})
    # Konten: Stände zum Stichtag, Jahr aus dem Datum, Abgleich mit der Rücklage, bearbeiten und löschen
    post(c, "/immobilien/1/konten", data={"name": "Tagesgeld", "ruecklage": "on"})
    post(c, "/immobilien/1/konten", data={"name": "Girokonto", "iban": "de00 9999"})
    tg, giro = [x[0] for x in dbcon.execute("SELECT id FROM konto ORDER BY id")]
    post(c, "/immobilien/1/kontostaende", data={"konto_id": tg, "datum": "2025-12-31", "betrag": "11.000"})
    r = post(c, "/immobilien/1/kontostaende", data={"konto_id": tg, "datum": "2026-12-31", "betrag": "11.755",
                                                    "notiz": "Auszug 12"})
    assert "jahr=2026" not in r.headers["Location"]  # Ansicht steht schon auf 2026
    post(c, "/immobilien/1/kontostaende", data={"konto_id": giro, "datum": "2026-12-31", "betrag": "2.000"})
    html = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "Auszug 12" in html and "13.755,00 €" in html and "+ 755,00 €" in html and "stimmt überein" in html  # Rücklage 11.755
    sid = dbcon.execute("SELECT id FROM kontostand WHERE notiz = 'Auszug 12'").fetchone()[0]
    post(c, f"/kontostaende/{sid}", data={"datum": "2026-12-31", "betrag": "11.780", "notiz": "korrigiert"})
    assert "Differenz 25,00 €" in ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    r = post(c, f"/kontostaende/{sid}", data={"datum": "2025-06-30", "betrag": "11.780", "notiz": "korrigiert"})
    assert "jahr=2025" in r.headers["Location"]  # falsches Jahr erkannt, Ansicht springt mit
    c.get("/immobilien/1?jahr=2026")
    post(c, f"/kontostaende/{sid}/loeschen")
    post(c, f"/konten/{giro}", data={"name": "Girokonto WEG"})
    post(c, f"/konten/{giro}/loeschen")
    assert dbcon.execute("SELECT name FROM konto").fetchall() == [("Tagesgeld",)]
    # Ohne Anfangsbestand: kein Alarm, sondern Übernahme der Kontostände vom 31.12. des Vorjahres als Anfangsbestand
    c.get("/immobilien/1?jahr=2027")
    seite = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "noch kein Anfangsbestand" not in seite  # 2027 wird aus 2026 fortgeschrieben
    dbcon.execute("DELETE FROM ruecklage_bestand")
    dbcon.commit()
    seite = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "noch kein Anfangsbestand" in seite and "bitte Buchungen und Kontostände prüfen" not in seite
    assert "aus den Kontoständen übernehmen (11.000,00 €)" in seite
    post(c, "/immobilien/1/ruecklage", data={"anfang": "11.000,00", "notiz": "Summe der Rücklage-Konten am 31.12.2026"})
    seite = ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    assert "Summe der Rücklage-Konten am 31.12.2026" in seite and "noch kein Anfangsbestand" not in seite
    c.get("/immobilien/1?jahr=2026")
    assert not dbcon.execute("SELECT 1 FROM kontostand WHERE konto_id = ?", (giro,)).fetchone()
    assert "geändert" not in ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)
    # Daueraufträge: gelten nur für ein Jahr; je Jahr eine Buchung mit Rechenweg; Betragswechsel über zwei Aufträge
    c.get("/immobilien/1?jahr=2026")

    def fehlermeldung(url, daten):
        ok(c.post(url, data=daten), 302)
        with c.session_transaction() as sitzung:
            return " ".join(m for kat, m in sitzung.pop("_flashes", []) if kat == "fehler")

    assert "nur für ein Jahr" in fehlermeldung("/immobilien/1/dauerauftraege", {
        "text": "Hausmeister", "art": "ausgabe", "ziel": hausmeister, "betrag": "170", "rhythmus": "monat",
        "von": "2025-01-01", "bis": "2026-06-30"})
    post(c, "/immobilien/1/dauerauftraege", data={"text": "Hausmeister", "art": "ausgabe", "ziel": hausmeister,
                                                  "betrag": "170", "rhythmus": "monat", "von": "2026-01-01", "bis": "2026-06-30"})
    post(c, "/immobilien/1/dauerauftraege", data={"text": "Hausmeister", "art": "ausgabe", "ziel": hausmeister,
                                                  "betrag": "180", "rhythmus": "monat", "von": "2026-07-01"})  # bis = 31.12.
    post(c, "/immobilien/1/dauerauftraege", data={"text": "Rücklage-Anteil", "art": "ausgabe", "ziel": zufuehrung,
                                                  "betrag": "480", "rhythmus": "quartal", "von": "2026-02-15"})
    seite = ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    assert "6 × 170,00 €<br><strong>= 1.020,00 €" in seite and "6 × 180,00 €<br><strong>= 1.080,00 €" in seite
    assert "4 × 480,00 €<br><strong>= 1.920,00 €" in seite and "für 2026 buchen" in seite
    post(c, "/immobilien/1/dauerauftraege/buchen")

    def kosten26(ka):
        return [x[0] for x in dbcon.execute("SELECT betrag FROM kosten WHERE immobilie_id = 1 AND jahr = 2026 "
                                           "AND wohnung_id IS NULL AND kostenart_id = ?", (ka,))]
    assert kosten26(hausmeister) == [2100.0] and kosten26(zufuehrung) == [1920.0]  # 6×170 + 6×180; 4×480
    seite = ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    assert seite.count("gebucht ✓") == 3 and "für 2026 buchen" not in seite
    assert "Hausmeister 2026" in seite and "Dauerauftrag)" in seite
    # Jahresbuchung von Hand geändert → Hinweis und „angleichen“
    b_id, da_id = dbcon.execute("SELECT id, dauerauftrag_id FROM buchung WHERE text = 'Rücklage-Anteil 2026'").fetchone()
    post(c, f"/buchungen/{b_id}", data={"datum": "2026-11-15", "text": "Rücklage-Anteil 2026", "art": "ausgabe",
                                        "ziel": zufuehrung, "betrag": "1.440", "bezahlt": "konto", "notiz": "ein Quartal fehlt"})
    seite = ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    assert "gebucht 1.440,00 €" in seite and "angleichen" in seite
    assert "1.440,00 €" in ok(c.get("/immobilien/1?reiter=ruecklage")).get_data(as_text=True)  # Zuführung im Kontoblatt
    post(c, f"/dauerauftraege/{da_id}/angleichen")
    assert kosten26(zufuehrung) == [1920.0]
    # 2027: nichts läuft weiter; Übernahme aus dem Vorjahr kopiert mit verschobenen Daten, aber nur einmal
    seite = ok(c.get("/immobilien/1?jahr=2027&reiter=buchungen")).get_data(as_text=True)
    assert "180,00 €" not in seite and "3 Dauerauftrag/-aufträge aus 2026 übernehmen" in seite
    post(c, "/immobilien/1/dauerauftraege/vorjahr")
    assert dbcon.execute("SELECT von, bis FROM dauerauftrag WHERE jahr = 2027 AND betrag = 180").fetchone() == \
        ("2027-07-01", "2027-12-31")
    assert "schon Daueraufträge" in fehlermeldung("/immobilien/1/dauerauftraege/vorjahr", {})
    dbcon.execute("DELETE FROM dauerauftrag WHERE jahr = 2027")
    dbcon.commit()
    c.get("/immobilien/1?jahr=2026")
    post(c, f"/dauerauftraege/{da_id}/loeschen")
    assert kosten26(zufuehrung) == [1920.0]  # Buchung bleibt
    assert 'class="info"' in ok(c.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)

    # Hausgeld als Buchung: eigene WEG mit drei Wohnungen eines Eigentümers und einer Wohnung eines zweiten
    post(c, "/immobilien/neu", data={"name": "Hausgeld-Test", "weg": "on"})
    hid = dbcon.execute("SELECT id FROM immobilie WHERE name = 'Hausgeld-Test'").fetchone()[0]
    for bez in ("W1", "W2", "W3"):
        post(c, f"/immobilien/{hid}/wohnungen/neu", data={"bezeichnung": bez, "wohnflaeche": "50", "mea": "250/1000",
                                                         "eigentuemer_id": "1"})
    post(c, f"/immobilien/{hid}/wohnungen/neu", data={"bezeichnung": "W4", "wohnflaeche": "50", "mea": "250/1000",
                                                     "eigentuemer_id": "neu", "neu_name": "Zweit"})
    w1, w2, w3, w4 = [x[0] for x in dbcon.execute("SELECT id FROM wohnung WHERE immobilie_id = ? ORDER BY bezeichnung",
                                                  (hid,))]
    zweit = dbcon.execute("SELECT eigentuemer_id FROM wohnung WHERE id = ?", (w4,)).fetchone()[0]
    c.get(f"/immobilien/{hid}?jahr=2026")
    seite = ok(c.get(f"/immobilien/{hid}?reiter=buchungen")).get_data(as_text=True)
    assert 'value="e1"' in seite and f'value="w{w4}"' in seite and f'value="e{zweit}"' not in seite  # „alle“ nur bei mehreren
    assert "Hausgeld der Eigentümer: unter „Buchung erfassen“" in seite and "Bei keinem Mietobjekt ist ein Eigentümer" not in seite
    # 100 € für alle drei Wohnungen: cent-genau 33,34 + 33,33 + 33,33; Art wird immer „Einnahme“
    post(c, f"/immobilien/{hid}/buchungen", data={"datum": "2026-01-05", "text": "Hausgeld Januar", "art": "ausgabe",
                                                  "ziel": "e1", "betrag": "100", "bezahlt": "konto"})
    # monatliches Hausgeld per Dauerauftrag, einzeln gebucht: 12 × 450 € für alle drei, 12 × 200 € für W4
    post(c, f"/immobilien/{hid}/dauerauftraege", data={"text": "Hausgeld Eigentümer 1", "art": "einnahme", "ziel": "e1",
                                                       "betrag": "450", "rhythmus": "monat", "einzeln": "on",
                                                       "von": "2026-01-05"})
    post(c, f"/immobilien/{hid}/dauerauftraege", data={"text": "Hausgeld Zweit", "art": "einnahme", "ziel": f"w{w4}",
                                                       "betrag": "200", "rhythmus": "monat", "einzeln": "on",
                                                       "von": "2026-01-01"})
    post(c, f"/immobilien/{hid}/dauerauftraege/buchen")
    assert dbcon.execute("SELECT COUNT(*), SUM(betrag) FROM buchung WHERE immobilie_id = ? AND dauerauftrag_id IS NOT NULL",
                         (hid,)).fetchone() == (24, 7800.0)  # 12 × 450 + 12 × 200
    assert dbcon.execute("SELECT DISTINCT art FROM buchung WHERE immobilie_id = ?", (hid,)).fetchall() == [("einnahme",)]
    seite = ok(c.get(f"/immobilien/{hid}?reiter=buchungen")).get_data(as_text=True)
    assert seite.count("gebucht ✓") == 2 and "Hausgeld Eigentümer 1 03/2026" in seite
    from immobilien import hausgeld_aus_buchungen
    with app.test_request_context():
        hg = hausgeld_aus_buchungen(hid, 2026)[0]
    assert sorted(hg[w]["betrag"] for w in (w1, w2, w3)) == [1833.33, 1833.33, 1833.34]  # 12 × 150 + 100/3
    assert round(sum(hg[w]["betrag"] for w in (w1, w2, w3)), 2) == 5500.0 and hg[w4]["betrag"] == 2400.0
    assert hg[w1]["anzahl"] == 13 and hg[w4]["anzahl"] == 12
    # Hausgeld-Tabelle übernimmt die Summen, von Hand nicht mehr änderbar; Eigentümer-Brief zeigt die Jahressumme
    seite = ok(c.get(f"/immobilien/{hid}")).get_data(as_text=True)
    assert "aus 13 Buchungen" in seite and f'name="hg_{w1}"' not in seite and "2.400,00 €" in seite
    assert ">fehlt<" not in ok(c.get(f"/immobilien/{hid}?reiter=buchungen")).get_data(as_text=True)
    post(c, f"/immobilien/{hid}/hausgeld", data={f"hg_{w4}": "1"})  # wird ignoriert
    assert "2.400,00 €" in ok(c.get(f"/wohnungen/{w4}/export/brief?partei=eigentuemer")).get_data(as_text=True)
    assert "aus 12 Buchungen" in ok(c.get(f"/wohnungen/{w4}")).get_data(as_text=True)
    # Hausgeld gehört weder in die Rücklage noch in Belegliste oder Anlagen
    assert "Hausgeld" not in ok(c.get(f"/immobilien/{hid}?reiter=ruecklage")).get_data(as_text=True).split("<h3")[0] \
        .split("</thead>")[-1]
    assert "Belegliste" not in ok(c.get(f"/wohnungen/{w1}/export?partei=eigentuemer")).get_data(as_text=True)
    # Filter und Suche
    def zeilen(params):
        html_ = ok(c.get(f"/immobilien/{hid}?reiter=buchungen&{params}")).get_data(as_text=True)
        tbody = html_.split("<tbody>")[1].split("</tbody>")[0]
        return len(re.findall(r'<tr(?: class="weitere" hidden)? id="b-\d+">', tbody))
    assert zeilen("") == 25
    seite = ok(c.get(f"/immobilien/{hid}?reiter=buchungen")).get_data(as_text=True)
    assert seite.count('<tr class="weitere" hidden id="b-') == 10 and "Alle 25 Buchungen anzeigen (10 ältere)" in seite
    assert 'class="weitere"' not in ok(c.get(f"/immobilien/{hid}?reiter=buchungen&q=450")).get_data(as_text=True)
    # Bearbeiten aus der Suche: Stift behält Suche und springt zur Zeile, Speichern führt dorthin zurück
    bid_ = int(re.search(r'id="b-(\d+)"', seite.split("<tbody>")[1]).group(1))
    gesucht = ok(c.get(f"/immobilien/{hid}?reiter=buchungen&q=450")).get_data(as_text=True)
    stift = re.search(r'href="([^"]*buchung=(\d+)[^"]*#b-\2)" title="Bearbeiten"', gesucht)
    assert stift and "q=450" in stift.group(1)
    bearbeiten = ok(c.get(stift.group(1).replace("&amp;", "&").split("#")[0])).get_data(as_text=True)
    zurueck = re.search(r'name="zurueck" value="([^"]+)"', bearbeiten).group(1).replace("&amp;", "&")
    assert "q=450" in zurueck and "buchung=" not in zurueck and f'<tr class="in-bearbeitung" id="b-{stift.group(2)}">' in bearbeiten
    assert bid_
    assert zeilen("eigentuemer=1") == 13 and zeilen(f"wohnung={w2}") == 13 and zeilen(f"wohnung={w4}") == 12
    assert zeilen("q=450") == 12 and zeilen("q=Januar") == 1 and zeilen("monat=1") == 3 and zeilen("ziel=hausgeld") == 25
    assert zeilen("ziel=ruecklage") == 0 and zeilen("ohne=1") == 0  # Hausgeld braucht keinen Beleg
    assert "Keine Buchung passt zum Filter" in ok(c.get(f"/immobilien/{hid}?reiter=buchungen&ziel=ruecklage")).get_data(as_text=True)
    seite = ok(c.get(f"/immobilien/{hid}?reiter=buchungen&q=450")).get_data(as_text=True)
    assert "Suchergebnis: 12 Treffer</strong> für „450“" in seite and "(von 25 Buchungen" in seite
    assert 'form="bneu"' not in seite.split("<tbody>")[1]  # Eingabe steht nicht in der Tabelle
    assert '<details class="erfassen" >' in seite  # bei aktiver Suche eingeklappt
    assert "<mark>Januar</mark>" in ok(c.get(f"/immobilien/{hid}?reiter=buchungen&q=januar")).get_data(as_text=True)
    seite = ok(c.get(f"/immobilien/{hid}?reiter=buchungen")).get_data(as_text=True)
    assert 'id="bneu"' in seite and "Buchung erfassen" in seite and '<details class="erfassen" >' in seite
    assert '<details class="erfassen" open>' in ok(c.get(f"/immobilien/{hid}?reiter=buchungen&neu=1")).get_data(as_text=True)
    seite = ok(c.get(f"/immobilien/{hid}?reiter=ruecklage")).get_data(as_text=True)
    assert 'id="rneu"' in seite and "Eintrag erfassen" in seite and 'form="rneu"' not in seite.split("<tbody>")[1]
    # Eigentümer ohne Wohnung mehr: Hausgeld „für alle“ kann nicht zugeordnet werden → Prüfliste
    dbcon.execute("UPDATE wohnung SET eigentuemer_id = NULL WHERE immobilie_id = ? AND eigentuemer_id = 1", (hid,))
    dbcon.commit()
    assert "keine Wohnung mehr" in ok(c.get(f"/immobilien/{hid}")).get_data(as_text=True)
    post(c, f"/immobilien/{hid}/loeschen")
    dbcon.execute("DELETE FROM benutzer WHERE id = ?", (zweit,))  # spätere Tests erwarten die bisherigen Nummern
    dbcon.commit()
    c.get("/immobilien/1?jahr=2026")

    # Kosten nur eines Hauses (Teilungserklärung: Treppenhaus nach MEA der Wohnungen dieses Hauses)
    post(c, "/immobilien/neu", data={"name": "Haus-Test", "weg": "on"})
    tid = dbcon.execute("SELECT id FROM immobilie WHERE name = 'Haus-Test'").fetchone()[0]
    for bez, haus, mea in (("H1", "Haus A", "250"), ("H2", "Haus A", "250"), ("H3", "Haus B", "300"), ("H4", "Haus B", "200")):
        post(c, f"/immobilien/{tid}/wohnungen/neu", data={"bezeichnung": bez, "haus": haus, "wohnflaeche": "50",
                                                         "mea": f"{mea}/1000", "eigentuemer_id": "1"})
    h1, h2, h3, h4 = [x[0] for x in dbcon.execute("SELECT id FROM wohnung WHERE immobilie_id = ? ORDER BY bezeichnung",
                                                  (tid,))]
    instand = str(dbcon.execute("SELECT id FROM kostenart WHERE name = 'Instandhaltung / Reparaturen'").fetchone()[0])
    seite = ok(c.get(f"/immobilien/{tid}?reiter=buchungen")).get_data(as_text=True)
    assert '<option value="Haus A"' in seite and ">nur Haus B<" in seite
    post(c, f"/immobilien/{tid}/buchungen", data={"datum": "2026-04-01", "text": "Treppenhaus streichen", "art": "ausgabe",
                                                  "ziel": instand, "haus": "Haus B", "betrag": "100", "bezahlt": "konto"})
    post(c, f"/immobilien/{tid}/buchungen", data={"datum": "2026-05-01", "text": "Dachrinne", "art": "ausgabe",
                                                  "ziel": instand, "haus": "", "betrag": "40", "bezahlt": "konto"})
    assert "Kein Mietobjekt gehört" in fehlermeldung(f"/immobilien/{tid}/buchungen", {
        "datum": "2026-05-01", "text": "x", "art": "ausgabe", "ziel": instand, "haus": "Haus C", "betrag": "1"})
    assert sorted(dbcon.execute("SELECT haus, betrag FROM kosten WHERE immobilie_id = ?", (tid,)).fetchall()) == \
        [("", 40.0), ("Haus B", 100.0)]  # je Haus eine eigene Kostenposition
    from core import row
    from immobilien import berechnung
    with app.test_request_context():
        erg = berechnung(row("SELECT * FROM immobilie WHERE id = ?", (tid,)), 2026)
    summe = {w: erg["wohnungen"][w]["summe"] for w in (h1, h2, h3, h4)}
    assert summe == {h1: 10.0, h2: 10.0, h3: 72.0, h4: 48.0}  # 100 € nur auf Haus B (300:200), 40 € auf alle nach MEA
    texte = [p["basis"] for p in erg["wohnungen"][h3]["posten"]]
    assert "300,00 von 500,00 MEA (Haus B)" in texte and "300,00/1.000 MEA" in texte
    seite = ok(c.get(f"/immobilien/{tid}?reiter=buchungen")).get_data(as_text=True)
    assert "nur Haus B" in seite
    assert "Instandhaltung / Reparaturen – Haus B" in ok(c.get(f"/immobilien/{tid}")).get_data(as_text=True)
    # Belegliste: Kosten des anderen Hauses tauchen bei Haus A nicht auf
    from export import belegliste
    with app.test_request_context():
        def namen(haus):
            return [gr["name"] for gr in belegliste({"partei": "eigentuemer", "immo": {"id": tid}, "jahr": 2026,
                                                      "w": {"haus": haus}})]
        assert namen("Haus A") == ["Instandhaltung / Reparaturen"]
        assert namen("Haus B") == ["Instandhaltung / Reparaturen", "Instandhaltung / Reparaturen – Haus B"]
    # Umlageschlüssel je Immobilie: eigene Regel mit Grundlage, ungenutzte Kostenarten ausblenden, aufs Jahr anwenden
    hm = str(dbcon.execute("SELECT id FROM kostenart WHERE name = 'Hausmeister'").fetchone()[0])
    aufzug = str(dbcon.execute("SELECT id FROM kostenart WHERE name = 'Aufzug'").fetchone()[0])
    assert "Umlageschlüssel dieser Immobilie" in ok(c.get(f"/immobilien/{tid}?reiter=schluessel")).get_data(as_text=True)
    post(c, f"/immobilien/{tid}/umlageschluessel", data={f"s_{hm}": "einheiten", f"g_{hm}": "Beschluss ETV 2027",
                                                         f"u_{aufzug}": "on"})
    post(c, f"/immobilien/{tid}/buchungen", data={"datum": "2026-06-01", "text": "Hausmeister", "art": "ausgabe",
                                                  "ziel": hm, "betrag": "120", "bezahlt": "konto"})
    assert dbcon.execute("SELECT schluessel FROM kosten WHERE immobilie_id = ? AND kostenart_id = ?",
                         (tid, hm)).fetchone() == ("einheiten",)
    seite = ok(c.get(f"/immobilien/{tid}")).get_data(as_text=True)
    assert "Beschluss ETV 2027" in seite and "Regel der Immobilie" not in seite
    seite = ok(c.get(f"/immobilien/{tid}?reiter=buchungen")).get_data(as_text=True)
    assert f'<option value="{hm}"' in seite and f'<option value="{aufzug}"' not in seite  # Aufzug ausgeblendet
    assert f'<option value="{aufzug}"' in ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)  # beim Mietobjekt wählbar
    # Regel nachträglich geändert: Prüfliste weist auf die Abweichung hin, „anwenden“ zieht die Position nach
    post(c, f"/immobilien/{tid}/umlageschluessel", data={f"s_{instand}": "flaeche"})
    assert "die Regel der Immobilie sagt Wohnfläche" in ok(c.get(f"/immobilien/{tid}")).get_data(as_text=True)
    post(c, f"/immobilien/{tid}/umlageschluessel", data={f"s_{instand}": "flaeche", f"s_{hm}": "einheiten",
                                                         "anwenden": "on"})
    assert {r[0] for r in dbcon.execute("SELECT schluessel FROM kosten WHERE immobilie_id = ? AND kostenart_id = ?",
                                        (tid, instand))} == {"flaeche"}
    assert "Regel der Immobilie" not in ok(c.get(f"/immobilien/{tid}")).get_data(as_text=True)
    assert dbcon.execute("SELECT COUNT(*) FROM immobilie_kostenart WHERE immobilie_id = ?", (tid,)).fetchone()[0] == 2
    # Feste Kosten: im Vorjahr vorhanden, im Jahr noch nicht → Hinweis (ungenutzte nicht, Gebäudekosten auch beim Mietobjekt)
    vers = dbcon.execute("SELECT id FROM kostenart WHERE name = 'Gebäudeversicherung'").fetchone()[0]
    muell = dbcon.execute("SELECT id FROM kostenart WHERE name = 'Müllentsorgung'").fetchone()[0]
    dbcon.executemany("INSERT INTO kosten (immobilie_id, jahr, wohnung_id, kostenart_id, betrag) VALUES (?, 2025, ?, ?, ?)",
                      [(tid, None, vers, 500), (tid, None, int(aufzug), 80), (tid, None, int(hm), 100), (tid, h1, muell, 90)])
    dbcon.commit()
    seite = ok(c.get(f"/immobilien/{tid}?jahr=2026")).get_data(as_text=True)
    assert "Gebäudeversicherung: 2025 gab es Gebäudekosten, 2026 noch nicht" in seite and "Aufzug: 2025" in seite
    assert "Hausmeister: 2025" not in seite
    post(c, f"/immobilien/{tid}/umlageschluessel", data={f"s_{instand}": "flaeche", f"s_{hm}": "einheiten",
                                                         f"u_{aufzug}": "on"})
    seite = ok(c.get(f"/immobilien/{tid}?jahr=2026")).get_data(as_text=True)
    assert "Aufzug: 2025" not in seite and "Gebäudeversicherung: 2025" in seite
    assert "H1: „Müllentsorgung“ war 2025 bei den Kosten der Wohnung, 2026 noch nicht." in seite
    seite = ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)
    assert "Gebäudeversicherung: 2025 gab es" in seite and "„Müllentsorgung“ war 2025" in seite
    assert "„Müllentsorgung“ war" not in ok(c.get(f"/wohnungen/{h2}")).get_data(as_text=True)
    post(c, f"/wohnungen/{h1}/kosten", data={"kostenart_id": str(muell), "betrag": "95"})
    assert "„Müllentsorgung“ war" not in ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)
    # Kosten der Wohnung, die der Eigentümer direkt zahlt: an den Mieter ja, in die Eigentümer-Abrechnung (WEG) nicht
    grundst = dbcon.execute("SELECT id FROM kostenart WHERE name = 'Grundsteuer'").fetchone()[0]
    assert 'name="eigentuemer_direkt"' in ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)
    post(c, f"/wohnungen/{h1}/kosten", data={"kostenart_id": str(grundst), "betrag": "50", "eigentuemer_direkt": "1"})

    from calc import rund

    def wohnung_h1():
        with app.test_request_context():
            return berechnung(row("SELECT * FROM immobilie WHERE id = ?", (tid,)), 2026)["wohnungen"][h1]
    r = wohnung_h1()
    assert r["summe"] - r["summe_weg"] == 50 and "Grundsteuer" not in [p["kostenart"] for p in r["posten_weg"]]
    seite = ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)
    assert "zahlt der Eigentümer direkt, nicht in der Eigentümer-Abrechnung" in seite and "ohne 50,00 € direkt gezahlt" in seite
    mk = dbcon.execute("SELECT id FROM kosten WHERE wohnung_id = ? AND kostenart_id = ? AND jahr = 2026",
                       (h1, muell)).fetchone()[0]
    post(c, f"/kosten/{mk}", data={"kostenart_id": str(muell), "betrag": "95", "mv_id": "", "eigentuemer_direkt": "1"})
    r2 = wohnung_h1()
    assert r2["summe"] == r["summe"] and r2["summe_weg"] == rund(r["summe_weg"] - 95)
    assert r2["saldo"] == rund(r2["summe_weg"] - r2["vorauszahlung"])
    assert "als „Eigentümer direkt“" not in ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)  # Müll, Grundsteuer: üblich
    hm = dbcon.execute("SELECT id FROM kostenart WHERE name = 'Hausmeister'").fetchone()[0]
    post(c, f"/wohnungen/{h1}/kosten", data={"kostenart_id": str(hm), "betrag": "30", "eigentuemer_direkt": "1"})
    assert "Hausmeister ist als „Eigentümer direkt“ bezahlt eingetragen" in ok(c.get(f"/wohnungen/{h1}")).get_data(as_text=True)
    post(c, f"/immobilien/{tid}/loeschen")
    assert dbcon.execute("SELECT COUNT(*) FROM immobilie_kostenart").fetchone()[0] == 0
    c.get("/immobilien/1?jahr=2026")
    # Spalten einklappen: Zustand kommt aus dem Cookie, Mietobjekte zeigen dann ihre Kurzform
    seite = ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert 'class="spalte sidebar "' in seite and 'onclick="spalteUmschalten(this)"' in seite
    c.set_cookie("spalte_immobilien", "zu")
    c.set_cookie("spalte_mietobjekte", "zu")
    seite = ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert 'class="spalte sidebar zu"' in seite and 'class="spalte zu" data-name="mietobjekte"' in seite
    c.delete_cookie("spalte_immobilien")
    c.delete_cookie("spalte_mietobjekte")
    from immobilien import kurzname
    assert [kurzname(x) for x in ("Wohnung 12", "Wohnung 3a", "EG", "10a Dachgeschoss")] == ["12", "3a", "EG", "10a"]
    # Verträge: Kündigungstermin wie in der Vertragsübersicht
    from datetime import date as datum_, timedelta
    import vertraege as vt
    t = vt.termin("2024-01-15", None, 12, 3, None, datum_(2026, 10, 27), 30)
    assert (t["status"], t["ende"], t["kuendigen_bis"]) == ("laeuft", datum_(2028, 1, 15), datum_(2027, 10, 15))
    t = vt.termin("2025-01-01", "2027-01-01", 12, 3, None, datum_(2026, 9, 15), 30)
    assert (t["status"], t["kuendigen_bis"], t["tage"]) == ("bald", datum_(2026, 10, 1), 16)
    assert vt.termin("2025-01-01", "2026-01-01", 1, 1, None, datum_(2026, 10, 27), 30)["flexibel"]
    assert vt.termin(None, "2027-03-01", 0, 3, None, datum_(2026, 10, 27), 30)["status"] == "endet"
    assert vt.termin(None, None, 12, 3, "2026-12-31", datum_(2026, 10, 27), 30)["status"] == "gekuendigt"
    assert vt.termin(None, None, 12, 3, None, datum_(2026, 10, 27), 30)["status"] == "unbekannt"
    # Anlegen: Immobilie (Strom mit naher Kündigungsfrist, Versicherung mit Kostenart) und Mietobjekt
    heute = datum_.today()
    post(c, "/immobilien/1/vertraege", data={"art": "Strom (Allgemeinstrom)", "anbieter": "Muster-Energie", "betrag": "80",
                                             "zahlweise": "monatlich", "beginn": "2024-01-01",
                                             "ablauf": (heute + timedelta(days=40)).isoformat(), "verlaengerung": "12",
                                             "frist": "1", "erinnern": "on", "arbeitspreis": "30", "grundpreis": "10",
                                             "verbrauch": "2000", "seite": "immobilie"})
    post(c, "/immobilien/1/vertraege", data={"art": "Gebäudeversicherung", "anbieter": "Muster AG", "betrag": "1.200",
                                             "zahlweise": "jaehrlich", "beginn": "2020-01-01", "verlaengerung": "12",
                                             "frist": "3", "kostenart_id": ka["Gebäudeversicherung"], "erinnern": "on"})
    r = post(c, "/immobilien/1/vertraege", data={"art": "Internet / TV", "betrag": "30", "zahlweise": "monatlich",
                                                 "wohnung_id": "1", "seite": "wohnung", "verlaengerung": "1", "frist": "1"})
    assert r.headers["Location"].endswith("/wohnungen/1?reiter=vertraege")
    seite = ok(c.get("/immobilien/1?reiter=vertraege")).get_data(as_text=True)
    assert "Muster-Energie" in seite and "bald kündigen" in seite and "<strong>Internet / TV</strong>" in seite  # auch Wohnung
    assert "<strong>3</strong>" in seite and "2.520,00 €" in seite  # 12×80 + 1.200 + 12×30
    assert "Tarif: 720,00 €/Jahr" in seite  # 2000 kWh × 30 ct + 12 × 10 €
    seite = ok(c.get("/wohnungen/1?reiter=vertraege")).get_data(as_text=True)
    assert "<strong>Internet / TV</strong>" in seite and "Muster-Energie" not in seite and "Mietverträge" in seite
    # Bearbeiten und Dauerauftrag aus dem Vertrag (nur Immobilie, mit Kostenart)
    vid = dbcon.execute("SELECT id FROM vertrag WHERE art = 'Gebäudeversicherung'").fetchone()[0]
    assert 'name="art" value="Gebäudeversicherung"' in ok(c.get(f"/immobilien/1?reiter=vertraege&vertrag={vid}")).get_data(as_text=True)
    post(c, f"/vertraege/{vid}", data={"art": "Gebäudeversicherung", "anbieter": "Muster AG", "betrag": "1.250",
                                       "zahlweise": "jaehrlich", "beginn": "2020-01-01", "verlaengerung": "12", "frist": "3",
                                       "kostenart_id": ka["Gebäudeversicherung"], "erinnern": "on"})
    # Vertragsliste zeigt, was zur Kostenart gebucht ist; ohne Buchung den beschrifteten Knopf
    gebucht = dbcon.execute("SELECT COUNT(*) FROM buchung WHERE immobilie_id = 1 AND jahr = 2026 AND kostenart_id = ?",
                            (ka["Gebäudeversicherung"],)).fetchone()[0]
    seite = ok(c.get("/immobilien/1?reiter=vertraege&jahr=2026")).get_data(as_text=True)
    assert ("2026 gebucht:" in seite) if gebucht else ("2026 noch nicht gebucht" in seite and "Als Buchung 2026 übernehmen" in seite)
    r = post(c, f"/vertraege/{vid}/dauerauftrag")
    assert r.headers["Location"].endswith("reiter=buchungen#dauerauftraege")
    if not gebucht:
        assert "Dauerauftrag 2026 vorhanden, noch nicht gebucht" in \
            ok(c.get("/immobilien/1?reiter=vertraege")).get_data(as_text=True)
    assert dbcon.execute("SELECT betrag, rhythmus, von, bis FROM dauerauftrag WHERE text = 'Gebäudeversicherung · Muster AG'"
                         ).fetchone() == (1250.0, "jahr", "2026-01-01", "2026-12-31")
    dbcon.execute("DELETE FROM dauerauftrag WHERE text = 'Gebäudeversicherung · Muster AG'")
    dbcon.commit()
    # Preisverlauf: Beitrag steigt ab 2026, 2025 behält den alten Preis
    versicherung = {"art": "Gebäudeversicherung", "anbieter": "Muster AG", "zahlweise": "jaehrlich", "beginn": "2020-01-01",
                    "verlaengerung": "12", "frist": "3", "kostenart_id": ka["Gebäudeversicherung"], "erinnern": "on"}
    preis_alt = dbcon.execute("SELECT id FROM vertrag_preis WHERE vertrag_id = ?", (vid,)).fetchone()[0]
    post(c, f"/vertraege/{vid}", data={**versicherung, "betrag": "1.300", "preis_ab": "2026-01-01", "preis_id": str(preis_alt)})
    assert [tuple(r) for r in dbcon.execute("SELECT ab, betrag FROM vertrag_preis WHERE vertrag_id = ? ORDER BY ab IS NOT NULL, ab",
                                            (vid,))] == [(None, 1250.0), ("2026-01-01", 1300.0)]
    assert dbcon.execute("SELECT betrag FROM vertrag WHERE id = ?", (vid,)).fetchone()[0] == 1300.0  # neuester Preis
    seite = ok(c.get(f"/immobilien/1?reiter=vertraege&jahr=2025&vertrag={vid}")).get_data(as_text=True)
    assert "1.250,00 €" in seite and "ab 01.01.26: 1.300,00 €" in seite and 'name="betrag" inputmode="decimal" value="1.250,00"' in seite
    assert "Preisverlauf (2 Preise)" in seite and 'onsubmit="return preisPruefen(this)"' in seite  # Preis gilt schon vor 2025 → Rückfrage
    seite = ok(c.get(f"/immobilien/1?reiter=vertraege&jahr=2026&vertrag={vid}")).get_data(as_text=True)
    assert "seit 01.01.26, vorher 1.250,00 €" in seite and 'value="1.300,00"' in seite
    # Korrektur ohne Datum ändert nur den Preis des angezeigten Jahres (2025)
    post(c, f"/vertraege/{vid}", data={**versicherung, "betrag": "1.240", "preis_id": str(preis_alt)})
    assert [r[0] for r in dbcon.execute("SELECT betrag FROM vertrag_preis WHERE vertrag_id = ? ORDER BY ab IS NOT NULL, ab",
                                        (vid,))] == [1240.0, 1300.0]
    # Monatlicher Vertrag mit Preiswechsel zum 01.07.: zwei Daueraufträge, Kosten im Jahr anteilig
    post(c, "/immobilien/1/vertraege", data={"art": "Hausmeister", "anbieter": "Muster-Service", "betrag": "100",
                                             "zahlweise": "monatlich", "beginn": "2024-01-01", "verlaengerung": "12",
                                             "frist": "3", "kostenart_id": ka["Hausmeister"]})
    hm = dbcon.execute("SELECT id FROM vertrag WHERE anbieter = 'Muster-Service'").fetchone()[0]
    post(c, f"/vertraege/{hm}", data={"art": "Hausmeister", "anbieter": "Muster-Service", "betrag": "120", "zahlweise": "monatlich",
                                      "beginn": "2024-01-01", "verlaengerung": "12", "frist": "3",
                                      "kostenart_id": ka["Hausmeister"], "preis_ab": "2026-07-01"})
    import vertraege as vt2
    with app.test_request_context():
        liste = vt2.preise(hm)
        assert vt2.jahresbetrag_im_jahr({"zahlweise": "monatlich"}, liste, 2026) == 1320.0  # 6 × 100 + 6 × 120
        assert vt2.jahresbetrag_im_jahr({"zahlweise": "monatlich"}, liste, 2025) == 1200.0
    c.get("/immobilien/1?jahr=2026")
    post(c, f"/vertraege/{hm}/dauerauftrag")
    assert [tuple(r) for r in dbcon.execute("SELECT betrag, von, bis FROM dauerauftrag WHERE text = 'Hausmeister · Muster-Service' "
                                            "ORDER BY von")] == [(100.0, "2026-01-01", "2026-06-01"), (120.0, "2026-07-01", "2026-12-31")]
    dbcon.execute("DELETE FROM dauerauftrag WHERE text = 'Hausmeister · Muster-Service'")
    dbcon.commit()
    # Direkt als eine Jahresbuchung übernehmen: Summe mit Preiswechsel, Rechenweg im Kommentar, Bearbeiten-Zeile offen
    r = post(c, f"/vertraege/{hm}/buchen")
    b = dbcon.execute("SELECT id, datum, betrag, notiz, bezahlt, kosten_id FROM buchung "
                      "WHERE text = 'Hausmeister · Muster-Service 2026'").fetchone()
    assert b[1:5] == ("2026-12-01", 1320.0, "6 × 100,00 € + 6 × 120,00 € = 1.320,00 € (monatlich), aus Vertrag", "konto")
    assert r.headers["Location"].endswith(f"buchung={b[0]}#b-{b[0]}")
    assert dbcon.execute("SELECT betrag FROM kosten WHERE id = ?", (b[5],)).fetchone()[0] >= 1320.0  # Gebäudekosten nachgezogen
    # Buchung weicht vom Vertragspreis ab (z. B. Preis nach dem Buchen gesenkt): Liste zeigt es, „angleichen“ nur auf Klick
    andere = dbcon.execute("SELECT COUNT(*) FROM buchung WHERE immobilie_id = 1 AND jahr = 2026 AND kostenart_id = ? AND id != ?",
                           (ka["Hausmeister"], b[0])).fetchone()[0]
    dbcon.execute("UPDATE buchung SET betrag = 1500, notiz = 'Rechnung alt' WHERE id = ?", (b[0],))
    dbcon.commit()
    seite = ok(c.get("/immobilien/1?reiter=vertraege&jahr=2026")).get_data(as_text=True)
    assert "laut Vertrag 1.320,00 €" in seite or andere
    if not andere:
        assert "Buchung angleichen" in seite
        r = post(c, f"/vertraege/{hm}/angleichen")
        assert r.headers["Location"].endswith(f"#vertrag-{hm}")
        assert tuple(dbcon.execute("SELECT betrag, notiz FROM buchung WHERE id = ?", (b[0],)).fetchone()) == (
            1320.0, "Rechnung alt · 6 × 100,00 € + 6 × 120,00 € = 1.320,00 € (monatlich), aus Vertrag")
        seite = ok(c.get("/immobilien/1?reiter=vertraege&jahr=2026")).get_data(as_text=True)
        assert "laut Vertrag" not in seite
    post(c, f"/buchungen/{b[0]}/loeschen")
    post(c, f"/vertraege/{hm}/loeschen")
    assert not dbcon.execute("SELECT 1 FROM vertrag_preis WHERE vertrag_id = ?", (hm,)).fetchone()  # ON DELETE CASCADE
    # Mietvertragsangaben am Mietverhältnis
    post(c, "/mieter/1", data={"von": "2025-04-01", "vorauszahlung_monat": "150", "kaltmiete": "520", "mietart": "index",
                               "anpassung_am": (heute + timedelta(days=20)).isoformat(),
                               "befristet_bis": (heute + timedelta(days=400)).isoformat()})
    seite = ok(c.get("/wohnungen/1?reiter=vertraege")).get_data(as_text=True)
    assert "520,00 €" in seite and "Indexmiete ab" in seite and "noch 20 Tage" in seite
    # Erinnerung: eine Sammel-Mail an Benutzer mit Haken, je Termin nur einmal
    post(c, "/profil", data={"vorname": "Max", "name": "Vermieter", "email": "max@example.org"})
    gesendet = []
    import mail as mailmodul
    alt = mailmodul.konfiguriert, mailmodul.senden
    mailmodul.konfiguriert = lambda: True
    mailmodul.senden = lambda an, betreff, text, html=None, bilder=None: gesendet.append((an, betreff, text, html, bilder))
    try:
        seite = ok(c.get("/einstellungen/admin/erinnerungen")).get_data(as_text=True)
        assert "Muster-Energie" in seite and "Mietanpassung ab" in seite
        assert 'name="empfaenger" value="1" checked' in seite  # der Admin aus der Einrichtung ist vorausgewählt
        post(c, "/einstellungen/admin/erinnerungen", data={"aktion": "jetzt"})
        assert len(gesendet) == 1 and gesendet[0][0] == "max@example.org"
        assert "Kündigungsfrist" in gesendet[0][2] and "Muster-Energie" in gesendet[0][2] and "Mietanpassung" in gesendet[0][2]
        _, betreff, text, mail_html, bilder = gesendet[0]
        assert betreff == "Erinnerung: 2 Termine bei Verträgen" and text.startswith("Hallo Max,")
        assert 'src="cid:logo"' in mail_html and "Kündigen bis" in mail_html and "Im Immobilienverwalter ansehen" not in mail_html
        assert bilder["logo"][1] == "png" and bilder["logo"][0][:4] == b"\x89PNG"  # eingebautes Standard-Logo
        with app.app_context():
            assert vt.pruefen() == 0  # schon gemeldet
        assert len(gesendet) == 1  # nichts Neues: keine leere Mail
        post(c, "/einstellungen/admin/erinnerungen", data={"aktion": "beispiel"})  # Vorschau, markiert nichts
        assert len(gesendet) == 2 and gesendet[1][1].startswith("[Beispiel] Erinnerung:") and "Muster-Energie" in gesendet[1][2]
        post(c, "/einstellungen/admin/erinnerungen", data={"vorlauf": "30", "empfaenger": "1"})  # ausgeschaltet
        # Testmail und Passwort-Link im selben Stil (Logo, Überschrift, Knopf), mit Textfassung
        post(c, "/einstellungen/admin/smtp", data={"an": "test@example.org"})
        an, betreff, text, mail_html, bilder = gesendet[-1]
        assert an == "test@example.org" and "Der E-Mail-Versand funktioniert" in mail_html and 'src="cid:logo"' in mail_html
        assert "Testnachricht wurde über deine SMTP-Einstellungen" in text and "logo" in bilder
        from auth import link_senden
        with app.test_request_context():
            link_senden({"id": 1, "vorname": "Max", "benutzername": "admin", "email": "max@example.org",
                         "passwort_hash": "x"})
        an, betreff, text, mail_html, bilder = gesendet[-1]
        assert betreff == "Passwort zurücksetzen" and "Neues Passwort festlegen</a>" in mail_html and "/passwort-setzen/" in text
    finally:
        mailmodul.konfiguriert, mailmodul.senden = alt
    vid = dbcon.execute("SELECT id FROM vertrag WHERE art = 'Strom (Allgemeinstrom)'").fetchone()[0]
    post(c, f"/vertraege/{vid}/loeschen", data={"seite": "immobilie"})
    assert "Muster-Energie" not in ok(c.get("/immobilien/1?reiter=vertraege")).get_data(as_text=True)

    # Reiter: jeder Bereich hat eine eigene Adresse, der Jahr-Umschalter behält den Reiter
    assert "/immobilien/1?jahr=2025&amp;reiter=ruecklage" in html
    for reiter, text in (("buchungen", "Belege und Buchungen"), ("zaehler", "Hauptzähler"), ("dokumente", "Ablage"),
                         ("stammdaten", "Dokumentenordner"), ("unbekannt", "Gebäudekosten")):
        assert text in ok(c.get(f"/immobilien/1?reiter={reiter}")).get_data(as_text=True), reiter
    for reiter, text in (("mieter", "Neues Mietverhältnis"), ("zaehler", "Wasserverbrauch"),
                         ("dokumente", "Dokumente hochladen"), ("stammdaten", "Aus der Immobilie lösen")):
        assert text in ok(c.get(f"/wohnungen/1?reiter={reiter}")).get_data(as_text=True), reiter

    # Zählertausch
    post(c, "/zaehler/2/tausch", data={"datum": "2026-06-30", "endstand": "30", "nummer": "W-2b",
                                         "anfangsstand": "0"})

    # Hauptzähler: zwei Flurstromzähler werden addiert, Wasser-Hauptuhr mit Wohnungsuhren verglichen
    for nr, (start, ende) in enumerate([(1000, 1400), (500, 650)], start=1):
        post(c, "/zaehler", data={"immobilie_id": "1", "art": "strom", "bezeichnung": f"Flurstrom Haus {nr}",
                                  "eingebaut": "2024-12-31", "stand": str(start)})
    post(c, "/zaehler", data={"immobilie_id": "1", "art": "wasser", "eingebaut": "2024-12-31", "stand": "1000"})
    for zid, stand in ((4, "1400"), (5, "650"), (6, "1060")):
        post(c, f"/zaehler/{zid}/staende", data={"datum": "2025-12-31", "stand": stand, "notiz": "Jahresablesung"})
    post(c, "/zaehler/6/bearbeiten", data={"bezeichnung": "Hauptwasser Keller", "nummer": "HW-1"})
    html = ok(c.get("/immobilien/1?jahr=2025&reiter=zaehler")).get_data(as_text=True)
    assert "Flurstrom Haus 2" in html and "Hauptwasser Keller" in html and "Jahresablesung" in html
    assert "550,0 kWh" in html                                    # 400 + 150
    assert "Wohnungsuhren 50,0 m³ · Differenz 10,0 m³" in html
    # Zähler mit Vertrag verbinden, Kommentar am Zähler, Kundennummer am Vertrag
    post(c, "/immobilien/1/vertraege", data={"art": "Strom (Allgemeinstrom)", "anbieter": "Stadtwerke Muster",
                                             "kundennummer": "K-123", "betrag": "50", "zahlweise": "monatlich"})
    strom = dbcon.execute("SELECT id FROM vertrag WHERE anbieter = 'Stadtwerke Muster'").fetchone()[0]
    internet = dbcon.execute("SELECT id FROM vertrag WHERE art = 'Internet / TV'").fetchone()[0]
    seite = ok(c.get("/immobilien/1?reiter=zaehler&zaehler=4")).get_data(as_text=True)
    assert f'<option value="{strom}"' in seite and f'<option value="{internet}"' not in seite  # nur Verträge der Immobilie
    for zid in (4, 5):
        post(c, f"/zaehler/{zid}/bearbeiten", data={"bezeichnung": f"Flurstrom Haus {zid - 3}", "nummer": f"F-{zid}",
                                                     "vertrag_id": str(strom), "notiz": "Keller links"})
    with c.session_transaction() as sitzung:
        sitzung.pop("_flashes", None)
    ok(c.post("/zaehler/4/bearbeiten", data={"bezeichnung": "x", "vertrag_id": str(internet)}), 302)
    with c.session_transaction() as sitzung:
        assert "gehört nicht zu diesem Zähler" in " ".join(m for _, m in sitzung.pop("_flashes", []))
    assert dbcon.execute("SELECT vertrag_id FROM zaehler WHERE id = 4").fetchone()[0] == strom
    seite = ok(c.get("/immobilien/1?jahr=2025&reiter=zaehler")).get_data(as_text=True)
    assert "Vertrag: Strom (Allgemeinstrom) · Stadtwerke Muster" in seite and "Keller links" in seite
    seite = ok(c.get("/immobilien/1?reiter=vertraege")).get_data(as_text=True)
    assert "Kd.-Nr. K-123" in seite and "Zähler Flurstrom Haus 1 (Nr. F-4)" in seite and "Zähler Flurstrom Haus 2" in seite
    assert "Verbrauch 2025 laut Zähler: 550 kWh" in seite  # beide Flurstromzähler zusammen
    # Zähler auch direkt im Vertragsformular an- und abhaken
    seite = ok(c.get(f"/immobilien/1?reiter=vertraege&vertrag={strom}")).get_data(as_text=True)
    assert 'name="zaehler" value="4" checked' in seite and 'name="zaehler" value="6" >' in seite
    vertragsdaten = {"art": "Strom (Allgemeinstrom)", "anbieter": "Stadtwerke Muster", "betrag": "50",
                     "zahlweise": "monatlich", "zaehler_auswahl": "1"}
    post(c, f"/vertraege/{strom}", data={**vertragsdaten, "zaehler": ["4"]})
    assert [r[0] for r in dbcon.execute("SELECT id FROM zaehler WHERE vertrag_id = ?", (strom,))] == [4]
    post(c, f"/vertraege/{strom}", data={**vertragsdaten, "zaehler": ["4", "5"]})
    assert [r[0] for r in dbcon.execute("SELECT id FROM zaehler WHERE vertrag_id = ? ORDER BY id", (strom,))] == [4, 5]
    seite = ok(c.get("/wohnungen/1?reiter=vertraege")).get_data(as_text=True)
    assert 'name="zaehler" value="4"' not in seite  # Mietobjekt bietet nur seine eigenen Zähler an
    # Unterlagen am Vertrag: hochladen (landen in der Ablage) und vorhandene Ablage-Dokumente verbinden
    post(c, "/immobilien/1/ablage", data={"kategorie": "sonstiges", "titel": "Preisblatt 2025", "dateien": pdf_datei()},
         content_type="multipart/form-data")
    preisblatt = dbcon.execute("SELECT id FROM ablage WHERE titel = 'Preisblatt 2025'").fetchone()[0]
    seite = ok(c.get(f"/immobilien/1?reiter=vertraege&vertrag={strom}")).get_data(as_text=True)
    assert 'enctype="multipart/form-data"' in seite and f'name="unterlagen" value="{preisblatt}"' in seite
    post(c, f"/vertraege/{strom}", data={**vertragsdaten, "zaehler": ["4", "5"], "unterlagen_auswahl": "1",
                                         "unterlagen": [str(preisblatt)], "unterlagen_neu": pdf_datei("Stromvertrag.pdf")},
         content_type="multipart/form-data")
    assert sorted(r[0] for r in dbcon.execute("SELECT titel FROM ablage WHERE vertrag_id = ?", (strom,))) == \
        ["Preisblatt 2025", "Stromvertrag"]
    assert dbcon.execute("SELECT kategorie, notiz FROM ablage WHERE titel = 'Stromvertrag'").fetchone() == \
        ("vertraege", "Vertrag: Strom (Allgemeinstrom)")
    seite = ok(c.get("/immobilien/1?reiter=vertraege")).get_data(as_text=True)
    assert "Stromvertrag</a>" in seite and "Preisblatt 2025</a>" in seite
    # Jahr der Unterlage: neue Datei für 2027, Preisblatt nachträglich 2025 → in 2026 nur der Vertrag (ohne Jahr)
    stromvertrag = dbcon.execute("SELECT id FROM ablage WHERE titel = 'Stromvertrag'").fetchone()[0]
    post(c, f"/vertraege/{strom}", data={**vertragsdaten, "zaehler": ["4", "5"], "unterlagen_auswahl": "1",
                                         "unterlagen": [str(preisblatt), str(stromvertrag)], f"unterlagen_jahr_{preisblatt}": "2025",
                                         "unterlagen_neu": pdf_datei("Preise 2027.pdf"), "unterlagen_jahr": "2027"},
         content_type="multipart/form-data")
    assert dbcon.execute("SELECT jahr FROM ablage WHERE titel = 'Preise 2027'").fetchone()[0] == 2027
    assert dbcon.execute("SELECT jahr FROM ablage WHERE id = ?", (preisblatt,)).fetchone()[0] == 2025
    seite = ok(c.get("/immobilien/1?reiter=vertraege&jahr=2026")).get_data(as_text=True)
    assert "Stromvertrag</a>" in seite and "Preisblatt 2025</a>" not in seite and "Preise 2027</a>" not in seite
    assert "+ 2 anderer Jahre" in seite
    assert "Preise 2027</a>" in ok(c.get("/immobilien/1?reiter=vertraege&jahr=2027")).get_data(as_text=True)
    c.get("/immobilien/1?jahr=2026")
    post(c, f"/vertraege/{strom}", data={**vertragsdaten, "zaehler": ["4", "5"], "unterlagen_auswahl": "1",
                                         "unterlagen": []})  # Preisblatt abwählen: bleibt in der Ablage
    assert dbcon.execute("SELECT vertrag_id FROM ablage WHERE id = ?", (preisblatt,)).fetchone()[0] is None
    post(c, f"/vertraege/{strom}/loeschen", data={"seite": "immobilie"})
    assert dbcon.execute("SELECT COUNT(*) FROM zaehler WHERE vertrag_id IS NOT NULL").fetchone()[0] == 0
    assert dbcon.execute("SELECT vertrag_id FROM ablage WHERE titel = 'Stromvertrag'").fetchone() == (None,)  # bleibt
    for (aid,) in dbcon.execute("SELECT id FROM ablage WHERE titel IN ('Stromvertrag', 'Preisblatt 2025', 'Preise 2027')"
                                ).fetchall():
        post(c, f"/ablage/{aid}/loeschen")  # spätere Tests erwarten eine leere Ablage
    html = ok(c.get("/immobilien/1?jahr=2025&reiter=zaehler")).get_data(as_text=True)
    # Zählertabelle wie die Rücklage: Stand 01.01./31.12., Verbrauch je Zähler; Ablesung über die Auswahl eintragen
    assert "Stand 01.01.2025" in html and "1.000,00 kWh" in html and "<strong>400,0 kWh</strong>" in html
    r = post(c, "/zaehlerstaende", data={"zaehler_id": "4", "datum": "2026-06-30", "stand": "1.500",
                                         "next": "/immobilien/1?reiter=zaehler"})
    assert r.headers["Location"] == "/immobilien/1?reiter=zaehler&jahr=2026"  # Ablesung aus 2026 → Ansicht springt mit
    html = ok(c.get(r.headers["Location"])).get_data(as_text=True)
    assert "1.400,00 kWh" in html and "1.500,00 kWh" in html and "100,0 kWh<br>" in html and "bisher, bis 30.06.26" in html
    sid = dbcon.execute("SELECT id FROM zaehlerstand WHERE stand = 1500").fetchone()[0]
    post(c, f"/zaehlerstaende/{sid}", data={"datum": "2026-06-30", "stand": "1.550", "notiz": "korrigiert",
                                            "next": "/immobilien/1?reiter=zaehler"})
    html = ok(c.get("/immobilien/1?reiter=zaehler")).get_data(as_text=True)
    assert "korrigiert" in html and "150,0 kWh<br>" in html
    post(c, f"/zaehlerstaende/{sid}/loeschen")
    c.get("/immobilien/1?jahr=2025")  # 60 Haupt − (30 EG + 20 OG)

    # Logo, Kostenart
    post(c, "/einstellungen/admin/logo", data={"logo_typ": "text", "logo_text": "Vermietung",
                                                 "logo": bild_datei("logo.png", "PNG", "RGBA", (900, 300))},
              content_type="multipart/form-data")
    ok(c.get("/logo"))
    # Fußzeile im Brief ist abschaltbar (Haken fehlte beim Speichern)
    assert "Erstellt mit" not in ok(c.get("/wohnungen/1/export/brief?partei=1")).get_data(as_text=True)
    post(c, "/einstellungen/admin/logo", data={"logo_typ": "text", "logo_text": "Vermietung", "brief_anschrift_hoch": "15"})
    assert ".anschrift { position: absolute; top: 30mm;" in ok(c.get("/wohnungen/1/export/brief?partei=1")).get_data(as_text=True)
    post(c, "/einstellungen/admin/kostenarten", data={"name": "Dachrinnenreinigung", "betrkv_nr": "17",
                                                        "schluessel": "mea", "umlagefaehig": "on"})

    # Zweiter Vermieter (Vermieter +) als Eigentümer der OG-Wohnung
    post(c, "/einstellungen/admin/vermieter/neu", data={"benutzername": "anna", "rolle": "vermieter_plus",
                                                          "passwort": "passwort1", "passwort2": "passwort1",
                                                          "vorname": "Anna", "name": "Eigner",
                                                          "telefon": "01234 567 89", "mobil": "0170 1234567"})
    post(c, "/einstellungen/admin/wohnungen/2", data={"bezeichnung": "OG", "wohnflaeche": "50", "mea": "60",
                                                        "mea_basis": "1000", "immobilie_id": "1",
                                                        "eigentuemer_id": "2"})
    assert "Zuordnung <span class=\"info\"" in ok(c.get("/wohnungen/2")).get_data(as_text=True)
    # Mieter rechnet der Eigentümer selbst ab: nur Eigentümer-Abrechnung, kein „Leerstand“
    post(c, "/einstellungen/admin/wohnungen/2", data={"bezeichnung": "OG", "wohnflaeche": "50", "mea": "60",
                                                        "mea_basis": "1000", "immobilie_id": "1",
                                                        "eigentuemer_id": "2", "mieter_extern": "on"})
    html = ok(c.get("/wohnungen/2")).get_data(as_text=True)
    assert "rechnet der Eigentümer" in html and "Leerstand" not in html and "Eigentümer-Abrechnung (WEG)" in html
    html = ok(c.get("/immobilien/1")).get_data(as_text=True)
    assert "rechnet Eigentümer ab" in html and "OG: Das Hausgeld des Eigentümers" in html
    # Hausgeld aller Wohnungen auf einmal: dieselben Werte wie beim einzelnen Mietobjekt
    assert "Hausgeld der Eigentümer" in html
    post(c, "/immobilien/1/hausgeld", data={"hg_1": "500", "hg_2": "300,50"})
    assert 'value="300,50"' in ok(c.get("/wohnungen/2")).get_data(as_text=True)
    assert "Das Hausgeld des Eigentümers" not in ok(c.get("/immobilien/1")).get_data(as_text=True)

    # Ablage: jahresunabhängig, nicht in den Anlagen des Briefs, „nur Admin“ für Eigentümer unsichtbar
    post(c, "/immobilien/1/ablage", data={"kategorie": "protokolle", "titel": "Protokoll Versammlung", "jahr": "2024",
                                         "dateien": pdf_datei("protokoll.pdf")}, content_type="multipart/form-data")
    post(c, "/immobilien/1/ablage", data={"kategorie": "angebote", "titel": "Angebot Dach", "intern": "on",
                                         "dateien": pdf_datei("angebot.pdf")}, content_type="multipart/form-data")
    html = ok(c.get("/immobilien/1?reiter=dokumente&jahr=2024")).get_data(as_text=True)
    assert "Protokoll Versammlung" in html and "Angebot Dach" in html and "nur Admin" in html
    ok(c.get("/immobilien/1?jahr=2025"))
    assert "Protokoll Versammlung" not in ok(c.get("/wohnungen/1/export?partei=1")).get_data(as_text=True)
    ok(c.get("/ablage/1"))
    # Nur das gewählte Jahr und Dokumente ohne Jahr; andere Jahre über den Link zur Übersicht
    post(c, "/immobilien/1/ablage", data={"kategorie": "plaene", "titel": "Alter Bauplan", "jahr": "1995",
                                         "dateien": pdf_datei("plan.pdf")}, content_type="multipart/form-data")
    html = ok(c.get("/immobilien/1?reiter=dokumente&jahr=2024")).get_data(as_text=True)
    assert html.index("Protokoll Versammlung") < html.index("Angebot Dach")
    assert ">Alter Bauplan" not in html and "1 Dokument aus anderen Jahren" in html and "/ablage/1?download=1" in html
    assert "attachment" in ok(c.get("/ablage/1?download=1")).headers["Content-Disposition"]
    uebersicht = ok(c.get("/dokumente?immobilie=1&art=ablage&sort=jahr&richtung=ab")).get_data(as_text=True)
    assert uebersicht.index("Protokoll Versammlung") < uebersicht.index("Alter Bauplan") < uebersicht.index("Angebot Dach")
    html = ok(c.get("/immobilien/1?reiter=dokumente&jahr=1995")).get_data(as_text=True)
    assert "Protokoll Versammlung" not in html and "Angebot Dach" in html
    # Stift direkt im Reiter Dokumente, für Ablage und Belege; danach zurück an dieselbe Stelle
    plan = dbcon.execute("SELECT id FROM ablage WHERE titel = 'Alter Bauplan'").fetchone()[0]
    assert f"dok=ablage-{plan}#d-ablage-{plan}" in html.replace("&amp;", "&")
    html = ok(c.get(f"/immobilien/1?reiter=dokumente&jahr=1995&dok=ablage-{plan}")).get_data(as_text=True)
    assert f'action="/dokumente/ablage/{plan}/bearbeiten"' in html
    zurueck = re.search(r'name="next" value="([^"]+)"', html[html.index(f'id="d-ablage-{plan}"'):]).group(1)
    assert "reiter=dokumente" in zurueck and "dok=" not in zurueck and zurueck.endswith(f"#d-ablage-{plan}")
    assert 'action="/dokumente/beleg/1/bearbeiten"' in ok(
        c.get("/wohnungen/1?reiter=dokumente&jahr=2025&dok=beleg-1")).get_data(as_text=True)
    post(c, f"/ablage/{plan}/loeschen")
    ok(c.get("/immobilien/1?jahr=2025"))

    # Dokumentenübersicht: Belege und Ablage zusammen, Filter, Suche, Kommentar bearbeiten
    html = ok(c.get("/dokumente")).get_data(as_text=True)
    assert "Protokoll Versammlung" in html and "Grundsteuerbescheid" in html
    html = ok(c.get("/dokumente?art=ablage")).get_data(as_text=True)
    assert "Protokoll Versammlung" in html and "Grundsteuerbescheid" not in html
    assert "Angebot Dach" not in ok(c.get("/dokumente?q=protokoll")).get_data(as_text=True)
    post(c, "/dokumente/beleg/1/bearbeiten", data={"titel": "Grundsteuerbescheid 2025", "notiz": "Stadt Musterstadt"})
    assert "Stadt Musterstadt" in ok(c.get("/dokumente?q=musterstadt")).get_data(as_text=True)
    ok(c.get("/dokumente?bearbeiten=ablage-1&sort=titel&richtung=auf"))
    # Hochladen direkt in der Übersicht (Ziel aus dem Filter vorbelegt), „nur für Administrator“ per Stift, Löschen
    html = ok(c.get("/dokumente?immobilie=1")).get_data(as_text=True)
    assert 'action="/dokumente/hochladen"' in html and '<option value="i1" selected>' in html
    ok(c.post("/dokumente/hochladen", data={"ziel": "i999", "kategorie": "sonstiges", "dateien": pdf_datei()},
              content_type="multipart/form-data"), 302)
    assert not dbcon.execute("SELECT 1 FROM ablage WHERE immobilie_id = 999").fetchone()
    assert "Bitte wählen, zu welcher Immobilie" in ok(c.get("/dokumente")).get_data(as_text=True)  # Meldung abholen
    post(c, "/dokumente/hochladen", data={"ziel": "w1", "kategorie": "sonstiges", "titel": "Doppelt hochgeladen",
                                          "jahr": "2027", "dateien": pdf_datei()}, content_type="multipart/form-data")
    doppelt, wid_, jahr_ = dbcon.execute("SELECT id, wohnung_id, jahr FROM ablage WHERE titel = 'Doppelt hochgeladen'").fetchone()
    assert (wid_, jahr_) == (1, 2027)
    post(c, f"/dokumente/ablage/{doppelt}/bearbeiten", data={"titel": "Doppelt hochgeladen", "kategorie": "sonstiges",
                                                             "jahr": "2027", "intern_feld": "1", "intern": "on"})
    assert dbcon.execute("SELECT intern FROM ablage WHERE id = ?", (doppelt,)).fetchone()[0] == 1
    html = ok(c.get("/dokumente")).get_data(as_text=True)
    assert f'action="/ablage/{doppelt}/loeschen"' in html and 'action="/dokumente/1/loeschen"' in html
    # Anker je Zeile (Stift springt nicht nach oben) und Vorschau beim Überfahren
    assert f'<tr id="d-ablage-{doppelt}">' in html and 'data-vorschau="pdf"' in html
    assert f'bearbeiten=ablage-{doppelt}#d-ablage-{doppelt}"' in html
    post(c, f"/ablage/{doppelt}/loeschen")
    assert not dbcon.execute("SELECT 1 FROM ablage WHERE id = ?", (doppelt,)).fetchone()
    # neue Ablage-Kategorie direkt beim Hochladen; gleichnamige wird wiederverwendet; volle Kategorie nicht löschbar
    for _ in range(2):
        post(c, "/immobilien/1/ablage", data={"kategorie": "neu", "neue_kategorie": "Energieausweis",
                                             "dateien": pdf_datei("ea.pdf")}, content_type="multipart/form-data")
    seite = ok(c.get("/einstellungen/admin/ablage")).get_data(as_text=True)
    assert seite.count('value="Energieausweis"') == 1 and "Energieausweis" in ok(c.get("/immobilien/1?reiter=dokumente")).get_data(as_text=True)
    ok(c.post("/einstellungen/admin/ablage/protokolle/loeschen"), 302)
    assert "Protokolle" in ok(c.get("/einstellungen/admin/ablage")).get_data(as_text=True)
    post(c, "/einstellungen/admin/ablage/sonstiges/loeschen")
    assert 'value="Sonstiges"' not in ok(c.get("/einstellungen/admin/ablage")).get_data(as_text=True)

    # Eigentümer ohne Zugang direkt beim Mietobjekt anlegen (nur der Name ist Pflicht)
    post(c, "/einstellungen/admin/wohnungen/neu", data={"bezeichnung": "Garage", "wohnflaeche": "15", "immobilie_id": "",
                                                          "eigentuemer_id": "neu", "neu_name": "Ohnezugang",
                                                          "neu_mobil": "0151 7654321"})
    liste = ok(c.get("/einstellungen/vermieter")).get_data(as_text=True)
    assert "Ohnezugang" in liste and "ohne Zugang" in liste
    assert 'href="tel:0123456789">01234 567 89</a>' in liste and 'href="tel:01701234567"' in liste and "0151 7654321" in liste
    anna = dbcon.execute("SELECT id FROM benutzer WHERE benutzername = 'anna'").fetchone()[0]
    assert 'value="0170 1234567"' in ok(c.get(f"/einstellungen/admin/vermieter/{anna}")).get_data(as_text=True)
    # weiteres Mietobjekt beim Eigentümer zuordnen
    post(c, "/einstellungen/admin/wohnungen/neu", data={"bezeichnung": "Keller", "wohnflaeche": "5", "immobilie_id": ""})
    post(c, "/einstellungen/admin/vermieter/3/mietobjekte", data={"wid": "4"})
    seite = ok(c.get("/einstellungen/admin/vermieter/3")).get_data(as_text=True)
    assert "Garage" in seite and "Keller" in seite.split("Weiteres Mietobjekt")[0]
    # Anmeldung ist für Eigentümer ohne Zugang unmöglich (Platzhalter-Benutzername, leeres Passwort)
    import db as datenbank
    platzhalter = datenbank.verbinden().execute("SELECT benutzername FROM benutzer WHERE id = 3").fetchone()[0]
    assert platzhalter.startswith("~")
    x = app.test_client()
    ok(x.post("/login", data={"benutzername": platzhalter, "passwort": ""}))
    assert x.get("/").status_code == 302
    # Zugang nachträglich einrichten
    post(c, "/einstellungen/admin/vermieter/3", data={"rolle": "vermieter", "benutzername": "otto", "name": "Ohnezugang",
                                                      "passwort": "passwort9", "passwort2": "passwort9"})
    post(x, "/login", data={"benutzername": "otto", "passwort": "passwort9"})
    ok(x.get("/"))

    # Zwei-Faktor-Anmeldung: einrichten, Anmeldung mit Code, Notfall-Code, Zurücksetzen durch den Admin
    import time
    import zweifaktor
    ok(x.get("/profil/passwort"))
    post(x, "/profil/zweifaktor/start")
    with x.session_transaction() as sitzung:
        geheimnis = sitzung["totp_neu"]
    assert "<svg" in ok(x.get("/profil/passwort")).get_data(as_text=True)
    jetzt = int(time.time() // 30)
    html = ok(x.post("/profil/zweifaktor/bestaetigen", data={"code": zweifaktor._hotp(geheimnis, jetzt)})).get_data(as_text=True)
    notfall = re.findall(r"<code>([0-9a-f]{4}-[0-9a-f]{4})</code>", html)
    assert len(notfall) == 8
    post(x, "/logout")
    assert x.post("/login", data={"benutzername": "otto", "passwort": "passwort9"}).headers["Location"].endswith("/login/code")
    assert x.get("/").status_code == 302                       # ohne Code nicht angemeldet
    ok(x.post("/login/code", data={"code": "000000"}))
    post(x, "/login/code", data={"code": zweifaktor._hotp(geheimnis, jetzt + 1)})
    ok(x.get("/"))
    post(x, "/logout")
    post(x, "/login", data={"benutzername": "otto", "passwort": "passwort9"})
    post(x, "/login/code", data={"code": notfall[0]})
    ok(x.get("/"))
    post(x, "/logout")
    post(x, "/login", data={"benutzername": "otto", "passwort": "passwort9"})
    ok(x.post("/login/code", data={"code": notfall[0]}))        # Notfall-Code gilt nur einmal
    post(c, "/einstellungen/admin/vermieter/3/zweifaktor-zuruecksetzen")
    x = app.test_client()
    post(x, "/login", data={"benutzername": "otto", "passwort": "passwort9"})
    ok(x.get("/"))
    post(c, "/logout")

    a = app.test_client()
    post(a, "/login", data={"benutzername": "anna", "passwort": "passwort1"})
    seite = ok(a.get("/immobilien/1")).get_data(as_text=True)
    assert ">OG<" in seite.replace("<span>", ">").replace("</span>", "<") and "/wohnungen/1\"" not in seite
    ok(a.get("/wohnungen/2"))
    ok(a.get("/wohnungen/1"), 403)
    ok(a.get("/einstellungen/admin/kostenarten"), 403)
    ok(a.get("/einstellungen/vermieter"))
    ok(a.get("/dokumente/2"), 403)  # Mieterordner einer fremden Wohnung
    ok(a.get("/dokumente/1"))       # gemeinsamer Mieterbeleg
    post(a, "/wohnungen/2/mieter", data={"name": "Neu", "von": "2026-01-01"})
    ok(a.post("/immobilien/1/buchungen", data={"datum": "2025-01-01", "text": "x", "art": "ausgabe", "ziel": "1",
                                                "betrag": "1", "bezahlt": "konto"}), 403)
    ok(a.post("/buchungen/1/loeschen"), 403)
    ok(a.post("/immobilien/1/vertraege", data={"art": "Gas"}), 403)  # Verträge der Immobilie nur Admin
    post(a, "/immobilien/1/vertraege", data={"art": "Strom Wohnung", "wohnung_id": "2", "seite": "wohnung"})
    ok(a.post("/immobilien/1/vertraege", data={"art": "Fremd", "wohnung_id": "1"}), 403)
    seite = ok(a.get("/immobilien/1?reiter=vertraege")).get_data(as_text=True)
    assert "<strong>Strom Wohnung</strong>" in seite and "<strong>Internet / TV</strong>" not in seite
    assert "<strong>Gebäudeversicherung</strong>" in seite
    # Hausgeld fremder Wohnungen bleibt für Eigentümer unsichtbar, eigenes ist sichtbar
    dbcon.execute("INSERT INTO buchung (immobilie_id, jahr, datum, text, art, betrag, hausgeld_eigentuemer_id, "
                  "hausgeld_wohnung_id) VALUES (1, 2026, '2026-03-01', 'HG fremd', 'einnahme', 99, 1, 1), "
                  "(1, 2026, '2026-03-01', 'HG eigen', 'einnahme', 77, 2, 2)")
    dbcon.commit()
    a.get("/immobilien/1?jahr=2026")
    seite = ok(a.get("/immobilien/1?reiter=buchungen")).get_data(as_text=True)
    assert "HG eigen" in seite and "HG fremd" not in seite
    dbcon.execute("DELETE FROM buchung WHERE text IN ('HG fremd', 'HG eigen')")
    dbcon.commit()
    seite = ok(a.get("/immobilien/1?reiter=dokumente&jahr=2024")).get_data(as_text=True)
    assert "Protokoll Versammlung" in seite and "Angebot Dach" not in seite
    ok(a.get("/ablage/1"))
    ok(a.get("/ablage/2"), 403)
    # gemeinsame Unterlagen der Immobilie: ansehen ja, kein Stift
    seite = ok(a.get("/immobilien/1?reiter=dokumente&jahr=2024&dok=ablage-1")).get_data(as_text=True)
    assert "/ablage/1?download=1" in seite and "/bearbeiten" not in seite
    a.get("/immobilien/1?jahr=2026")
    html = ok(a.get("/dokumente")).get_data(as_text=True)
    assert "Protokoll Versammlung" in html and "Angebot Dach" not in html
    ok(a.post("/immobilien/1/ablage", data={"kategorie": "sonstiges", "dateien": pdf_datei()},
              content_type="multipart/form-data"), 403)


def test_csrf():
    """POST ohne das versteckte Feld der Sitzung wird abgewiesen, mit Feld angenommen; Feld steckt in jedem POST-Formular."""
    import core
    core.CSRF_AKTIV = True
    try:
        c = app.test_client()
        seite = ok(c.get("/login")).get_data(as_text=True)
        assert re.search(r'<form[^>]*method="post"[^>]*><input type="hidden" name="_csrf" value="[^"]+">', seite)
        with c.session_transaction() as s:
            s["uid"] = 1
        r = ok(c.get("/profil"))
        assert r.headers["X-Frame-Options"] == "SAMEORIGIN" and r.headers["X-Content-Type-Options"] == "nosniff"
        token = re.search(r'name="_csrf" value="([^"]+)"', r.get_data(as_text=True)).group(1)
        daten = {"vorname": "Max", "name": "Vermieter", "email": ""}
        ok(c.post("/profil", data=daten), 302)
        with c.session_transaction() as s:
            assert any("Bitte noch einmal absenden" in m for _, m in s.pop("_flashes", []))
        ok(c.post("/profil", data={**daten, "_csrf": "falsch"}), 302)
        with c.session_transaction() as s:
            assert any("Bitte noch einmal absenden" in m for _, m in s.pop("_flashes", []))
        post(c, "/profil", data={**daten, "_csrf": token})
        assert ok(c.get("/health")).get_json()["status"] == "ok"
    finally:
        core.CSRF_AKTIV = False


def test_update(monkeypatch):
    """Hinweis auf neue Versionen: nur für Admins, nur wenn neuer, abschaltbar; ohne Netz (Abfrage ersetzt)."""
    import time
    import core
    import update
    assert update.versionsteile("v0.28.1") == (0, 28, 1) and update.versionsteile("1.0") is None
    assert update.versionsteile("0.10.0") > update.versionsteile("0.9.9")
    monkeypatch.setenv("NK_UPDATE_CHECK", "an")
    abgefragt = []

    def abfragen():
        abgefragt.append(1)
        core.einstellung_setzen("update_neueste", "99.0.0")
        core.einstellung_setzen("update_url", "https://example.org/release")
        core.einstellung_setzen("update_geprueft", str(int(time.time())))
    monkeypatch.setattr(update, "abfragen", abfragen)
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    with app.app_context():
        core.einstellung_setzen("update_pruefen", "1")
        core.einstellung_setzen("update_geprueft", str(int(time.time())))  # keine Hintergrund-Abfrage
        core.einstellung_setzen("update_neueste", core.VERSION)
    assert "Update verfügbar" not in ok(c.get("/immobilien/1")).get_data(as_text=True)
    post(c, "/einstellungen/update", data={"aktion": "jetzt", "pruefen": "on"})
    assert abgefragt
    assert "Update verfügbar: 99.0.0" in ok(c.get("/immobilien/1")).get_data(as_text=True)
    seite = ok(c.get("/einstellungen/info")).get_data(as_text=True)
    assert "Neue Version 99.0.0 verfügbar" in seite and "docker compose pull" in seite and "example.org/release" in seite
    post(c, "/einstellungen/update", data={})  # Haken aus
    assert "Update verfügbar" not in ok(c.get("/immobilien/1")).get_data(as_text=True)
    monkeypatch.setenv("NK_UPDATE_CHECK", "aus")
    post(c, "/einstellungen/update", data={"pruefen": "on"})
    seite = ok(c.get("/einstellungen/info")).get_data(as_text=True)
    assert "Update verfügbar" not in seite and "NK_UPDATE_CHECK=aus" in seite


def test_mietkonto():
    """Mietkonto: Beginn mit der ersten Zahlung, Teilzahlung, „alle bezahlt“, Soll bleibt bei Mietänderung,
    sonstige Forderung, Übernahme der NK-Abrechnung, Hinweis in der Prüfliste, Druck und PDF."""
    from datetime import date
    import core
    import mietkonto
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    r = c.post("/immobilien/neu", data={"name": "Musterhaus 3", "strasse": "Musterweg", "hausnummer": "3",
                                        "plz": "12345", "ort": "Musterstadt"}, content_type="multipart/form-data")
    iid = int(ok(r, 302).headers["Location"].rstrip("/").split("/")[-1])
    wid = int(post(c, f"/immobilien/{iid}/wohnungen/neu", data={"bezeichnung": "Haus", "wohnflaeche": "100"})
              .headers["Location"].split("/")[-1])
    post(c, f"/wohnungen/{wid}/mieter", data={"vorname": "Lea", "name": "Beispiel", "von": "2025-11-15",
                                             "vorauszahlung_monat": "150", "kaltmiete": "600", "mietart": ""})
    with app.app_context():
        mid = core.one("SELECT id FROM mietverhaeltnis WHERE wohnung_id = ?", (wid,))["id"]

        def kto(heute=date(2026, 1, 15), bis=None):
            return mietkonto.konto(core.one("SELECT * FROM mietverhaeltnis WHERE id = ?", (mid,)), bis, heute)
    seite = ok(c.get(f"/wohnungen/{wid}?reiter=mietkonto&jahr=2026")).get_data(as_text=True)
    assert 'name="m5_datum" value="" data-start="2026-05-01"' in seite  # Kalender öffnet im Monat der Zeile
    assert "Mietkonto 2026" in seite and "Noch keine Zahlung eingetragen" in seite and "750,00" in seite
    with app.app_context():
        assert kto()["stand"] == 0 and kto()["beginn"] is None  # ohne Zahlung zählt nichts

    # Zahlungen 2025: November voll, Dezember nur teilweise
    post(c, f"/mieter/{mid}/mietkonto", data={"jahr": "2025", "m11_kalt": "600", "m11_nk": "150", "m11_gezahlt": "750",
                                              "m11_datum": "2025-11-17", "m12_kalt": "600", "m12_nk": "150",
                                              "m12_gezahlt": "500", "m12_notiz": "Rest angekündigt"})
    with app.app_context():
        k = kto()
        assert k["beginn"] == (2025, 11) and k["jahre"][2025]["ende"] == 250
        assert k["stand"] == 1000  # Januar 2026 fällig und offen
        assert [z["monat"] for z in k["jahre"][2025]["zeilen"]] == [11, 12]
    post(c, f"/mieter/{mid}/mietkonto", data={"jahr": "2026", "aktion": "alle"})
    with app.app_context():
        assert kto()["stand"] == 250 and kto()["jahre"][2026]["zeilen"][0]["gezahlt"] == 750

    # Mieterhöhung: gespeicherte Monate behalten 600 €, künftige nutzen 650 €
    post(c, f"/mieter/{mid}", data={"von": "2025-11-15", "vorauszahlung_monat": "150", "kaltmiete": "650", "mietart": "",
                                    "kaution": "1.800", "notiz": "Kaution als Sparbuch\nbei der Bank"})
    seite = ok(c.get(f"/wohnungen/{wid}?reiter=vertraege")).get_data(as_text=True)
    assert "1.800,00 €" in seite
    assert '<textarea name="notiz" rows="2">Kaution als Sparbuch' in ok(c.get(f"/wohnungen/{wid}?reiter=mieter")).get_data(as_text=True)
    with app.app_context():
        k = kto(bis=2027)
        assert k["jahre"][2025]["zeilen"][1]["kaltmiete"] == 600 and k["jahre"][2026]["zeilen"][0]["kaltmiete"] == 600
        assert k["jahre"][2027]["zeilen"][0]["kaltmiete"] == 650

    # Sonstige Forderung und Ergebnis der Betriebskostenabrechnung 2025
    post(c, f"/mieter/{mid}/mietkonto/neu", data={"jahr": "2026", "text": "Mahngebühr", "betrag": "5"})
    post(c, f"/wohnungen/{wid}/kosten?jahr=2025", data={"kostenart_id": "1", "betrag": "400", "mv_id": str(mid)})
    seite = ok(c.get(f"/wohnungen/{wid}?reiter=mietkonto&jahr=2026")).get_data(as_text=True)
    assert "Betriebskostenabrechnung 2025: Nachzahlung" in seite and "Ins Mietkonto übernehmen" in seite
    assert "steht noch nicht im Mietkonto" in ok(c.get(f"/wohnungen/{wid}?jahr=2026")).get_data(as_text=True)
    post(c, f"/mieter/{mid}/mietkonto/neu", data={"jahr": "2026", "aktion": "abrechnung"})
    assert "steht noch nicht im Mietkonto" not in ok(c.get(f"/wohnungen/{wid}?jahr=2026")).get_data(as_text=True)
    seite = ok(c.get(f"/wohnungen/{wid}?reiter=mietkonto&jahr=2026")).get_data(as_text=True)
    assert "Ins Mietkonto übernehmen" not in seite and "Mahngebühr" in seite
    with app.app_context():
        k = kto()
        nk = next(z for z in k["jahre"][2026]["zeilen"] if z["name"].startswith("Betriebskosten"))
        assert nk["soll"] > 0 and k["stand"] == round(255 + nk["soll"], 2)
    assert "Mietrückstand Lea Beispiel" in ok(c.get(f"/wohnungen/{wid}")).get_data(as_text=True)
    assert "Mietrückstand Lea Beispiel" in ok(c.get(f"/immobilien/{iid}")).get_data(as_text=True)
    assert "lassen.." not in ok(c.get(f"/wohnungen/{wid}")).get_data(as_text=True)  # kein doppelter Punkt

    druck = ok(c.get(f"/mieter/{mid}/mietkonto/druck?jahr=2026")).get_data(as_text=True)
    assert "Mietkonto 2026" in druck and "Mahngebühr" in druck and "Übertrag aus 2025" in druck
    alle = ok(c.get(f"/mieter/{mid}/mietkonto/druck?jahr=2026&alle=1")).get_data(as_text=True)
    assert "Mietkonto 2025 – 2026" in alle and "Rest angekündigt" in alle
    pdf = ok(c.get(f"/mieter/{mid}/mietkonto/druck?jahr=2026&alle=1&pdf=1"))
    assert pdf.data[:4] == b"%PDF" and "Mietkonto 2025-2026" in pdf.headers["Content-Disposition"]

    with app.app_context():
        zid = core.one("SELECT id FROM mietzahlung WHERE text = 'Mahngebühr'")["id"]
    post(c, f"/mietzahlung/{zid}/loeschen")
    with app.app_context():
        assert not core.one("SELECT 1 FROM mietzahlung WHERE text = 'Mahngebühr'")

    # Vorauszahlung aus dem Mietkonto: erst wenn alle Monate erfasst und voll bezahlt sind; von Hand hat Vorrang
    def partei(j):
        with app.app_context():
            erg = __import__("immobilien").berechnung(core.one("SELECT * FROM immobilie WHERE id = ?", (iid,)), j)
            return erg["wohnungen"][wid]["parteien"][0], (wid, mid) in erg["vz_gespeichert"]
    assert partei(2025)[1] is False  # Dezember nur teilweise bezahlt
    seite = ok(c.get(f"/wohnungen/{wid}?jahr=2025")).get_data(as_text=True)
    assert "Im Mietkonto fehlen 250,00 €" in seite and "aus dem Mietkonto</small>" not in seite
    post(c, f"/mieter/{mid}/mietkonto", data={"jahr": "2027", "m1_gezahlt": "800"})
    assert "erst 1 von 12 Monaten" in ok(c.get(f"/wohnungen/{wid}?jahr=2027")).get_data(as_text=True)
    c.get(f"/wohnungen/{wid}?jahr=2025")
    post(c, f"/mieter/{mid}/mietkonto", data={"jahr": "2025", "m11_gezahlt": "750", "m12_gezahlt": "750"})
    p, fest = partei(2025)
    assert fest and p["vorauszahlung"] == 300 and p["saldo"] == round(p["summe"] - 300, 2)
    seite = ok(c.get(f"/wohnungen/{wid}?jahr=2025")).get_data(as_text=True)
    assert "✓ aus dem Mietkonto" in seite and 'placeholder="300,00"' in seite and "noch nicht gespeichert" not in seite
    assert "300,00 €" in ok(c.get(f"/wohnungen/{wid}/export/brief?partei={mid}")).get_data(as_text=True)
    post(c, f"/wohnungen/{wid}/vorauszahlungen", data={f"vz_{mid}": "280"})
    assert partei(2025)[0]["vorauszahlung"] == 280
    assert "laut Mietkonto 300,00 €" in ok(c.get(f"/wohnungen/{wid}?jahr=2025")).get_data(as_text=True)
    post(c, f"/wohnungen/{wid}/vorauszahlungen", data={f"vz_{mid}": ""})  # leeren = wieder automatisch
    assert partei(2025)[0]["vorauszahlung"] == 300


def test_vertrag_beleg():
    """Unterlage am Vertrag zugleich als Beleg an eine Buchung; Belege der Buchungen erscheinen beim Vertrag."""
    import core
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    r = c.post("/immobilien/neu", data={"name": "Musterhof 5", "strasse": "Musterweg", "hausnummer": "5",
                                        "plz": "12345", "ort": "Musterstadt"}, content_type="multipart/form-data")
    iid = int(ok(r, 302).headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        ka = core.one("SELECT id FROM kostenart WHERE name = 'Gebäudeversicherung'")["id"]
    post(c, f"/immobilien/{iid}/buchungen?jahr=2026", data={"datum": "2026-02-01", "text": "Beitrag Versicherung",
                                                            "art": "ausgabe", "ziel": str(ka), "betrag": "900", "bezahlt": "konto"})
    vertrag = {"art": "Gebäudeversicherung", "anbieter": "Muster AG", "betrag": "900", "zahlweise": "jaehrlich",
               "verlaengerung": "12", "frist": "3", "kostenart_id": str(ka), "seite": "immobilie"}
    post(c, f"/immobilien/{iid}/vertraege", data=vertrag)
    with app.app_context():
        vid = core.one("SELECT id FROM vertrag WHERE immobilie_id = ?", (iid,))["id"]
        bid = core.one("SELECT id FROM buchung WHERE immobilie_id = ?", (iid,))["id"]
    seite = ok(c.get(f"/immobilien/{iid}?reiter=vertraege&vertrag={vid}&jahr=2026")).get_data(as_text=True)
    assert 'name="beleg_buchung"' in seite and "Beitrag Versicherung (900,00 €)" in seite
    post(c, f"/vertraege/{vid}", data={**vertrag, "beleg_buchung": str(bid), "unterlagen_neu": pdf_datei("Beitragsrechnung.pdf")},
         content_type="multipart/form-data")
    with app.app_context():
        b = core.one("SELECT * FROM buchung WHERE id = ?", (bid,))
        dok = core.one("SELECT * FROM dokument WHERE id = ?", (b["dokument_id"],))
        abl = core.one("SELECT * FROM ablage WHERE vertrag_id = ?", (vid,))
    assert dok and dok["jahr"] == 2026 and abl and dok["pfad"] != abl["pfad"]
    assert os.path.getsize(os.path.join(TMP, "dokumente", dok["pfad"])) == os.path.getsize(os.path.join(TMP, "dokumente", abl["pfad"]))
    seite = ok(c.get(f"/immobilien/{iid}?reiter=vertraege&jahr=2026")).get_data(as_text=True)
    assert "✓ 2026 gebucht: 900,00 €" in seite and 'title="Beleg der Buchung vom' in seite and "Beitrag Versicherung" in seite
    assert "Unterlagen:</span>" in seite and "Beitragsrechnung" in seite
    assert 'name="beleg_buchung"' not in ok(c.get(f"/immobilien/{iid}?reiter=vertraege&vertrag={vid}")).get_data(as_text=True)
    # Buchung ohne Beleg (z. B. aus dem Dauerauftrag): Unterlage des Vertrags als Beleg übernehmen
    neu = {"datum": "2026-06-01", "text": "Nachtrag Versicherung", "art": "ausgabe", "ziel": str(ka), "betrag": "50",
           "bezahlt": "konto"}
    post(c, f"/immobilien/{iid}/buchungen?jahr=2026", data=neu)
    with app.app_context():
        bid2 = core.one("SELECT id FROM buchung WHERE text = 'Nachtrag Versicherung'")["id"]
    seite = ok(c.get(f"/immobilien/{iid}?reiter=buchungen&jahr=2026")).get_data(as_text=True)
    assert "aus Vertrag" in seite
    seite = ok(c.get(f"/immobilien/{iid}?reiter=buchungen&jahr=2026&buchung={bid2}&beleg=a{abl['id']}")).get_data(as_text=True)
    assert 'name="beleg_vorhanden"' in seite and f'value="a{abl["id"]}" selected' in seite
    assert f'value="d{dok["id"]}"' in seite  # Beleg der anderen Buchung mitbenutzbar
    post(c, f"/buchungen/{bid2}", data={**neu, "beleg_vorhanden": f"a{abl['id']}"})
    with app.app_context():
        dok2 = core.one("SELECT d.* FROM buchung b JOIN dokument d ON d.id = b.dokument_id WHERE b.id = ?", (bid2,))
    assert dok2 and dok2["pfad"] != abl["pfad"] and os.path.exists(os.path.join(TMP, "dokumente", dok2["pfad"]))
    assert "aus Vertrag" not in ok(c.get(f"/immobilien/{iid}?reiter=buchungen&jahr=2026")).get_data(as_text=True)
    # Ein Schreiben für mehrere Kosten: vorhandenen Beleg des Jahres mitbenutzen (keine Kopie)
    post(c, f"/immobilien/{iid}/buchungen?jahr=2026", data={**neu, "text": "Straßenreinigung", "betrag": "4,20"})
    with app.app_context():
        bid3 = core.one("SELECT id FROM buchung WHERE text = 'Straßenreinigung'")["id"]
    post(c, f"/buchungen/{bid3}", data={**neu, "text": "Straßenreinigung", "betrag": "4,20", "beleg_vorhanden": f"d{dok['id']}"})
    with app.app_context():
        assert core.one("SELECT dokument_id FROM buchung WHERE id = ?", (bid3,))["dokument_id"] == dok["id"]


def test_hausmeisterkasse():
    """Auslagen des Hausmeisters: normale Buchung mit „Kasse“, Erstattung per Haken, Liste als PDF mit Belegen."""
    import core
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    r = c.post("/immobilien/neu", data={"name": "Kassenhof 3", "strasse": "Musterweg", "hausnummer": "3",
                                        "plz": "12345", "ort": "Musterstadt"}, content_type="multipart/form-data")
    iid = int(ok(r, 302).headers["Location"].rstrip("/").split("/")[-1])
    # ohne Hausmeister und ohne Auslagen kein Reiter
    assert "reiter=kasse" not in ok(c.get(f"/immobilien/{iid}?jahr=2026")).get_data(as_text=True)
    # Hausmeister ohne Zugang anlegen und in den Einstellungen zuordnen
    post(c, "/einstellungen/admin/vermieter/neu", data={"vorname": "Hans", "name": "Hausmeister", "rolle": "ohne_zugang"})
    with app.app_context():
        hm = core.one("SELECT id FROM benutzer WHERE name = 'Hausmeister'")["id"]
        ka = core.one("SELECT id FROM kostenart WHERE name = 'Gartenpflege'")["id"]
    assert f'name="hm_{iid}"' in ok(c.get("/einstellungen/admin/hausmeisterkasse")).get_data(as_text=True)
    post(c, "/einstellungen/admin/hausmeisterkasse", data={f"hm_{iid}": str(hm)})
    seite = ok(c.get(f"/immobilien/{iid}?reiter=kasse&jahr=2026")).get_data(as_text=True)
    assert "Hans Hausmeister" in seite and "die Kasse steht auf null" in seite
    # Auslagen direkt im Reiter erfassen (eine mit Beleg) und eine aus dem Vorjahr
    r = post(c, f"/immobilien/{iid}/buchungen?jahr=2026", data={"datum": "2026-03-02", "text": "Drahtbürste", "ziel": str(ka),
                                                                "betrag": "12,90", "art": "ausgabe", "bezahlt": "bar",
                                                                "reiter": "kasse", "beleg": pdf_datei("Bon.pdf")},
             content_type="multipart/form-data")
    assert "reiter=kasse" in r.headers["Location"]
    post(c, f"/immobilien/{iid}/buchungen?jahr=2026", data={"datum": "2026-05-10", "text": "Benzin Rasenmäher", "ziel": str(ka),
                                                            "betrag": "20", "art": "ausgabe", "bezahlt": "bar", "reiter": "kasse"})
    post(c, f"/immobilien/{iid}/buchungen?jahr=2025", data={"datum": "2025-12-20", "text": "Streusalz", "ziel": str(ka),
                                                            "betrag": "7,10", "art": "ausgabe", "bezahlt": "bar"})
    with app.app_context():
        ids = {b["text"]: b["id"] for b in core.rows("SELECT id, text FROM buchung WHERE immobilie_id = ?", (iid,))}
        assert core.one("SELECT betrag FROM kosten WHERE immobilie_id = ? AND jahr = 2026 AND kostenart_id = ?",
                        (iid, ka))["betrag"] == 32.9  # ganz normal umgelegt
    seite = ok(c.get(f"/immobilien/{iid}?reiter=kasse&jahr=2026")).get_data(as_text=True)
    assert "40,00 €" in seite and "Streusalz" in seite and "2 ohne Beleg" in seite  # auch das Vorjahr
    html = ok(c.get(f"/immobilien/{iid}/hausmeisterkasse/liste")).get_data(as_text=True)
    assert "offene Auslagen" in html and "Drahtbürste" in html and "40,00 €" in html and "Hans Hausmeister" in html
    # zwei von drei erstatten
    r = post(c, f"/immobilien/{iid}/hausmeisterkasse/erstatten",
             data={"auslage": [str(ids["Drahtbürste"]), str(ids["Streusalz"])], "datum": "2026-12-01"})
    seite = ok(c.get(f"/immobilien/{iid}?reiter=kasse&jahr=2026")).get_data(as_text=True)
    assert "20,00 €" in seite and "Streusalz" not in seite and "01.12.2026" in seite
    r = ok(c.get(f"/immobilien/{iid}/hausmeisterkasse/liste?datum=2026-12-01&pdf=1"))
    assert r.mimetype == "application/pdf" and len(PdfReader(io.BytesIO(r.data)).pages) >= 2  # Liste + Beleg
    # zurücknehmen
    post(c, f"/immobilien/{iid}/hausmeisterkasse/rueckgaengig", data={"datum": "2026-12-01"})
    with app.app_context():
        assert core.one("SELECT COUNT(*) AS n FROM buchung WHERE immobilie_id = ? AND erstattet IS NULL", (iid,))["n"] == 3
    # fremde Buchung (Konto) lässt sich nicht erstatten
    post(c, f"/immobilien/{iid}/buchungen?jahr=2026", data={"datum": "2026-06-01", "text": "Rechnung Gärtner", "ziel": str(ka),
                                                            "betrag": "300", "art": "ausgabe", "bezahlt": "konto"})
    with app.app_context():
        konto = core.one("SELECT id FROM buchung WHERE text = 'Rechnung Gärtner'")["id"]
    ok(c.post(f"/immobilien/{iid}/hausmeisterkasse/erstatten", data={"auslage": [str(konto)]}), 302)
    with app.app_context():
        assert core.one("SELECT erstattet FROM buchung WHERE id = ?", (konto,))["erstattet"] is None


def test_angemeldet_bleiben(monkeypatch):
    """Profil → Sicherheit: Laufzeit der Anmeldung je Benutzer, eigener Cookie-Name, abgelaufene Sitzung endet."""
    import time

    import core
    c = app.test_client()
    with app.app_context():
        core.exe("UPDATE benutzer SET passwort_hash = ? WHERE id = 1",
                 (__import__("werkzeug.security").security.generate_password_hash("geheim123"),))
        name = core.one("SELECT benutzername FROM benutzer WHERE id = 1")["benutzername"]
    r = ok(c.post("/login", data={"benutzername": name, "passwort": "geheim123"}), 302)
    cookie = r.headers.get("Set-Cookie", "")
    assert cookie.startswith("immobilienverwalter=") and "Expires=" in cookie
    with c.session_transaction() as s:
        assert s["uid"] == 1 and s["_tage"] == 30 and s.permanent
    seite = ok(c.get("/profil/passwort")).get_data(as_text=True)
    assert "Angemeldet bleiben" in seite and '<option value="30" selected>' in seite

    post(c, "/profil/angemeldet", data={"angemeldet_tage": "180"})
    with c.session_transaction() as s:
        assert s["_tage"] == 180 and s.permanent
    with app.app_context():
        assert core.one("SELECT angemeldet_tage FROM benutzer WHERE id = 1")["angemeldet_tage"] == 180
    # ungültiger Wert → Standard
    post(c, "/profil/angemeldet", data={"angemeldet_tage": "9999"})
    with c.session_transaction() as s:
        assert s["_tage"] == 30

    # Sitzung, die vor 40 Tagen zuletzt benutzt wurde: bei 30 Tagen abgemeldet, bei 90 Tagen noch angemeldet
    echt = time.time
    for tage, angemeldet in ((30, False), (90, True), (0, False)):
        with app.test_request_context():
            sitzung = app.session_interface.session_class({"uid": 1, "_tage": tage, "_permanent": bool(tage)})
            monkeypatch.setattr(time, "time", lambda: echt() - 40 * 86400)
            wert = app.session_interface.get_signing_serializer(app).dumps(dict(sitzung))
            monkeypatch.setattr(time, "time", echt)
        x = app.test_client()
        x.set_cookie("immobilienverwalter", wert)
        r = x.get("/profil/passwort")
        assert (r.status_code == 200) == angemeldet, (tage, r.status_code)

    # Anmeldung im Browser bis zum Schließen: Cookie ohne Ablaufdatum
    with app.app_context():
        core.exe("UPDATE benutzer SET angemeldet_tage = 0 WHERE id = 1")
    r = ok(app.test_client().post("/login", data={"benutzername": name, "passwort": "geheim123"}), 302)
    assert "Expires=" not in r.headers.get("Set-Cookie", "")
    with app.app_context():
        core.exe("UPDATE benutzer SET angemeldet_tage = 30 WHERE id = 1")


def test_kassenpruefung():
    """Unterlagen für die Kassenprüfung: Belegnummern, Summen, Hausgeld Soll/Ist, Rücklage, Kasse, PDF mit Stempel."""
    import core
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    r = c.post("/immobilien/neu", data={"name": "Prüfhof 5", "strasse": "Musterweg", "hausnummer": "5", "plz": "12345",
                                        "ort": "Musterstadt", "weg": "on"}, content_type="multipart/form-data")
    iid = int(ok(r, 302).headers["Location"].rstrip("/").split("/")[-1])
    post(c, f"/immobilien/{iid}/wohnungen/neu", data={"bezeichnung": "P1", "wohnflaeche": "50", "mea": "500/1000",
                                                      "eigentuemer_id": "1"})
    with app.app_context():
        ka = core.one("SELECT id FROM kostenart WHERE name = 'Gartenpflege'")["id"]
        wid = core.one("SELECT id FROM wohnung WHERE immobilie_id = ?", (iid,))["id"]
    url = f"/immobilien/{iid}/buchungen?jahr=2026"
    post(c, url, data={"datum": "2026-03-01", "text": "Gärtner März", "ziel": str(ka), "betrag": "100", "art": "ausgabe",
                       "bezahlt": "konto", "beleg": pdf_datei("Rechnung.pdf")}, content_type="multipart/form-data")
    post(c, url, data={"datum": "2026-02-01", "text": "Benzin", "ziel": str(ka), "betrag": "15", "art": "ausgabe",
                       "bezahlt": "bar"})
    post(c, url, data={"datum": "2026-04-01", "text": "PV-Vergütung", "ziel": "ruecklage", "betrag": "50",
                       "art": "einnahme", "bezahlt": "konto"})
    post(c, url, data={"datum": "2026-01-05", "text": "Hausgeld Januar", "ziel": f"w{wid}", "betrag": "200",
                       "art": "einnahme", "bezahlt": "konto"})
    post(c, f"/immobilien/{iid}/dauerauftraege?jahr=2026", data={"text": "Hausgeld", "ziel": f"w{wid}", "art": "einnahme",
                                                                 "betrag": "200", "rhythmus": "monat", "von": "2026-01-01",
                                                                 "bis": "2026-12-31", "einzeln": "on"})
    with app.app_context():  # zweite Buchung nutzt denselben Beleg mit
        g = core.one("SELECT dokument_id FROM buchung WHERE text = 'Gärtner März'")["dokument_id"]
        core.exe("INSERT INTO buchung (immobilie_id, jahr, datum, text, art, kostenart_id, betrag, bezahlt, dokument_id) "
                 "VALUES (?, 2026, '2026-03-02', 'Gärtner Nachtrag', 'ausgabe', ?, 10, 'konto', ?)", (iid, ka, g))
    seite = ok(c.get(f"/immobilien/{iid}?reiter=buchungen&jahr=2026")).get_data(as_text=True)
    assert f"/immobilien/{iid}/kassenpruefung" in seite and "PDF mit Belegen" in seite
    html = ok(c.get(f"/immobilien/{iid}/kassenpruefung?jahr=2026")).get_data(as_text=True)
    assert "Unterlagen für die Kassenprüfung 2026" in html and "Prüfvermerk" in html
    zeilen = re.findall(r'<td class="nr">(\d+)</td>\s*<td class="datum">([\d.]+)</td>\s*<td>([^<]+)', html)
    assert [(n, t) for n, _, t in zeilen] == [("1", "Benzin"), ("2", "Gärtner März"), ("3", "Gärtner Nachtrag"),
                                              ("4", "PV-Vergütung")]  # nach Datum, ohne Hausgeld
    assert "s. Nr. 2" in html and "Ohne Beleg: Nr. 1, 4." in html
    hg = html.split("Hausgeld der Eigentümer")[1].split("</table>")[0]
    assert "2.400,00 €" in hg and "200,00 €" in hg and "2.200,00 €" in hg  # Soll 12 × 200, eingegangen 200
    assert "Hausmeisterkasse" in html and "Noch nicht erstattet: 1 Auslage" in html
    assert "Rücklage 31.12.2026" in html
    r = ok(c.get(f"/immobilien/{iid}/kassenpruefung?jahr=2026&pdf=1"))
    pdf = PdfReader(io.BytesIO(r.data))
    assert r.mimetype == "application/pdf" and "Beleg Nr. 2 · 2026" in pdf.pages[-1].extract_text()
    assert sum("Beleg Nr." in p.extract_text() for p in pdf.pages) == 1  # gemeinsamer Beleg nur einmal angehängt


def test_ausgleich_eigentuemer():
    """Nachzahlungen/Guthaben der Eigentümer: übernehmen, bezahlen, Teilzahlung, Erinnerung, kein Einfluss auf Hausgeld."""
    import core
    from datetime import date
    j = date.today().year - 1  # abgeschlossenes Jahr
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    r = c.post("/immobilien/neu", data={"name": "Ausgleichhof", "weg": "on"}, content_type="multipart/form-data")
    iid = int(ok(r, 302).headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        for n in ("Anna", "Bernd", "Carla"):
            core.exe("INSERT INTO benutzer (benutzername, passwort_hash, vorname, name, rolle) VALUES (?, '', ?, 'Muster', ?)",
                     (f"~ag{n}", n, core.OHNE_ZUGANG))
        eigs = [core.one("SELECT id FROM benutzer WHERE benutzername = ?", (f"~ag{n}",))["id"] for n in ("Anna", "Bernd", "Carla")]
    for n, e in (("A1", eigs[0]), ("A2", eigs[0]), ("B1", eigs[1]), ("C1", eigs[2])):
        post(c, f"/immobilien/{iid}/wohnungen/neu", data={"bezeichnung": n, "mea": "250/1000", "eigentuemer_id": str(e)})
    with app.app_context():
        ka = core.one("SELECT id FROM kostenart WHERE name = 'Gartenpflege'")["id"]
        wid = {w["bezeichnung"]: w["id"] for w in core.rows("SELECT * FROM wohnung WHERE immobilie_id = ?", (iid,))}
    post(c, f"/immobilien/{iid}/buchungen?jahr={j}", data={"datum": f"{j}-03-01", "text": "Gärtner", "ziel": str(ka),
                                                           "betrag": "400", "art": "ausgabe", "bezahlt": "konto"})
    # je Wohnung 100 €: Anna 60 + 90 gezahlt → 50 Nachzahlung; Bernd 130 → 30 Guthaben; Carla ohne Hausgeld → kein Ergebnis
    post(c, f"/immobilien/{iid}/hausgeld?jahr={j}", data={f"hg_{wid['A1']}": "60", f"hg_{wid['A2']}": "90", f"hg_{wid['B1']}": "130"})
    url = f"/immobilien/{iid}?jahr={j}"

    def seite(u=url):
        return ok(c.get(u)).get_data(as_text=True)

    def zeile(n):
        with app.app_context():
            return core.one("SELECT * FROM ausgleich WHERE immobilie_id = ? AND name = ?", (iid, n))

    html = seite()
    assert "Anna Muster: 50,00 € Nachzahlung" in html and "Bernd Muster: 30,00 € Guthaben" in html
    assert "Carla Muster: " not in html
    assert f"Eigentümer-Abrechnung {j}: Ergebnis von Anna Muster, Bernd Muster noch nicht" in html
    assert "noch nicht übernommen" not in seite(f"/immobilien/{iid}?jahr={j + 1}")  # noch ungenutzt: im Folgejahr kein Lärm
    neu = f"/immobilien/{iid}/ausgleich/neu"
    post(c, neu, data={"jahr": j, "aktion": "abrechnung", "eigentuemer": eigs[0]})
    assert zeile("Anna Muster")["betrag"] == 50 and not zeile("Bernd Muster")
    assert f"Eigentümer-Abrechnung {j}: Ergebnis von Bernd Muster noch nicht" in seite(f"/immobilien/{iid}?jahr={j + 1}")
    post(c, neu, data={"jahr": j, "aktion": "abrechnung"})
    post(c, neu, data={"jahr": j, "aktion": "abrechnung"})  # zweimal: keine Doppel
    a, b = zeile("Anna Muster"), zeile("Bernd Muster")
    assert b["betrag"] == -30
    for u in (url, f"/immobilien/{iid}?jahr={j + 1}"):  # Erinnerung auch im Folgejahr
        html = seite(u)
        assert f"Nachzahlung {j} von Anna Muster: 50,00 € noch offen" in html
        assert f"Guthaben {j} für Bernd Muster: 30,00 € noch nicht ausgezahlt" in html
    assert "€ noch offen" not in seite(f"/immobilien/{iid}?jahr={j - 1}")
    # Anna Teilzahlung, Bernd nur Datum = voll ausgezahlt
    form = {"jahr": j, f"a{a['id']}_art": "nachzahlung", f"a{a['id']}_betrag": "50,00", f"a{a['id']}_gezahlt": "20",
            f"a{a['id']}_datum": f"{j + 1}-02-01", f"a{b['id']}_art": "guthaben", f"a{b['id']}_betrag": "30,00",
            f"a{b['id']}_gezahlt": "", f"a{b['id']}_datum": f"{j + 1}-02-02"}
    post(c, f"/immobilien/{iid}/ausgleich", data=form)
    assert zeile("Bernd Muster")["gezahlt"] == 30 and zeile("Bernd Muster")["betrag"] == -30
    html = seite()
    assert "Anna Muster: 30,00 € noch offen" in html and "Guthaben" in html and "nicht ausgezahlt" not in html
    # Zahlungen ändern weder Hausgeld noch Ergebnis; spätere Kosten fallen als Abweichung auf
    assert "Abrechnung ergibt jetzt" not in html
    post(c, f"/immobilien/{iid}/buchungen?jahr={j}", data={"datum": f"{j}-04-01", "text": "Hecke", "ziel": str(ka),
                                                           "betrag": "40", "art": "ausgabe", "bezahlt": "konto"})
    html = seite()
    assert "Abrechnung ergibt jetzt 70,00 € Nachzahlung" in html and "Abrechnung ergibt jetzt 20,00 € Guthaben" in html
    form[f"a{a['id']}_betrag"], form[f"a{a['id']}_gezahlt"] = "70", "70"
    post(c, f"/immobilien/{iid}/ausgleich", data=form)
    assert "Alles ausgeglichen" in seite() and "€ noch offen" not in seite()
    # Von Hand, auch frühere Eigentümer; doppelter Name wird abgelehnt
    post(c, neu, data={"jahr": j, "name": "Dora Früher", "art": "nachzahlung", "betrag": "12,50"})
    assert zeile("Dora Früher")["gezahlt"] is None and "Dora Früher: 12,50 € noch offen" in seite()
    c.post(neu, data={"jahr": j, "name": "Dora Früher", "betrag": "1"})
    c.post(neu, data={"jahr": date.today().year, "aktion": "abrechnung"})  # laufendes Jahr: abgelehnt
    with c.session_transaction() as s:
        assert len([1 for kat, _m in s.pop("_flashes", []) if kat == "fehler"]) == 2
    with app.app_context():
        assert core.one("SELECT COUNT(*) AS n FROM ausgleich WHERE immobilie_id = ?", (iid,))["n"] == 3
    post(c, f"/ausgleich/{zeile('Dora Früher')['id']}/loeschen")
    assert not zeile("Dora Früher")
    with c.session_transaction() as s:  # nur Admin
        s["uid"] = eigs[0]
    assert c.post(neu, data={"jahr": j, "name": "X", "betrag": "1"}).status_code in (302, 403) and not zeile("X")
    with c.session_transaction() as s:
        s.clear()
        s["uid"] = 1
    post(c, f"/immobilien/{iid}/loeschen")
    with app.app_context():
        assert not core.one("SELECT 1 FROM ausgleich")


def test_pruefliste():
    """Liste „Bitte prüfen“: ausblenden, einklappen, Startjahr, Offenes aus dem Vorjahr, Kostenart jetzt beim Haus."""
    import core
    from datetime import date
    j = date.today().year
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    r = c.post("/immobilien/neu", data={"name": "Prüflistenhof", "weg": "on"}, content_type="multipart/form-data")
    iid = int(ok(r, 302).headers["Location"].rstrip("/").split("/")[-1])
    post(c, f"/immobilien/{iid}/wohnungen/neu", data={"bezeichnung": "L1", "mea": "1000/1000", "eigentuemer_id": "1"})
    with app.app_context():
        wid = core.one("SELECT id FROM wohnung WHERE immobilie_id = ?", (iid,))["id"]
        ka = {k["name"]: k["id"] for k in core.rows("SELECT * FROM kostenart WHERE aktiv = 1")}
        namen = ["Gartenpflege", "Gebäudereinigung", "Schornsteinfeger", "Aufzug", "Verwaltung"]
        for n in namen:
            core.exe("INSERT INTO kosten (immobilie_id, jahr, kostenart_id, betrag) VALUES (?, ?, ?, 10)", (iid, j - 1, ka[n]))
        for n in ("Hausmeister", "Müllentsorgung"):
            core.exe("INSERT INTO kosten (immobilie_id, jahr, wohnung_id, kostenart_id, betrag) VALUES (?, ?, ?, ?, 10)",
                     (iid, j - 1, wid, ka[n]))
    url, akt = f"/immobilien/{iid}?jahr={j}", f"/immobilien/{iid}/pruefliste"

    def seite(u=url):
        return ok(c.get(u)).get_data(as_text=True)

    html = seite()
    assert "weitere anzeigen" in html and "weniger anzeigen" in html and f"{j - 1} nicht mehr beachten" in html
    # Hausmeister jetzt für das ganze Haus gebucht: kein Hinweis mehr bei der Wohnung, Müll schon
    assert "„Hausmeister“ war" in html
    post(c, f"/immobilien/{iid}/buchungen?jahr={j}", data={"datum": f"{j}-01-01", "text": "HM", "ziel": str(ka["Hausmeister"]),
                                                           "betrag": "5", "art": "ausgabe", "bezahlt": "konto"})
    html = seite()
    assert "„Hausmeister“ war" not in html and "„Müllentsorgung“ war" in html
    # Ausblenden wirkt je Jahr, auch auf der Seite des Mietobjekts, und ist umkehrbar
    text = f"L1: „Müllentsorgung“ war {j - 1} bei den Kosten der Wohnung, {j} noch nicht."
    r = post(c, akt, data={"jahr": j, "text": text, "aktion": "ausblenden", "next": f"/wohnungen/{wid}?"})
    assert r.headers["Location"].rstrip("?").endswith(f"/wohnungen/{wid}")
    for u in (url, f"/wohnungen/{wid}?jahr={j}"):
        html = seite(u)
        assert "1 Hinweis ausgeblendet" in html and text in html.split("ausgeblendet <span")[1]
        assert text not in html.split("ausgeblendet <span")[0]
    assert post(c, akt, data={"jahr": j, "text": text, "aktion": "einblenden", "next": "//boese.example"}).headers["Location"] \
        .endswith(f"/immobilien/{iid}")
    assert "ausgeblendet <span" not in seite()
    # Fehler (rot) lassen sich nicht ausblenden
    post(c, f"/immobilien/{iid}/wohnungen/neu", data={"bezeichnung": "Ohne MEA", "eigentuemer_id": "1"})
    post(c, f"/immobilien/{iid}/buchungen?jahr={j}", data={"datum": f"{j}-01-02", "text": "Aufzug", "ziel": str(ka["Aufzug"]),
                                                           "betrag": "5", "art": "ausgabe", "bezahlt": "konto"})
    fehler = "Ohne MEA: Keine MEA hinterlegt. Kosten nach MEA entfallen auf dieses Mietobjekt mit 0 €."
    assert fehler in seite()
    post(c, akt, data={"jahr": j, "text": fehler, "aktion": "ausblenden"})
    assert "ausgeblendet <span" not in seite() and fehler in seite()
    # Startjahr: Vorjahr meldet nichts mehr, weder im Vergleich noch in seiner eigenen Liste
    assert "Bitte prüfen (" in seite(f"/immobilien/{iid}?jahr={j - 1}")
    post(c, akt, data={"jahr": j, "aktion": "startjahr"})
    html = seite()
    assert f"{j - 1} gab es" not in html and f"war {j - 1}" not in html and "nicht mehr beachten" not in html and fehler in html
    assert "Bitte prüfen (" not in seite(f"/immobilien/{iid}?jahr={j - 1}")
    assert "ist noch nicht fertig" not in html
    # Startjahr im Vorjahr: Offenes aus dem Vorjahr steht als ein Punkt in der Liste des neuen Jahres
    post(c, f"/immobilien/{iid}/stammdaten", data={"name": "Prüflistenhof", "weg": "on", "pruefen_ab": str(j - 1)})
    html = seite()
    assert f"{j - 1} nicht mehr beachten" in html  # zu frühes Startjahr lässt sich mit einem Klick korrigieren
    assert f"{j - 1} ist noch nicht fertig:" in html and f"Gartenpflege: {j - 1} gab es" in html
    # und das Ergebnis der Eigentümer-Abrechnung wird im neuen Jahr angemahnt, auch ohne vorherige Nutzung
    with app.app_context():
        wids = [w["id"] for w in core.rows("SELECT id FROM wohnung WHERE immobilie_id = ?", (iid,))]
    post(c, f"/immobilien/{iid}/hausgeld?jahr={j - 1}", data={f"hg_{w}": "3" for w in wids})
    assert f"Eigentümer-Abrechnung {j - 1}: Ergebnis von" in seite()
    c.post(f"/immobilien/{iid}/stammdaten", data={"name": "Prüflistenhof", "weg": "on", "pruefen_ab": "26"})  # abgelehnt
    with app.app_context():
        assert core.one("SELECT pruefen_ab FROM immobilie WHERE id = ?", (iid,))["pruefen_ab"] == j - 1
    with c.session_transaction() as s:
        s.clear()
        s["uid"] = 1
    post(c, f"/immobilien/{iid}/loeschen")


def test_ablesezettel():
    """Ablesezettel: eingebaute Zähler mit letztem Stand, Ort und Vertrag; je Immobilie, Mietobjekt oder alle; Rechte."""
    import core
    c = app.test_client()
    with c.session_transaction() as s:
        s["uid"] = 1
    with app.app_context():
        core.einstellung_setzen("brief_fusszeile", "1")
        iid = core.exe("INSERT INTO immobilie (name, ordner) VALUES ('Zählerhof 9', 'Zählerhof 9')")
        leer = core.exe("INSERT INTO immobilie (name, ordner) VALUES ('Ohnezähler 1', 'Ohnezähler 1')")
        wid = core.exe("INSERT INTO wohnung (immobilie_id, bezeichnung, eigentuemer_id) VALUES (?, 'Z-Wohnung', 1)", (iid,))
        fremd = core.exe("INSERT INTO benutzer (benutzername, passwort_hash, rolle, name) "
                         "VALUES ('zettelgast', 'x', 'vermieter', 'Gast')")
        w2 = core.exe("INSERT INTO wohnung (immobilie_id, bezeichnung, eigentuemer_id) VALUES (?, 'Gastwohnung', ?)", (iid, fremd))
        v = core.exe("INSERT INTO vertrag (immobilie_id, art, anbieter, kundennummer) VALUES (?, 'Strom', 'Musterstrom', 'KD-77')",
                     (iid,))
        haupt = core.exe("INSERT INTO zaehler (immobilie_id, art, nummer, bezeichnung, notiz, vertrag_id) "
                         "VALUES (?, 'strom', 'NEU-1', 'Flurstrom', 'Keller links', ?)", (iid, v))
        alt = core.exe("INSERT INTO zaehler (immobilie_id, art, nummer, ausgebaut) VALUES (?, 'strom', 'ALT-1', '2025-05-01')", (iid,))
        core.exe("INSERT INTO zaehler (wohnung_id, art, nummer) VALUES (?, 'wasser', 'WZ-1')", (wid,))
        core.exe("INSERT INTO zaehler (wohnung_id, art, nummer) VALUES (?, 'wasser', 'WZ-2')", (w2,))
        for zid, datum, stand in ((haupt, "2025-12-31", 1234.5), (haupt, "2024-12-31", 1000), (alt, "2025-05-01", 9)):
            core.exe("INSERT INTO zaehlerstand (zaehler_id, datum, stand) VALUES (?, ?, ?)", (zid, datum, stand))
    html = ok(c.get(f"/ablesezettel?immobilie={iid}")).get_data(as_text=True)
    for text in ("NEU-1", "Flurstrom", "Keller links", "1.234,50 kWh", "31.12.2025", "Musterstrom", "KD-77", "WZ-1", "WZ-2",
                 "3 Zähler"):
        assert text in html, text
    assert "ALT-1" not in html and "1.000,00" not in html
    html = ok(c.get(f"/ablesezettel?wohnung={wid}")).get_data(as_text=True)
    assert "WZ-1" in html and "WZ-2" not in html and "NEU-1" not in html
    html = ok(c.get("/ablesezettel")).get_data(as_text=True)
    assert "Zählerhof 9" in html and "Ohnezähler 1" not in html
    assert "Noch kein Zähler" in ok(c.get(f"/ablesezettel?immobilie={leer}")).get_data(as_text=True)
    r = ok(c.get(f"/ablesezettel?immobilie={iid}&pdf=1"))
    text = PdfReader(io.BytesIO(r.data)).pages[0].extract_text()
    assert r.mimetype == "application/pdf" and "NEU-1" in text
    assert "Immobilienverwalter · https" in text and "u00b7" not in text  # Trennpunkt in der Fußzeile
    for url in ("/", f"/immobilien/{iid}?reiter=zaehler", f"/wohnungen/{wid}?reiter=zaehler"):
        assert "/ablesezettel?" in ok(c.get(url)).get_data(as_text=True)
    with c.session_transaction() as s:  # Vermieter: nur eigene Wohnung, ohne Vertragsdaten der Immobilie
        s["uid"] = fremd
    html = ok(c.get("/ablesezettel")).get_data(as_text=True)
    assert "WZ-2" in html and "WZ-1" not in html and "KD-77" not in html
    ok(c.get(f"/ablesezettel?wohnung={wid}"), 403)
    ok(c.get(f"/ablesezettel?immobilie={leer}"), 403)
