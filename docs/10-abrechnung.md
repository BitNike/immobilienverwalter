# Abrechnung und Export

## Prüfliste „Bitte prüfen“

Oben auf der Übersicht der Immobilie und im Reiter Abrechnung des Mietobjekts. Die Anzahl steht als Marke am Reiter.

| Art | Beispiele |
|---|---|
| **Fehler** (verfälschen die Abrechnung) | Kosten ohne Verteilung, fehlende MEA oder Wohnfläche, Vorauszahlung nur vorgeschlagen |
| **Hinweis** (bitte ansehen) | Rest nicht verteilt, Kostenart doppelt, keine IBAN, Hausgeld fehlt, Schlüssel weicht von der Regel ab, Wasserstand zum Jahresanfang fehlt, Anfangsbestand der Rücklage fehlt, **Kostenart aus dem Vorjahr fehlt noch**, **„direkt für Mieter“ trotz kürzerer Mietzeit**, **„Eigentümer direkt“ bei Kosten, die meist die Gemeinschaft zahlt**, Mietrückstand, NK-Ergebnis noch nicht im Mietkonto, Nachzahlung oder Guthaben eines Eigentümers offen |

Jeder Punkt führt per Link an die richtige Stelle. Bei offenen Fehlern fragt „PDF speichern“ nach.

- **Lange Liste:** Die ersten fünf Punkte sind sichtbar, Fehler zuerst. „… weitere anzeigen“ klappt den Rest auf.
- **ausblenden** nimmt einen Hinweis für dieses Jahr aus der Liste, z. B. wenn eine Kostenart weggefallen ist. Unten steht
  „… ausgeblendet“, dort holst du ihn mit „einblenden“ zurück. Fehler lassen sich nicht ausblenden.
- **Startjahr:** „2025 nicht mehr beachten“ (oder Stammdaten der Immobilie → **„Bitte prüfen“ ab Jahr**) blendet alle
  Hinweise zu früheren Jahren aus. Die Daten bleiben erhalten.
- **Offenes aus dem Vorjahr:** Mit Startjahr erinnert die Liste im neuen Jahr, solange im Vorjahr noch Punkte offen sind.

## Zwei Abrechnungen je Mietobjekt

| | Mieter-Abrechnung | Eigentümer-Abrechnung (nur WEG bzw. „Mieter rechnet der Eigentümer selbst ab“) |
|---|---|---|
| Empfänger | Mieter | Eigentümer |
| Zeitraum | Monate des Mietverhältnisses | ganzes Jahr, ganze Wohnung |
| Kosten | nur umlagefähige | alle, auch nicht umlagefähige und die Rücklage |
| Gegengerechnet | NK-Vorauszahlungen des Mieters | Hausgeld an die Gemeinschaft |
| Absender | Eigentümer (sonst Absender der Immobilie) | Absender der Immobilie |
| Konto | Konto für die Mieter-Abrechnung, sonst das der Immobilie | Konto der Immobilie |

Im Reiter Abrechnung führen die Knöpfe **Mieter** bzw. **Eigentümer** zum Export.

## Export

Die Exportseite zeigt links die Auswahl und rechts die Vorschau.

- **Inhalt:** Brief (immer), **Erhaltungsrücklage** (im Brief auf Seite 2, abwählbar), **Belegliste** nach Kostenart
  (bei Mietern nur umlagefähige Kosten).
- **Anlagen:** hochgeladene Belege und Belege der Buchungen, mit „alle/keine“.
- **PDF-Vorschau** zeigt das fertige PDF im Vorschaufenster, **„Zurück zur Briefansicht“** wechselt zurück.
- **PDF speichern** lädt die Datei herunter.

## Der Brief

Zwei Seiten nach DIN 5008 für Fensterumschläge (Falz- und Lochmarken):

1. Absender, Empfänger, Erstellt am, Objekt, Zeitraum, Monate, Kostenaufstellung mit Verteilung, Ergebnis.
2. Zahlungsaufforderung bzw. Gutschrift, Kontodaten mit **GiroCode** (zum Abscannen in der Banking-App),
   Hinweis auf die Belegeinsicht, Liste der Anlagen, bei der Eigentümer-Abrechnung Rücklage und Kontostände.

![Betriebskostenabrechnung als PDF mit GiroCode (Demo-Daten)](bilder/04-abrechnung-brief.png)

Unter **Einstellungen → Logo & Brief** stellst du Logo, Fußzeile „Erstellt mit Immobilienverwalter“ und die Lage des
Anschriftfelds ein. Die Anschrift lässt sich verschieben, falls sie im Umschlag nicht genau im Fenster sitzt.
