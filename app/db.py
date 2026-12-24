import os
import re
import sqlite3

from flask import g

DATA_DIR = os.path.abspath(os.environ.get("NK_DATA", os.path.join(os.path.dirname(__file__), "..", "data")))
DB_PATH = os.path.join(DATA_DIR, "nebenkosten.sqlite")

# Jede Migration wird genau einmal ausgeführt (PRAGMA user_version).
MIGRATIONEN = [
    """
    CREATE TABLE benutzer (
        id INTEGER PRIMARY KEY,
        benutzername TEXT NOT NULL UNIQUE COLLATE NOCASE,
        passwort_hash TEXT NOT NULL,
        rolle TEXT NOT NULL DEFAULT 'vermieter',
        vorname TEXT NOT NULL DEFAULT '',
        name TEXT NOT NULL DEFAULT '',
        strasse TEXT NOT NULL DEFAULT '',
        hausnummer TEXT NOT NULL DEFAULT '',
        plz TEXT NOT NULL DEFAULT '',
        ort TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '',
        notizen TEXT NOT NULL DEFAULT '',
        foto INTEGER NOT NULL DEFAULT 0,
        erstellt TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE einstellung (schluessel TEXT PRIMARY KEY, wert TEXT);
    CREATE TABLE kostenart (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        betrkv_nr TEXT NOT NULL DEFAULT '',
        umlagefaehig INTEGER NOT NULL DEFAULT 1,
        schluessel TEXT NOT NULL DEFAULT 'mea',
        sortierung INTEGER NOT NULL DEFAULT 0,
        aktiv INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE immobilie (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        strasse TEXT NOT NULL DEFAULT '',
        hausnummer TEXT NOT NULL DEFAULT '',
        plz TEXT NOT NULL DEFAULT '',
        ort TEXT NOT NULL DEFAULT '',
        ordner TEXT NOT NULL UNIQUE,
        absender TEXT NOT NULL DEFAULT '',
        kontoinhaber TEXT NOT NULL DEFAULT '',
        iban TEXT NOT NULL DEFAULT '',
        bank TEXT NOT NULL DEFAULT '',
        gesamtflaeche REAL,
        einheiten_gesamt INTEGER,
        notiz TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE wohnung (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER REFERENCES immobilie(id) ON DELETE SET NULL,
        eigentuemer_id INTEGER REFERENCES benutzer(id) ON DELETE SET NULL,
        bezeichnung TEXT NOT NULL,
        wohnflaeche REAL NOT NULL DEFAULT 0,
        mea REAL NOT NULL DEFAULT 0,
        mea_basis REAL NOT NULL DEFAULT 1000,
        umlageschluessel TEXT NOT NULL DEFAULT '',
        iban TEXT NOT NULL DEFAULT '',
        notiz TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE zaehler (
        id INTEGER PRIMARY KEY,
        wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE CASCADE,
        immobilie_id INTEGER REFERENCES immobilie(id) ON DELETE CASCADE,
        art TEXT NOT NULL,
        nummer TEXT NOT NULL DEFAULT '',
        eingebaut TEXT,
        ausgebaut TEXT
    );
    CREATE TABLE zaehlerstand (
        id INTEGER PRIMARY KEY,
        zaehler_id INTEGER NOT NULL REFERENCES zaehler(id) ON DELETE CASCADE,
        datum TEXT NOT NULL,
        stand REAL NOT NULL,
        notiz TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE mietverhaeltnis (
        id INTEGER PRIMARY KEY,
        wohnung_id INTEGER NOT NULL REFERENCES wohnung(id) ON DELETE CASCADE,
        nummer INTEGER NOT NULL,
        ordner TEXT NOT NULL,
        von TEXT NOT NULL,
        bis TEXT,
        vorauszahlung_monat REAL NOT NULL DEFAULT 0,
        neue_anschrift TEXT NOT NULL DEFAULT '',
        notiz TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE mieter_person (
        id INTEGER PRIMARY KEY,
        mv_id INTEGER NOT NULL REFERENCES mietverhaeltnis(id) ON DELETE CASCADE,
        vorname TEXT NOT NULL DEFAULT '',
        name TEXT NOT NULL
    );
    CREATE TABLE kosten (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE CASCADE,
        mv_id INTEGER REFERENCES mietverhaeltnis(id) ON DELETE SET NULL,
        kostenart_id INTEGER NOT NULL REFERENCES kostenart(id),
        betrag REAL NOT NULL DEFAULT 0,
        schluessel TEXT NOT NULL DEFAULT 'mea',
        notiz TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE vorauszahlung (
        id INTEGER PRIMARY KEY,
        jahr INTEGER NOT NULL,
        wohnung_id INTEGER NOT NULL REFERENCES wohnung(id) ON DELETE CASCADE,
        mv_id INTEGER REFERENCES mietverhaeltnis(id) ON DELETE CASCADE,
        betrag REAL NOT NULL
    );
    CREATE TABLE dokument (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        bereich TEXT NOT NULL,
        mv_id INTEGER REFERENCES mietverhaeltnis(id) ON DELETE SET NULL,
        wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE SET NULL,
        kostenart_id INTEGER REFERENCES kostenart(id) ON DELETE SET NULL,
        titel TEXT NOT NULL,
        pfad TEXT NOT NULL,
        mime TEXT NOT NULL,
        groesse INTEGER NOT NULL DEFAULT 0,
        hochgeladen_von INTEGER REFERENCES benutzer(id) ON DELETE SET NULL,
        hochgeladen_am TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """,
    # 2: Standard-Umlageschlüssel je Immobilie ('' = automatisch)
    """
    ALTER TABLE immobilie ADD COLUMN schluessel TEXT NOT NULL DEFAULT '';
    """,
    # 3: Eigentümer-Abrechnung nur bei WEG; Bestand: WEG, wenn mehr als ein Mietobjekt
    """
    ALTER TABLE immobilie ADD COLUMN weg INTEGER NOT NULL DEFAULT 0;
    UPDATE immobilie SET weg = 1 WHERE (SELECT COUNT(*) FROM wohnung w WHERE w.immobilie_id = immobilie.id) > 1;
    """,
    # 4: Immobilien archivieren (ausgeblendet, Daten bleiben erhalten)
    """
    ALTER TABLE immobilie ADD COLUMN archiviert INTEGER NOT NULL DEFAULT 0;
    """,
    # 5: Mieter rechnet der Eigentümer selbst ab (WEG: hier nur Eigentümer-Abrechnung)
    """
    ALTER TABLE wohnung ADD COLUMN mieter_extern INTEGER NOT NULL DEFAULT 0;
    """,
    # 6: Bezeichnung bzw. Standort eines Zählers (z. B. „Flurstrom Haus 1“)
    """
    ALTER TABLE zaehler ADD COLUMN bezeichnung TEXT NOT NULL DEFAULT '';
    """,
    # 7: Ablage für Dokumente außerhalb der Abrechnung (Protokolle, Pläne, Angebote …), Jahr optional
    """
    CREATE TABLE ablage (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE CASCADE,
        kategorie TEXT NOT NULL,
        titel TEXT NOT NULL,
        jahr INTEGER,
        notiz TEXT NOT NULL DEFAULT '',
        intern INTEGER NOT NULL DEFAULT 0,
        pfad TEXT NOT NULL,
        mime TEXT NOT NULL,
        groesse INTEGER NOT NULL DEFAULT 0,
        hochgeladen_von INTEGER REFERENCES benutzer(id) ON DELETE SET NULL,
        hochgeladen_am TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """,
    # 8: Kommentar auch für Abrechnungsbelege
    """
    ALTER TABLE dokument ADD COLUMN notiz TEXT NOT NULL DEFAULT '';
    """,
    # 9: Ablage-Kategorien pflegbar (vorher fest im Code; die Schlüssel bleiben gleich)
    """
    CREATE TABLE ablage_kategorie (
        schluessel TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        sortierung INTEGER NOT NULL DEFAULT 0
    );
    INSERT INTO ablage_kategorie (schluessel, name, sortierung) VALUES
        ('protokolle', 'Protokolle', 10), ('plaene', 'Pläne & Grundrisse', 20),
        ('angebote', 'Angebote & Aufträge', 30), ('vertraege', 'Verträge & Versicherungen', 40),
        ('sonstiges', 'Sonstiges', 90);
    """,
    # 10: Zwei-Faktor-Anmeldung (TOTP) mit Notfall-Codes (Hashes, zeilenweise)
    """
    ALTER TABLE benutzer ADD COLUMN totp_geheimnis TEXT NOT NULL DEFAULT '';
    ALTER TABLE benutzer ADD COLUMN totp_aktiv INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE benutzer ADD COLUMN totp_schritt INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE benutzer ADD COLUMN totp_notfall TEXT NOT NULL DEFAULT '';
    """,
    # 11: eigene Bankverbindung für die Mieter-Abrechnung eines Mietobjekts (z. B. eigene Wohnung in einer WEG)
    """
    ALTER TABLE wohnung ADD COLUMN kontoinhaber TEXT NOT NULL DEFAULT '';
    ALTER TABLE wohnung ADD COLUMN bank TEXT NOT NULL DEFAULT '';
    """,
    # 12: Buchungen (Belege) statt Einzelbetrag je Gebäudekosten-Position; Erhaltungsrücklage.
    #     kostenart_id gesetzt -> fließt in die Kostenposition (kosten_id), Einnahmen mindern sie;
    #     kostenart_id NULL     -> Rücklage (Einnahme = Zufluss, Ausgabe = Entnahme), wird nicht umgelegt.
    #     Bisherige Gebäudekosten werden je eine Buchung (ohne Datum).
    """
    ALTER TABLE kostenart ADD COLUMN ruecklage INTEGER NOT NULL DEFAULT 0;
    UPDATE kostenart SET ruecklage = 1 WHERE name LIKE '%cklage%';
    CREATE TABLE buchung (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        datum TEXT,
        text TEXT NOT NULL DEFAULT '',
        art TEXT NOT NULL DEFAULT 'ausgabe',
        betrag REAL NOT NULL DEFAULT 0,
        kostenart_id INTEGER REFERENCES kostenart(id),
        kosten_id INTEGER REFERENCES kosten(id) ON DELETE CASCADE,
        bezahlt TEXT NOT NULL DEFAULT 'konto',
        erstattet TEXT,
        dokument_id INTEGER REFERENCES dokument(id) ON DELETE SET NULL
    );
    CREATE TABLE ruecklage_bestand (
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        betrag REAL NOT NULL,
        PRIMARY KEY (immobilie_id, jahr)
    );
    INSERT INTO buchung (immobilie_id, jahr, text, art, betrag, kostenart_id, kosten_id)
        SELECT k.immobilie_id, k.jahr, ka.name, 'ausgabe', k.betrag, k.kostenart_id, k.id
        FROM kosten k JOIN kostenart ka ON ka.id = k.kostenart_id
        WHERE k.wohnung_id IS NULL AND k.betrag <> 0;
    """,
    # 13: Kommentar zu Buchungen und zum Anfangsbestand der Rücklage
    """
    ALTER TABLE buchung ADD COLUMN notiz TEXT NOT NULL DEFAULT '';
    ALTER TABLE ruecklage_bestand ADD COLUMN notiz TEXT NOT NULL DEFAULT '';
    """,
    # 14: Konten einer Immobilie (Girokonto, Tagesgeld …) mit Kontoständen zum Stichtag laut Kontoauszug
    """
    CREATE TABLE konto (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        ruecklage INTEGER NOT NULL DEFAULT 1,
        iban TEXT NOT NULL DEFAULT '',
        bank TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE kontostand (
        id INTEGER PRIMARY KEY,
        konto_id INTEGER NOT NULL REFERENCES konto(id) ON DELETE CASCADE,
        datum TEXT NOT NULL,
        betrag REAL NOT NULL,
        notiz TEXT NOT NULL DEFAULT ''
    );
    """,
    # 15: Daueraufträge, jeweils für genau ein Jahr (je Jahr eine Buchung mit Rechenweg oder Einzelbuchungen je Termin);
    #     Hausgeld als Buchung: Einnahme von einem Eigentümer, für eine Wohnung oder gleichmäßig für alle seine Wohnungen
    """
    CREATE TABLE dauerauftrag (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        text TEXT NOT NULL,
        art TEXT NOT NULL DEFAULT 'ausgabe',
        kostenart_id INTEGER REFERENCES kostenart(id),
        hausgeld_eigentuemer_id INTEGER REFERENCES benutzer(id) ON DELETE SET NULL,
        hausgeld_wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE SET NULL,
        betrag REAL NOT NULL,
        rhythmus TEXT NOT NULL DEFAULT 'monat',
        einzeln INTEGER NOT NULL DEFAULT 0,
        von TEXT NOT NULL,
        bis TEXT NOT NULL,
        notiz TEXT NOT NULL DEFAULT ''
    );
    ALTER TABLE buchung ADD COLUMN dauerauftrag_id INTEGER REFERENCES dauerauftrag(id) ON DELETE SET NULL;
    ALTER TABLE buchung ADD COLUMN hausgeld_eigentuemer_id INTEGER REFERENCES benutzer(id) ON DELETE SET NULL;
    ALTER TABLE buchung ADD COLUMN hausgeld_wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE SET NULL;
    """,
    # 16: Verträge je Immobilie oder Mietobjekt (Laufzeit, Kündigungsfrist, Preisgarantie, Tarif) mit Erinnerung per Mail;
    #     Mietvertragsangaben am Mietverhältnis; Empfänger der Erinnerungen je Benutzer
    """
    CREATE TABLE vertrag (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        wohnung_id INTEGER REFERENCES wohnung(id) ON DELETE CASCADE,
        art TEXT NOT NULL,
        anbieter TEXT NOT NULL DEFAULT '',
        vertragsnummer TEXT NOT NULL DEFAULT '',
        beginn TEXT,
        ablauf TEXT,
        verlaengerung INTEGER NOT NULL DEFAULT 12,
        frist INTEGER NOT NULL DEFAULT 3,
        gekuendigt_zum TEXT,
        preisgarantie_bis TEXT,
        betrag REAL NOT NULL DEFAULT 0,
        zahlweise TEXT NOT NULL DEFAULT 'monatlich',
        kostenart_id INTEGER REFERENCES kostenart(id),
        arbeitspreis REAL,
        grundpreis REAL,
        verbrauch REAL,
        kontakt TEXT NOT NULL DEFAULT '',
        notiz TEXT NOT NULL DEFAULT '',
        erinnern INTEGER NOT NULL DEFAULT 1,
        erinnert_fuer TEXT,
        erinnert_preis TEXT
    );
    ALTER TABLE mietverhaeltnis ADD COLUMN kaltmiete REAL NOT NULL DEFAULT 0;
    ALTER TABLE mietverhaeltnis ADD COLUMN mietart TEXT NOT NULL DEFAULT '';
    ALTER TABLE mietverhaeltnis ADD COLUMN befristet_bis TEXT;
    ALTER TABLE mietverhaeltnis ADD COLUMN anpassung_am TEXT;
    ALTER TABLE mietverhaeltnis ADD COLUMN erinnert_befristung TEXT;
    ALTER TABLE mietverhaeltnis ADD COLUMN erinnert_anpassung TEXT;
    ALTER TABLE benutzer ADD COLUMN erinnerung INTEGER NOT NULL DEFAULT 0;
    UPDATE benutzer SET erinnerung = 1 WHERE rolle = 'admin';
    """,
    # 17: Haus bzw. Hauseingang je Mietobjekt; Gebäudekosten nur auf die Wohnungen eines Hauses verteilen
    #     (z. B. Instandhaltung der Treppenhäuser laut Teilungserklärung). '' = ganze Immobilie.
    """
    ALTER TABLE wohnung ADD COLUMN haus TEXT NOT NULL DEFAULT '';
    ALTER TABLE kosten ADD COLUMN haus TEXT NOT NULL DEFAULT '';
    ALTER TABLE buchung ADD COLUMN haus TEXT NOT NULL DEFAULT '';
    """,
    # 18: Zähler mit Vertrag verbinden (z. B. Stromvertrag ↔ Flurstromzähler), Kommentar am Zähler, Kundennummer
    """
    ALTER TABLE zaehler ADD COLUMN vertrag_id INTEGER REFERENCES vertrag(id) ON DELETE SET NULL;
    ALTER TABLE zaehler ADD COLUMN notiz TEXT NOT NULL DEFAULT '';
    ALTER TABLE vertrag ADD COLUMN kundennummer TEXT NOT NULL DEFAULT '';
    """,
    # 19: Telefonnummern der Vermieter bzw. Eigentümer
    """
    ALTER TABLE benutzer ADD COLUMN telefon TEXT NOT NULL DEFAULT '';
    ALTER TABLE benutzer ADD COLUMN mobil TEXT NOT NULL DEFAULT '';
    """,
    # 20: Unterlagen (Ablage-Einträge) einem Vertrag zuordnen; beim Löschen des Vertrags bleiben sie in der Ablage
    """
    ALTER TABLE ablage ADD COLUMN vertrag_id INTEGER REFERENCES vertrag(id) ON DELETE SET NULL;
    """,
    # 21: Umlageschlüssel je Immobilie und Kostenart (z. B. laut Teilungserklärung oder Beschluss), mit Grundlage;
    #     Kostenarten, die eine Immobilie nicht nutzt, lassen sich ausblenden. Ohne Eintrag gilt die Vorgabe.
    """
    CREATE TABLE immobilie_kostenart (
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        kostenart_id INTEGER NOT NULL REFERENCES kostenart(id) ON DELETE CASCADE,
        schluessel TEXT NOT NULL DEFAULT '',
        grundlage TEXT NOT NULL DEFAULT '',
        ungenutzt INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (immobilie_id, kostenart_id)
    );
    """,
    # 22: Kosten der Wohnung, die der Eigentümer direkt zahlt (Müll, Grundsteuer) statt über die WEG:
    #     gehen an den Mieter, aber nicht in die Eigentümer-Abrechnung gegen das Hausgeld
    """
    ALTER TABLE kosten ADD COLUMN eigentuemer_direkt INTEGER NOT NULL DEFAULT 0;
    """,
    # 23: Mietkonto je Mietverhältnis: eine Zeile je Monat (Soll aus Kaltmiete und NK-Vorauszahlung, beim Anlegen
    #     festgehalten) und sonstige Forderungen ohne Monat (z. B. Nachzahlung aus der Betriebskostenabrechnung)
    """
    CREATE TABLE mietzahlung (
        id INTEGER PRIMARY KEY,
        mv_id INTEGER NOT NULL REFERENCES mietverhaeltnis(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        monat INTEGER,
        text TEXT NOT NULL DEFAULT '',
        kaltmiete REAL NOT NULL DEFAULT 0,
        nebenkosten REAL NOT NULL DEFAULT 0,
        sonstiges REAL NOT NULL DEFAULT 0,
        gezahlt REAL,
        datum TEXT,
        notiz TEXT NOT NULL DEFAULT ''
    );
    CREATE UNIQUE INDEX mietzahlung_monat ON mietzahlung (mv_id, jahr, monat) WHERE monat IS NOT NULL;
    """,
    # 24: Kaution beim Mietverhältnis (zum Im-Blick-Behalten)
    """
    ALTER TABLE mietverhaeltnis ADD COLUMN kaution REAL NOT NULL DEFAULT 0;
    """,
    # 25: Preisverlauf je Vertrag (Beitrag steigt jährlich, der Vertrag läuft weiter). ab NULL = von Beginn an.
    #     vertrag.betrag/arbeitspreis/grundpreis bleiben als neuester Preis stehen (Rückweg auf 0.33 möglich).
    """
    CREATE TABLE vertrag_preis (
        id INTEGER PRIMARY KEY,
        vertrag_id INTEGER NOT NULL REFERENCES vertrag(id) ON DELETE CASCADE,
        ab TEXT,
        betrag REAL NOT NULL DEFAULT 0,
        arbeitspreis REAL,
        grundpreis REAL
    );
    INSERT INTO vertrag_preis (vertrag_id, ab, betrag, arbeitspreis, grundpreis)
        SELECT id, NULL, betrag, arbeitspreis, grundpreis FROM vertrag;
    """,
    # 26: Hausmeister je Immobilie für die Hausmeisterkasse (privat ausgelegte Kleinbeträge, einmal im Jahr erstattet)
    """
    ALTER TABLE immobilie ADD COLUMN hausmeister_id INTEGER REFERENCES benutzer(id) ON DELETE SET NULL;
    """,
    # 27: Wie lange jemand ohne Aktivität angemeldet bleibt (Tage, 0 = bis der Browser geschlossen wird)
    """
    ALTER TABLE benutzer ADD COLUMN angemeldet_tage INTEGER NOT NULL DEFAULT 30;
    """,
    # 28: Nachzahlungen (betrag > 0) und Guthaben (< 0) der Eigentümer aus der WEG-Abrechnung des Jahres. gezahlt immer
    #     positiv, NULL = noch nichts. uebernommen = Betrag stammt aus der Abrechnung (nicht von Hand).
    """
    CREATE TABLE ausgleich (
        id INTEGER PRIMARY KEY,
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        eigentuemer_id INTEGER REFERENCES benutzer(id) ON DELETE SET NULL,
        name TEXT NOT NULL,
        betrag REAL NOT NULL,
        gezahlt REAL,
        datum TEXT,
        notiz TEXT NOT NULL DEFAULT '',
        uebernommen INTEGER NOT NULL DEFAULT 0
    );
    """,
    # 29: Liste „Bitte prüfen“: erst ab diesem Jahr prüfen (NULL = alle) und je Jahr ausgeblendete Hinweise
    """
    ALTER TABLE immobilie ADD COLUMN pruefen_ab INTEGER;
    CREATE TABLE pruefung_ausgeblendet (
        immobilie_id INTEGER NOT NULL REFERENCES immobilie(id) ON DELETE CASCADE,
        jahr INTEGER NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (immobilie_id, jahr, text)
    );
    """,
]

# Vorbelegte Kostenarten (Name, Nr. § 2 BetrKV, umlagefähig, Standardschlüssel)
STANDARD_KOSTENARTEN = [
    ("Heizkosten", "4", 1, "mea"),
    ("Warmwasser", "5", 1, "mea"),
    ("Allgemeinstrom", "11", 1, "mea"),
    ("Gebäudeversicherung", "13", 1, "mea"),
    ("Haftpflichtversicherung", "13", 1, "mea"),
    ("Hausmeister", "14", 1, "mea"),
    ("Grundsteuer", "1", 1, "mea"),
    ("Schneeräumung / Straßenreinigung", "8", 1, "mea"),
    ("Kanalgebühren / Niederschlagswasser", "3", 1, "mea"),
    ("Wasser / Abwasser", "2", 1, "wasser"),
    ("Müllentsorgung", "8", 1, "mea"),
    ("Gebäudereinigung", "9", 1, "mea"),
    ("Gartenpflege", "10", 1, "mea"),
    ("Schornsteinfeger", "12", 1, "mea"),
    ("Aufzug", "7", 1, "mea"),
    ("Antenne / Breitband", "15", 1, "einheiten"),
    ("Wartung / Betriebskosten", "17", 1, "mea"),
    ("Verwaltung", "", 0, "mea"),
    ("Instandhaltung / Reparaturen", "", 0, "mea"),
]


def _natuerlich_schluessel(s):
    """„Wohnung 10“ nach „Wohnung 9“: Ziffernfolgen als Zahlen vergleichen, sonst ohne Groß/klein."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold()) for t in re.split(r"(\d+)", s or "") if t]


def _natuerlich(a, b):
    x, y = _natuerlich_schluessel(a), _natuerlich_schluessel(b)
    return (x > y) - (x < y)


def verbinden(pfad=None):
    con = sqlite3.connect(pfad or DB_PATH)
    con.create_collation("NATUERLICH", _natuerlich)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def get_db():
    if "db" not in g:
        g.db = verbinden()
    return g.db


def close_db(_exc=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = verbinden()
    version = con.execute("PRAGMA user_version").fetchone()[0]
    for i, sql in enumerate(MIGRATIONEN[version:], start=version + 1):
        con.executescript(sql)
        if i == 1:
            con.executemany("INSERT INTO kostenart (name, betrkv_nr, umlagefaehig, schluessel, sortierung) "
                            "VALUES (?, ?, ?, ?, ?)",
                            [(*k, n * 10) for n, k in enumerate(STANDARD_KOSTENARTEN)])
        if i == 12 and not con.execute("SELECT 1 FROM kostenart WHERE ruecklage = 1").fetchone():
            con.execute("INSERT INTO kostenart (name, umlagefaehig, schluessel, sortierung, ruecklage) "
                        "VALUES ('Zuführung Erhaltungsrücklage', 0, 'mea', "
                        "(SELECT COALESCE(MAX(sortierung), 0) + 10 FROM kostenart), 1)")
        con.execute(f"PRAGMA user_version = {i}")
        con.commit()
    con.close()
