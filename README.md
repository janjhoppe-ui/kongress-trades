# Kongress Trades

Statische Webseite, die die Wertpapiergeschäfte von Mitgliedern des US Kongresses anzeigt. Die Daten stammen aus den offiziellen Periodic Transaction Reports nach dem STOCK Act und werden jeden Tag automatisch über GitHub Actions aktualisiert.

## Aufbau

`scraper/fetch.py` lädt neue Meldungen vom House Clerk (PDF) und vom Senate eFD (HTML), wertet sie aus und schreibt sie nach `data/trades.json`. Bereits verarbeitete Meldungen stehen in `data/state.json` und werden beim nächsten Lauf übersprungen.

`scraper/performance.py` lädt für alle Aktientrades der letzten zwölf Monate die Schlusskurse von Yahoo Finance und berechnet je Trade die Rendite seit dem Handelstag sowie den Vergleich mit dem S&P 500 (SPY). Bei Verkäufen zählt die Gegenrichtung. Die Rangliste der Politiker landet in `data/performance.json`.

`scraper/institutions.py` lädt die 13F Portfolios bekannter Investoren, die Insiderkäufe aus Formular 4 und die Transaktionsberichte von Donald Trump (OGE Formular 278‑T). Die Ticker zu den CUSIP Nummern kommen von OpenFIGI.

`scraper/markets.py` lädt die Kurse von S&P 500, Nasdaq, Gold, Silber, Bitcoin und Ethereum. Außerdem berechnet es die Sektorrotation der elf SPDR Sektor ETFs gegenüber dem S&P 500, als Tabelle der relativen Stärke und als Relative Rotation Graph. Dieser Schritt läuft zusätzlich jede Stunde über `.github/workflows/markets.yml`.

`scraper/signals.py` verbindet Insiderkäufe, 13F Änderungen, Kongresstrades und den Kurstrend zu einem Punktwert je Aktie und erzeugt daraus die Seite Kaufempfehlungen (`data/signals.json`). Die Gewichtung ist im Skript und auf der Seite erklärt. Das ist keine Anlageberatung.

`scraper/ta.py` enthält die technischen Indikatoren 200 Tage Linie, RSI, MACD und Point and Figure, `scraper/model.py` das gemeinsame Punktesystem. `scraper/backtest.py` testet das Modell ohne Nachrichten an den historischen Daten seit März 2025 und läuft monatlich über `.github/workflows/backtest.yml`.

`scraper/extras.py` ordnet jede Aktie über den SIC Code der SEC einer Branche zu, gleicht Kongresstrades mit den Ausschüssen der Politiker ab, lädt die Leerverkaufsdaten der FINRA und die Eigengeschäfte deutscher Führungskräfte von der BaFin und berechnet die Branchen Heatmap.

`index.html`, `style.css` und `app.js` bilden die Webseite. Sie lädt `data/trades.json` direkt im Browser und braucht keinen Server.

`.github/workflows/update.yml` startet den Abruf jeden Tag um 06:17 UTC und committet neue Daten.

## Einrichtung auf GitHub

1. Repository auf GitHub anlegen und diesen Ordner hochladen.
2. Unter Settings, Pages als Quelle „Deploy from a branch“ mit dem Branch `main` und dem Ordner `/ (root)` wählen.
3. Unter Settings, Actions, General bei „Workflow permissions“ die Option „Read and write permissions“ aktivieren.
4. Unter Settings, Secrets and variables, Actions, Variables eine Variable `SEC_USER_AGENT` anlegen, zum Beispiel `Kongress Trades deine@email.de`. Die SEC verlangt bei automatischen Abrufen eine Kontaktadresse.
5. Unter Actions den Workflow „Daten aktualisieren“ einmal von Hand starten, um alles zu prüfen.

## Hinweise

Das Senatsportal verlangt die Bestätigung, dass die Daten nicht für rechtswidrige oder kommerzielle Zwecke außer Nachrichten und nicht für Spendenaufrufe genutzt werden. Das Skript gibt diese Bestätigung beim Abruf automatisch ab. Handschriftliche Papiermeldungen werden nicht ausgewertet, sondern nur verlinkt. Die automatische Auswertung kann Fehler enthalten. Maßgeblich ist das verlinkte Originaldokument.

Lokal testen:

```bash
pip install -r scraper/requirements.txt
python scraper/fetch.py
python scraper/performance.py
python -m http.server 8000
```
