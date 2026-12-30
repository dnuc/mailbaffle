# MailBaffle

[English](README.md) | Deutsch

Web-App für Alias-Adressen auf der eigenen Catch-all-Domain: für jeden Anbieter eine eigene Adresse wie `otto.x2uy@example.com`, mit einem Klick angelegt und kopiert.

- **Sperren per Klick:** Kommt über einen Alias Spam, sperrst du ihn. Die App trägt die Adresse per ManageSieve in den Filter beim Mailanbieter ein, getestet mit mailbox.org.
- **Alias auf Zeit:** Adressen für 7, 30 oder 90 Tage. Danach sperrt die App sie von selbst.
- **Bitwarden:** holt beim Anlegen eines Logins direkt einen neuen Alias. Die App verhält sich dafür wie ein selbst gehostetes SimpleLogin.
- **iPhone-Kurzbefehl und Lesezeichen:** ein Alias für die Webseite, auf der du gerade bist.
- **Überblick:** Suche, Notizen und CSV-Export.

Mails verarbeitet die App nicht: Das macht der Catch-all beim Mailanbieter, auch wenn der Server aus ist. Sie läuft als Docker-Container, zum Beispiel auf einem NAS, und braucht nur die Python-Standardbibliothek.

![Liste der Aliasse, oben entsteht beim Tippen eine neue Adresse](bilder/liste.png)

<details>
<summary>Weitere Bilder: Verbindungen und iPhone im Dunkelmodus</summary>

![Seite „Verbindungen“ mit Mailanbieter, Bitwarden, iPhone-Kurzbefehl und Lesezeichen](bilder/verbindungen.png)

<img src="bilder/iphone.png" width="320" alt="MailBaffle auf dem iPhone im Dunkelmodus">

</details>

## Voraussetzungen

- Docker auf einem Gerät im Heimnetz.
- Eine eigene Domain mit Catch-all, egal bei welchem Anbieter. Das reicht zum Anlegen und Verwalten von Aliassen.
- Zum Sperren per Klick ein Postfach mit ManageSieve-Zugang. Entwickelt und getestet ist das mit mailbox.org. Andere Anbieter lassen sich mit `SIEVE_HOST` eintragen, sind aber ungetestet. Ohne Zugang zeigt die App die Sieve-Regel zum Selbsteintragen an.

## Einrichten

1. Einen Ordner für die App anlegen, darin `app` (die sechs Dateien aus diesem Repo) und einen leeren Ordner `data`. Wer das Repo klont, legt nur noch `data` an.
2. In `docker-compose.yml` die Werte `ALIAS_DOMAIN`, `APP_PASSWORD` und `PROTECTED` anpassen.
3. Starten:
   - **Kommandozeile:** `docker compose up -d` in diesem Ordner.
   - **Portainer:** einen neuen Stack anlegen, `docker-compose.yml` einfügen und unter „Environment variables“ `APP_DIR` auf den vollen Pfad des Ordners setzen. Auf einem Synology-NAS ist das zum Beispiel `/volume1/docker/mailbaffle`.
4. `http://<Server-IP>:8095` öffnen. Empfohlen, und für Bitwarden und den iPhone-Kurzbefehl nötig: im Reverse Proxy einen Namen wie `mailbaffle.example.com` mit HTTPS auf Port 8095 leiten.

Die App ist für das Heimnetz oder VPN gedacht. Nicht ins Internet freigeben.

Passwörter mit einem `$` im Stack als `$$` schreiben, sonst kommen sie verändert an.

## Sicherheit

- **HTTPS ist empfohlen, im eigenen Netz aber kein Muss.** Über `http://<Server-IP>:8095` könnte höchstens jemand mitlesen, der schon im selben Netz ist. Die Verbindung zu Bitwarden und der iPhone-Kurzbefehl lassen sich nur über HTTPS einrichten. Wer den Weg ohne HTTPS schließen will und den Reverse Proxy auf demselben Gerät hat, trägt im Stack `127.0.0.1:8095:8080` ein.
- Eine Anmeldung gilt 90 Tage. „Abmelden“ beendet sie sofort, ein neues `APP_PASSWORD` meldet alle Geräte ab.
- Nach 5 falschen Passwörtern ist die Anmeldung von diesem Gerät 15 Minuten gesperrt, nach 50 insgesamt für alle. Wer schon angemeldet ist, merkt davon nichts. Ist Port 8095 im Netz offen, kann ein Gerät die 5er-Grenze umgehen, die 50er nicht. Mit `127.0.0.1:8095:8080` geht auch das nicht.
- Adressen unter `PROTECTED` lassen sich weder anlegen noch sperren. War eine schon gesperrt, wird sie beim Neustart entsperrt.
- Das Lesezeichen nur auf Seiten benutzen, denen du traust. Fragt die App danach unerwartet nach dem Passwort, zuerst die Adresse im Browser prüfen.
- Läuft die App unter einem Namen außerhalb deiner Alias-Domain, muss er im Stack bei `APP_HOST` stehen. Sonst meldet sie „Unbekannter Servername“.

Sicherheitslücken bitte wie in [SECURITY.md](SECURITY.md) beschrieben melden.

## Sperren einschalten

`SIEVE_USER` und `SIEVE_PASSWORD` im Stack eintragen und neu starten. Die App pflegt dann in deinem Filter beim Mailanbieter genau eine Regel namens „Alias-Sperrliste“, vor allen anderen Regeln. Deine übrigen Regeln bleiben unverändert. Vor jeder Änderung sichert sie das alte Filterskript in `data/filter-sicherungen`.

- Beim ersten Start mit leerer Datenbank übernimmt die App Adressen, die schon in einer Regel „Alias-Sperrliste“ stehen, als gesperrte Einträge.
- Danach einmal prüfen: Alias sperren, von außen eine Testmail schicken, im Webmailer nachsehen, ob deine Regeln noch vollständig sind.
- Die Regel im Webmailer nicht von Hand ändern. Die App überschreibt sie beim nächsten Sperren.
- Verworfene Mails sind weg. Wer sie lieber aufhebt, trägt bei `BLOCK_FOLDER` einen vorhandenen Ordner ein.
- Erkannt wird die Zustelladresse in X-Original-To oder Delivered-To. Fehlt X-Original-To, zählen auch An und Cc. Dann wird auch eine Mail verworfen, die an dich geht und nur nebenbei einen gesperrten Alias im Cc hat. Im Zweifel `BLOCK_FOLDER` nutzen.

## Lesezeichen für den Browser

In der App unter „Verbindungen“ den Knopf „Alias anlegen“ in die Lesezeichenleiste ziehen. Ein Klick darauf öffnet auf einer beliebigen Webseite die App, der Anbieter ist dann schon eingetragen. Ändert sich die Adresse der App, das Lesezeichen neu ziehen.

## Bitwarden

Bitwarden kann beim Anlegen eines Logins direkt einen Alias aus dieser App holen. Die App verhält sich dafür wie ein selbst gehostetes SimpleLogin.

1. In der App unter „Verbindungen“ bei Bitwarden „Einrichten“ öffnen und „Schlüssel erzeugen“ drücken.
2. In Bitwarden im Generator Benutzername, „Weitergeleitetes E-Mail-Alias“, Dienst „SimpleLogin“ wählen und Server-URL und API-Schlüssel eintragen.

Der Schlüssel ist nur direkt nach dem Erzeugen sichtbar, gespeichert wird eine Prüfsumme. Er kann nur Aliasse anlegen, höchstens 20 pro Stunde. „Verbindung trennen“ schaltet die Schnittstelle ab.

Bitwarden verlangt HTTPS und einen Namen, eine IP-Adresse geht nicht. Wer innerhalb von 10 Minuten für genau dieselbe Webadresse mehrmals generiert, bekommt denselben Alias.

## iPhone-Kurzbefehl

Webseite teilen, Alias liegt in der Zwischenablage. Die Schritte zum Anlegen stehen in der App unter „Verbindungen“ beim iPhone-Kurzbefehl. Der Kurzbefehl hat einen eigenen Schlüssel, unabhängig von Bitwarden. Die Grenze von 20 neuen Aliassen pro Stunde gilt für beide zusammen.

## Alias auf Zeit

Beim Anlegen unter „Notiz, Wunschname oder Ablauf“ 7, 30 oder 90 Tage wählen. Danach sperrt die App die Adresse, geprüft wird alle 5 Minuten. In der Liste lässt sich der Ablauf ändern oder aufheben. Ist der Server zu dem Zeitpunkt aus, holt die App das nach dem Start nach. Ohne eingetragenen Zugang zum Mailanbieter musst du die neue Regel auch hier selbst übernehmen.

## Aktualisieren

Die Dateien im Ordner `app` durch die neuen ersetzen und den Container neu starten. Der Ordner `data` bleibt, eine ältere Datenbank übernimmt die App beim Start ohne Verlust.

## Sicherung

Alles Wichtige liegt in `data/mailbaffle.db`. Den Ordner `data` regelmäßig sichern, zusätzlich gibt es einen CSV-Export in der App.

## Tests

`tests/run.sh` startet einen lokalen Mailserver und prüft Server, Sieve-Übertragung und Oberfläche. mailbox.org oder ein echter Server werden dabei nicht berührt. Gedacht ist das Skript für ein Linux-System oder einen Container, denn es braucht root, Dovecot 2.3 mit ManageSieve, den Benutzer `vmail` und für die Browser-Tests Node mit Playwright, Google Chrome und Chromium. Fehlen Node oder die Browser, laufen die Python-Tests trotzdem, die Browser-Tests werden als Fehler gemeldet.

Echtes Bitwarden, ein echtes iPhone und der Docker-Container sind nicht abgedeckt.

## Issues und Beiträge

MailBaffle ist ein Freizeitprojekt. Fehlermeldungen und Ideen sind als Issue willkommen, auf Deutsch oder Englisch, eine Zusage für Support oder Antworten gibt es aber nicht. Bitte keine echten Passwörter, Schlüssel und Mailadressen angeben.

Pull Requests nehme ich nicht an. Wer etwas ändern möchte, kann das Projekt gern forken.

Sicherheitslücken bitte nicht als Issue melden, siehe [SECURITY.md](SECURITY.md).

## Schrift

Geist, © The Geist Project Authors, SIL Open Font License 1.1, siehe [app/geist-OFL.txt](app/geist-OFL.txt). Die Schriftdatei liegt in `app`, die Seite lädt nichts aus dem Internet.

## Lizenz

MIT, siehe [LICENSE](LICENSE).
