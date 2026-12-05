# Verträge und Erinnerungen

## Verträge

Reiter **Verträge** bei der Immobilie (pflegt der Administrator) und beim Mietobjekt (wer das Mietobjekt bearbeiten darf).
Beispiele: Strom für den Flur, Gebäudeversicherung, Wartung der Heizung, Hausmeister.

![Verträge mit Kündigungsfristen (Demo-Daten)](bilder/05-vertraege-fristen.png)

| Feld | Hinweis |
|---|---|
| Vertrag, Anbieter, Kontakt, Vertragsnummer, Kundennummer | |
| Kostenart | ordnet den Vertrag einer Kostenart zu |
| Betrag, Zahlweise | Preis, der im angezeigten Jahr gilt; daraus die Kosten im Jahr |
| Neuer Preis ab | nur beim Bearbeiten: Datum, ab dem ein geänderter Preis gilt (siehe unten) |
| Beginn, Vertragsende (erste Laufzeit), Verlängerung, Kündigungsfrist, Gekündigt zum | daraus berechnet die App den **nächsten Kündigungstermin** |
| Preisgarantie bis | |
| Tarif | optional: Arbeitspreis, Grundpreis, Verbrauch |
| Zähler | Haken bei den Zählern, die zu diesem Vertrag gehören (auch mehrere) |
| Unterlagen | Dateien anhängen oder vorhandene Dokumente aus der Ablage verbinden |

Die Liste zeigt je Vertrag den Status, die Kosten im Jahr, die verbundenen Zähler mit **„Verbrauch <Jahr> laut Zähler“**
und die Unterlagen. Angehängte Dateien landen in der Ablage unter „Verträge & Versicherungen“ und bleiben dort,
auch wenn der Vertrag gelöscht wird.

**Jährliche Rechnung nur einmal hochladen:** Hat der Vertrag der Immobilie eine Kostenart, bietet das Formular beim
Bearbeiten unter „Unterlagen“ die Auswahl **„Auch als Beleg für“** an: die Buchungen dieser Kostenart im gewählten Jahr,
die noch keinen Beleg haben. Die erste angehängte Datei kommt dann zusätzlich als Beleg an diese Buchung (als eigene Kopie,
Löschen an einer Stelle lässt die andere bestehen).
Beispiel Gebäudeversicherung: Police und Bedingungen einmal beim Vertrag, die Beitragsrechnung jedes Jahr beim Vertrag
mit „Auch als Beleg für“ oder direkt an der Buchung.

**Unterlagen je Jahr:** Beim Anhängen wählst du unter **„gilt für“** ein Jahr oder „alle Jahre“. Die Vertragsliste zeigt
nur Unterlagen ohne Jahr (Police, Bedingungen) und die des angezeigten Jahres, dazu nur die Belege dieses Jahres.
Alles andere steht als „+ n anderer Jahre“ hinter den Unterlagen. Im Vertragsformular unter „Vorhandene Dokumente“ lässt
sich das Jahr bereits verbundener Unterlagen nachträglich ändern (auch in der Dokumentenübersicht).

**Kurz gesagt:** Der Vertrag ist der Merkzettel (Preis, Laufzeit, Unterlagen). Für die Abrechnung zählt nur die
**Buchung**, und an ihr hängt der **Beleg**. Die Vertragsliste zeigt je Vertrag zwei Dinge getrennt:
den Stand der Buchung im angezeigten Jahr und darunter **„Unterlagen:“** – die Dateien, die beim Vertrag liegen
(Police, Bedingungen, Beitragsrechnung).

**„Laufzeit fehlt“** als Status heißt: Beginn bzw. Ablauf sind nicht eingetragen, deshalb kann die App Vertragsende
und Kündigungsfrist nicht berechnen. Für die Buchungen ist das egal, für die Erinnerung nicht.

**Vertrag und Buchungen:** Der Betrag im Vertrag ist der vereinbarte Preis, er bucht noch nichts.
Gebucht wird im Reiter Buchungen nach Rechnung bzw. Kontoauszug, denn die tatsächlichen Beträge weichen oft ab
(Beitragsanpassung, Nachzahlung). Hat ein Vertrag der Immobilie eine **Kostenart**, zeigt die Liste unter dem Vertragsnamen:

- **„✓ 2026 gebucht: … · Beleg“** (grün): erledigt – es gibt Buchungen dieser Kostenart, alle mit Beleg. „Beleg“ öffnet ihn.
- **„2026 gebucht: …, Beleg fehlt · zuordnen“**: gebucht, aber an mindestens einer Buchung hängt noch kein Beleg;
  „zuordnen“ öffnet diese Buchung.
- **„2026 gebucht: …, laut Vertrag …“**: Die Buchungen passen nicht zum Vertragspreis des Jahres, meist weil der
  Preis erst nach dem Buchen geändert wurde. Ein Vertrag ändert Buchungen nie von selbst. **„Buchung angleichen“**
  setzt die Buchung auf den Vertragspreis (Rechenweg im Kommentar, ein Dauerauftrag mit Jahressumme wird mit
  angepasst). Gibt es mehrere Buchungen dieser Kostenart, führt „bei den Buchungen anpassen“ zur gefilterten Liste.
  Stimmt dagegen die Buchung (laut Rechnung), den Preis im Vertrag korrigieren.
- „Dauerauftrag 2026 vorhanden, noch nicht gebucht“
- „2026 noch nicht gebucht“ mit dem Knopf **„Als Buchung 2026 übernehmen“**: legt sofort **eine** Buchung an –
  mit Kostenart, der Summe aller Zahlungen im Jahr (z. B. 12 × 95,00 € = 1.140,00 €, auch bei einem Preiswechsel)
  und dem Rechenweg im Kommentar. Liegt beim Vertrag eine Unterlage für dieses Jahr (z. B. die Beitragsrechnung),
  wird sie gleich als Beleg angehängt. Danach öffnet sich die Buchung zum Prüfen; weicht die Rechnung ab, den Betrag
  einfach ändern.
- Bei monatlicher, vierteljährlicher oder halbjährlicher Zahlung gibt es daneben **„oder Dauerauftrag“**, wenn du
  jede Zahlung einzeln buchen möchtest.

Ohne Kostenart steht dort „ohne Kostenart“, dann ist der Vertrag nicht mit den Buchungen verbunden.

**Preis ändert sich (Beitragsanpassung):** Der Vertrag läuft weiter, du musst ihn nicht kündigen und neu anlegen.
Jeder Vertrag hat einen Preisverlauf. Beispiel Gebäudeversicherung, 2025: 1.250,00 €, ab 2026: 1.300,00 €:

1. Jahr 2026 wählen, beim Vertrag auf den Stift klicken.
2. Bei **Betrag** 1.300 eintragen, bei **Neuer Preis ab** den 01.01.2026.
3. Speichern. 2025 zeigt weiter 1.250,00 €, 2026 zeigt 1.300,00 € mit dem Zusatz „seit 01.01.26, vorher 1.250,00 €“.

Ohne Datum ändert „Betrag“ den Preis, der im angezeigten Jahr gilt (Tippfehler korrigieren). Gilt dieser Preis auch
schon in früheren Jahren, fragt die App nach: **OK** = neuer Preis ab 01.01. des angezeigten Jahres,
**Abbrechen** = Korrektur (gilt dann auch für die früheren Jahre). Arbeits- und Grundpreis gehören mit zum Preis.
Unter **Preisverlauf** im Formular siehst du alle Preise und kannst einzelne löschen. Ein bereits bekannter künftiger
Preis steht in der Liste als „ab 01.01.27: …“.

Ändert sich der Preis mitten im Jahr, rechnet die Kennzahl „Kosten <Jahr>“ anteilig nach Monaten, und
„Als Buchung übernehmen“ rechnet beide Preise zusammen (6 × 100 € + 6 × 120 €), „oder Dauerauftrag“ legt je Preis einen Dauerauftrag an (z. B. Januar bis Juni zu 100 €, Juli bis Dezember zu 120 €).
Die Abrechnung selbst ändert sich dadurch nicht, sie rechnet immer mit den Buchungen des Jahres. War das Jahr schon
gebucht, zeigt die Liste danach „laut Vertrag …“ mit dem Knopf „Buchung angleichen“ (siehe oben).

## Mietverträge

Mietverträge sind keine eigenen Verträge. Kaltmiete, Mietart (Staffel-/Indexmiete), nächste Mietanpassung und
Befristung stehen direkt am Mietverhältnis (Reiter **Mieter**). Der Reiter Verträge des Mietobjekts zeigt sie als Übersicht.

## Erinnerungen per E-Mail

**Einstellungen → Erinnerungen** (nur Administrator):

- an/aus und **Vorlauf** (Standard 30 Tage)
- **Empfänger** per Haken je Benutzer; optional bekommen Eigentümer die Termine ihrer Mietobjekte
- Liste „Anstehend“
- **„Jetzt prüfen und senden“** verschickt fällige Erinnerungen sofort, **„Beispiel an mich senden“** zeigt eine Muster-Mail, ohne etwas als erledigt zu markieren.

Erinnert wird an Kündigungsfristen, das Ende von Preisgarantien und Befristungen sowie an Mietanpassungen.
Jeder Termin wird nur einmal gemeldet. Die App prüft alle sechs Stunden und schickt je Empfänger eine Sammel-Mail.
Voraussetzung: E-Mail-Versand ist eingerichtet (Einstellungen → SMTP / E-Mail) und der Empfänger hat eine E-Mail-Adresse.
