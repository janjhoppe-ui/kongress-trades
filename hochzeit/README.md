# Hochzeits-Polaroids für Ceren und Tahir

Eine kleine Seite, auf der Gäste Fotos aufnehmen oder hochladen können. Alle Fotos hängen als Polaroids an einer Wäscheleine, vor einem Herz mit dem Schriftzug Cinematic Ceren & Tahir und Just Married.

## Starten

    cd hochzeit
    node server.js

Danach ist die Seite unter http://localhost:3000 erreichbar. Es werden keine Pakete benötigt, Node 18 oder neuer reicht.

## Einstellungen über Umgebungsvariablen

* PORT legt den Port fest (Standard 3000).
* DATA_DIR legt fest, wo Fotos gespeichert werden (Standard hochzeit/data).
* ADMIN_TOKEN erlaubt das Löschen eines Fotos per DELETE /api/photos/ID mit dem Header X-Admin-Token.

## Hinweise

Die Kamera im Browser funktioniert nur über HTTPS oder auf localhost. Auf dem Handy öffnet der Knopf direkt die Kamera-App.
Der Server muss dauerhaft laufen und einen Speicher behalten, zum Beispiel auf einem kleinen Server, bei Render, Railway oder Fly.io mit Volume.
