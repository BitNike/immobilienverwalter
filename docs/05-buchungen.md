# Buchungen, Daueraufträge, Hausgeld

Gebäudekosten erfasst du im Reiter **Buchungen** der Immobilie: eine Zeile je Rechnung, Kassenbon oder Überweisung.
Die App zählt die Buchungen je Kostenart zusammen und verteilt die Summe nach dem Umlageschlüssel.
Das ist keine Buchhaltung: Die Kontobewegungen selbst stehen auf den Kontoauszügen.

![Reiter Buchungen mit Belegen (Demo-Daten)](bilder/02-buchungen-belege.png)

## Eine Buchung erfassen

Auf **„+ Buchung erfassen“** klicken, dann öffnet sich das Formular über der Liste:

| Feld | Hinweis |
|---|---|
| Datum | Belegdatum |
| Beschreibung, Kommentar | z. B. „Gebäudeversicherung 2026“ |
| Art | Ausgabe oder Einnahme (Einnahmen mindern die Kostenart) |
| Kostenart / Ziel | Kostenart, **Erhaltungsrücklage** oder **Hausgeld** (nur bei WEG) |
| Haus | nur sichtbar, wenn Häuser gepflegt sind: „alle Häuser“ oder „nur Haus …“ |
| Betrag | |
| Bezahlt | **Konto** oder **Kasse** (privat ausgelegt, Hausmeisterkasse) |
| Beleg | Foto oder PDF anhängen |

**Enter** speichert. Danach bleibt das Formular offen, und Datum, Art, Ziel und Bezahlt der letzten Buchung sind für die
nächste vorbelegt.
Privat Ausgelegtes („Kasse“) bleibt als **„offen“** markiert, bis du es in der Hausmeisterkasse erstattest.

**Vorhandenen Beleg verwenden:** Fehlt der Beleg einer Buchung, führt der Link **„zuordnen“** bzw. **„aus Vertrag“** unter
„fehlt“ in die Bearbeitung. Dort wählst du statt einer Datei unter **„oder vorhandenen …“**:

- einen **Beleg des Jahres**, den eine andere Buchung schon hat, z. B. den Grundsteuerbescheid, der auch die
  Straßenreinigung enthält. Beide Buchungen zeigen auf denselben Beleg; in den Anlagen steht er nur einmal.
- eine **Unterlage des Vertrags** derselben Kostenart, z. B. die Beitragsrechnung der Versicherung (etwa bei Buchungen aus
  einem Dauerauftrag). Sie wird als eigene Kopie übernommen.

**Anderes Jahr:** Liegt das Belegdatum nicht im angezeigten Jahr, fragt die App, in welches Abrechnungsjahr die Buchung gehört.
Rechnungen für das Vorjahr kommen oft erst im Januar. Eine versehentlich falsch einsortierte Buchung zeigt das Jahr ihres
Datums mit dem Knopf „nach <Jahr> holen“ an.

**Liste:** Ohne Filter siehst du die neuesten 15 Buchungen, darunter „Alle … Buchungen anzeigen“.
Filter und Suche (Text oder exakter Betrag, Ziel, Art, Monat, Eigentümer, Wohnung, ohne Beleg) zeigen alle Treffer.
Bei aktiver Suche steht über der Tabelle ein Kasten „Suchergebnis: n Treffer“ mit „Filter zurücksetzen“, der Suchbegriff
ist in den Treffern gelb markiert.
Die Summen gelten immer für alle bzw. alle gefilterten Buchungen. Der Stift öffnet die Buchung an ihrer Stelle in der
Liste; Suche und Filter bleiben beim Bearbeiten und nach dem Speichern erhalten.

## Hausmeisterkasse

Für Kleinbeträge, die der Hausmeister aus eigener Tasche bezahlt (Drahtbürste, Benzin für den Rasenmäher,
Leuchtmittel …) und sich einmal im Jahr von der Gemeinschaft zurückholt.

1. **Hausmeister festlegen:** Einstellungen → **Hausmeisterkasse**, je Immobilie den Hausmeister wählen. Er braucht keinen
   Zugang zur App: unter „Vermieter anlegen“ mit der Gruppe „Ohne Zugang“ anlegen, nur der Name ist Pflicht.
   Danach hat die Immobilie den Reiter **Hausmeisterkasse**.
2. **Auslage erfassen:** im Reiter Hausmeisterkasse auf **„+ Auslage erfassen“** klicken und das Formular ausfüllen
   (Datum, Beschreibung, Kostenart, Betrag, Beleg) oder im Reiter Buchungen bei „Bezahlt“ **Kasse** wählen. Die Auslage ist eine ganz normale Buchung und wird
   wie jede andere umgelegt.
3. **Erstatten:** Der Reiter zeigt alle offenen Auslagen, auch aus dem Vorjahr, mit Summe. **„PDF der offenen
   Auslagen“** erzeugt die Erstattungsliste mit den Belegen als Anlage und Unterschriftsfeldern. Nach der Überweisung die
   Auslagen anhaken (alle sind vorausgewählt), Datum eintragen und **„Angehakte erstatten“** klicken. Die Kasse steht dann
   auf null.

Unter **Erstattungen** steht jede Erstattung mit Anzahl, Summe und der Liste als PDF; „zurücknehmen“ macht ein Versehen
rückgängig. Die Erstattung selbst ist **keine Buchung**, denn die Kosten sind schon gebucht und stünden sonst doppelt in der
Abrechnung.

## Daueraufträge

Für wiederkehrende Zahlungen (Hausmeister, Abschläge, Hausgeld), anzulegen über **„+ Dauerauftrag anlegen“**:

- Rhythmus monatlich, vierteljährlich, halbjährlich oder jährlich, gültig **ab/bis innerhalb eines Jahres**.
  Daueraufträge gelten bewusst nur für ein Jahr, damit nichts unbemerkt weiterläuft.
- **Jahressumme** (eine Buchung mit Rechenweg, z. B. „12 × 170,00 € = 2.040,00 €“) oder **einzeln buchen** (je Termin eine Buchung).
- Knopf **„… für <Jahr> buchen“** legt nur Fehlendes an. Der Status zeigt „gebucht ✓“, „x von n gebucht“ oder eine Abweichung.
- Im neuen Jahr: **„aus <Vorjahr> übernehmen“**, die Daten werden ins neue Jahr verschoben.
- Ändert sich ein Betrag mitten im Jahr, beendest du den alten Dauerauftrag mit „bis“ und legst einen neuen an.

## Hausgeld (nur WEG)

Die Überweisungen der Eigentümer an die Gemeinschaft erfasst du ebenfalls als Buchung, Ziel **„Hausgeld <Eigentümer> – <Wohnung>“**:

- für eine bestimmte Wohnung, oder
- **„– alle (…)“**: gleichmäßig und cent-genau auf alle Wohnungen dieses Eigentümers **in dieser Immobilie**.

Praktisch ist ein Dauerauftrag mit „einzeln buchen“, dann siehst du jede Monatszahlung.
Die Summe ersetzt in der Eigentümer-Abrechnung das von Hand eingetragene Hausgeld.
Hausgeld zählt nicht zur Rücklage und nicht zu den Belegen.

## Unterlagen für die Kassenprüfung

Im Reiter Buchungen unter der Liste: **„Kassenprüfung <Jahr>“** (Ansicht) und **„PDF mit Belegen“**. Das PDF enthält:

1. alle Buchungen des Jahres nach Datum, mit **laufender Belegnummer**, Kostenart, Bezahlt (Konto/Kasse) und Beleg,
   dazu die Nummern ohne Beleg,
2. Summen je Kostenart,
3. bei einer WEG das Hausgeld je Eigentümer: Soll laut Dauerauftrag, eingegangen, Differenz,
4. Rücklage (Anfang, Zuflüsse, Entnahmen, Ende) und Kontostände zum 01.01. und 31.12.,
5. Erstattungen der Hausmeisterkasse und noch offene Auslagen,
6. einen **Prüfvermerk** mit Platz für Bemerkungen und die Unterschriften der Kassenprüfer.

Die Belege hängen in der Reihenfolge der Nummern an, jeder mit dem Stempel **„Beleg Nr. … · Jahr“** oben rechts.
Nutzen mehrere Buchungen denselben Beleg, liegt er nur einmal bei („s. Nr. …“).
Die Nummern ergeben sich aus dem Datum. Das PDF deshalb erst erstellen, wenn das Jahr vollständig erfasst ist.
Kontobewegungen stehen bewusst nicht darin, die prüfen die Kassenprüfer an den Kontoauszügen der Bank.

## Erinnerung an feste Kosten

Hatte eine Kostenart im Vorjahr Kosten und im angezeigten Jahr noch nicht, meldet das die Liste „Bitte prüfen“, z. B.
„Gebäudeversicherung: 2025 gab es Gebäudekosten, 2026 noch nicht“. Fällt eine Kostenart dauerhaft weg,
hake sie im Reiter Umlageschlüssel als „nicht genutzt“ an, oder klick beim Hinweis auf „ausblenden“.
Wurde sie im Vorjahr bei einer Wohnung erfasst und jetzt für das ganze Haus gebucht, kommt kein Hinweis.
