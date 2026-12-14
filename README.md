# Heuhaufen

Heuhaufen überwacht eBay-Gesuche und schickt über [ntfy](https://ntfy.sh) eine Push-Nachricht aufs Handy,

- wenn eine Auktion kurz vor Ende (Standard: 10 Minuten) noch unter deinem Höchstpreis liegt; über den Knopf „1 Min vorher erinnern“ kommt eine Minute vor Schluss ein zweiter, dringender Hinweis, falls der Preis dann noch passt,
- wenn ein Sofortkauf-Angebot unter deinem Höchstpreis neu auftaucht.

Es nutzt die offizielle eBay Browse API und läuft als einzelner Docker-Container ohne weitere Dienste, zum Beispiel auf einem NAS. Auf derselben Installation können mehrere Personen völlig getrennt ihre eigenen Gesuche verwalten.

> Heuhaufen ist noch in Entwicklung (Version 0.x). Neue Versionen und Änderungen stehen unter [Releases](https://github.com/Serifenlos/Heuhaufen/releases).

## Was es kann

- Beliebig viele Gesuche mit Suchbegriff, Ausschlusswörtern, Angebotsformat (Auktion, Sofortkauf, beides), Standort (Deutschland, EU, weltweit) und Zustand; defekte Artikel („Als Ersatzteil/defekt“) lassen sich mitsuchen, ausschließen (Vorgabe für neue Gesuche) oder allein suchen
- Auf Wunsch nur in bestimmten eBay-Kategorien, auch in mehreren: Auswahl zum Durchklicken wie in der eBay-App, mit Suche und Vorschlägen passend zum Suchbegriff. Eine Kategorie schließt ihre Unterkategorien ein. Mit Kategorie geht es auch ganz ohne Suchbegriff, etwa „alles in Herren, Größe L, unter 20 €“ (nicht in einer Hauptkategorie, das verlangt eBay). Das Gesuch zeigt seine Kategorien mit ganzem Pfad (Kleidung & Accessoires › Herren › Herrenmode), jedes Angebot seine eigene eBay-Kategorie
- Innerhalb gewählter Kategorien auch nach Artikelmerkmalen, zum Beispiel Größe M oder L und Farbe Schwarz, mit Vorschlägen für Merkmale und Werte samt Anzahl der Angebote, sortiert nach Häufigkeit oder A–Z
- Höchstpreis wahlweise mit oder ohne Versandkosten, Option „nur versandkostenfrei“; Preise werden mit Versand angezeigt (daneben Artikelpreis und Versand), abschaltbar
- Es werden nur Angebote berücksichtigt, die nach Deutschland versendet werden; bei Angeboten außerhalb der EU weist die Benachrichtigung auf möglichen Zoll hin
- Angebote nur zur Abholung: im Umkreis deiner Postleitzahl, alle mit Entfernung markiert, oder ausgeblendet. Angebote, die du im Umkreis abholen kannst, sind markiert und zählen ohne Versandkosten, auch beim Limit
- Beim Öffnen erscheinen alle Angebote (einstellbar: auch ein Reiter wie „heute“ oder die Übersicht der Gesuche)
- Übersicht der Gesuche: je Gesuch eine Kachel mit der Zahl der Treffer unter dem Limit und wie viele davon neu sind (in den letzten 24 Stunden gefunden), darunter die nächsten zwei Treffer mit Bild, Restzeit und Preis; sortiert nach der nächsten endenden Auktion. Sucht Heuhaufen gerade nach einem Gesuch (etwa gleich nach dem Anlegen), dreht sich ein Zeichen, und die Treffer erscheinen danach von selbst. Hell oder dunkel nach Systemeinstellung
- „Alle Angebote“: alle Angebote unter dem Limit aus allen aktiven Gesuchen in einer Liste, nach Ende sortiert, mit Reitern für heute, morgen, übermorgen, Sofortkauf und alles
- Treffer sortierbar nach Endzeit, Preis, Einstelldatum oder Entfernung und seitenweise (Vorgabe 20 pro Seite, einstellbar); unpassende Angebote lassen sich ausblenden (am Handy durch Wischen nach links, am Rechner mit dem Auge, außerdem in der Galerie; unten erscheint kurz „Rückgängig“) und werden dann auch nicht mehr gemeldet. Stellt der Verkäufer ein ausgeblendetes Angebot neu ein, blendet Heuhaufen es 60 Tage lang von selbst aus
- Herz für Auktionen (in der Galerie): Heuhaufen bleibt dran, auch wenn das Gebot über dein Limit steigt, und meldet sich vor dem Ende wie bei jeder Auktion, nur mit ❤️ vorn
- Zustand jedes Angebots im Wortlaut von eBay (zum Beispiel „Gebraucht“ oder „Als Ersatzteil/defekt“), in der Liste und in den Benachrichtigungen
- Bilder-Galerie: Ein Klick aufs Vorschaubild oder den Titel zeigt alle Bilder des Angebots groß (mit [PhotoSwipe](https://photoswipe.com)), daneben Preis, Zustand, Gebote, Artikelmerkmale und die Beschreibung des Verkäufers; zu eBay geht es über den Knopf in der Galerie oder mit gedrückter Cmd-/Strg-Taste. Wer seitlich über die Angaben wischt (am Rechner: Pfeile oben in der Leiste oder seitlich mit dem Trackpad), kommt zum nächsten bzw. vorigen Angebot der Liste, so lassen sich alle Treffer der Reihe nach durchsehen
- Durchschnittspreis (Ø) neben jedem Angebot: Vergleich mit den Sofortkauf-Angeboten desselben Produkts der letzten Monate, auf Wunsch getrennt nach neu und gebraucht; deutlich günstigere Angebote sind grün markiert
- Mehrere Konten: Wer Heuhaufen installiert, ist Admin und lädt weitere Personen per Link ein. Jedes Konto hat eigene Gesuche, eigene Einstellungen und eigene eBay-Zugangsdaten
- Sicherer Login mit Benutzername oder E-Mail-Adresse: Argon2-Passwort-Hash, Sperre nach Fehlversuchen, „Angemeldet bleiben“ für 3 Monate, optional Zwei-Faktor per Authenticator-App, Übersicht und Abmeldung aller Geräte

So arbeitet Heuhaufen: Es sucht im eingestellten Intervall (Standard 15 Minuten, pro Gesuch änderbar) nach neuen Angeboten und merkt sich jede Auktion mit ihrer Endzeit. Genau X Minuten vor Ende fragt es den aktuellen Preis einmal ab und meldet sich, wenn er unter deinem Limit liegt. Dadurch braucht es nur wenige API-Abfragen.

## Voraussetzungen

- **Docker mit Docker Compose**, direkt oder über Portainer. Das Image gibt es für x86-64 (`linux/amd64`), nicht für ARM-Geräte wie den Raspberry Pi.
- **Ein Konto im [eBay Developer Program](https://developer.ebay.com)** mit einem *Production*-Keyset. Daraus brauchst du die **App ID** und die **Cert ID**; du trägst sie nach dem ersten Login in den Einstellungen ein. Jede Person mit eigenem Konto in Heuhaufen braucht dafür ein eigenes Keyset. Heuhaufen liest nur öffentliche Suchergebnisse; ein Login mit deinem eBay-Konto ist nicht nötig.
- **Ein ntfy-Server und die ntfy-App** auf dem Handy. Das kann eine eigene Instanz sein oder der öffentliche Server `https://ntfy.sh`.
- Heuhaufen ist auf **eBay.de** ausgelegt: Lieferung nach Deutschland, deutsche Postleitzahlen, Preise in Euro.

## Installation

Alle Werte stehen direkt in der Compose-Datei [`docker/docker-compose.yml`](docker/docker-compose.yml). Ersetze darin das Passwort für den ersten Login, bei Bedarf `PUID`/`PGID` und den Datenordner.

### Mit Docker Compose

```bash
mkdir heuhaufen && cd heuhaufen
curl -O https://raw.githubusercontent.com/Serifenlos/Heuhaufen/main/docker/docker-compose.yml
```

Die Datei öffnen, die Werte eintragen und starten:

```bash
docker compose up -d
```

Die Datenbank liegt danach im Ordner `data` neben der Compose-Datei.

### Mit Portainer

1. Einen Ordner für die Daten anlegen, zum Beispiel `/volume1/docker/heuhaufen` auf einer Synology.
2. **Stacks → Add stack**, Name `heuhaufen`, **Web editor**.
3. Den Inhalt von [`docker/docker-compose.yml`](docker/docker-compose.yml) einfügen und darin eintragen:
   - bei `ADMIN_PASSWORD` das Passwort für den ersten Login (mindestens 10 Zeichen),
   - bei `PUID` und `PGID` die Werte für deinen Datenordner (Synology meist `1026` und `100`),
   - bei `volumes` links statt `./data` den Ordner aus Schritt 1, also `/volume1/docker/heuhaufen:/data`.
4. **Deploy the stack.**

Ist Port 8765 schon belegt, in der Compose-Datei bei `8765:8000` die linke Zahl ändern.

## Erste Schritte

1. `http://ADRESSE-DEINES-SERVERS:8765` öffnen und mit `ADMIN_USER` und `ADMIN_PASSWORD` anmelden.
2. Unter **Einstellungen**:
   - unter **eBay-Verbindung** App ID und Cert ID eintragen und speichern; Heuhaufen prüft die Verbindung gleich
   - Postleitzahl und Umkreis für Abholung eintragen
   - ntfy-Adresse, Topic und gegebenenfalls Access-Token eintragen und **Testnachricht senden**
3. Das erste Gesuch anlegen.

`ADMIN_PASSWORD` wird nur beim allerersten Start verwendet. Später änderst du das Passwort in den Einstellungen. Die Zeile kannst du danach aus der Compose-Datei löschen, dann steht dort kein Passwort mehr.

## Weitere Personen einladen

Nur der Admin (das Konto aus `ADMIN_USER`) kann einladen, unter **Nutzer** (auf dem Handy: *Einstellungen → Nutzer*).

1. E-Mail-Adresse eintragen und **Einladung erzeugen**. Heuhaufen verschickt selbst keine E-Mails: Du bekommst einen Link mit fertigem Text und schickst ihn über **Im Mailprogramm öffnen** oder per Kopieren aus deinem eigenen Mailprogramm.
2. Mit dem Link legt die Person Benutzernamen und Passwort fest. Er gilt 7 Tage und nur einmal; ein neuer Link macht den alten ungültig.
3. Danach trägt sie in ihren Einstellungen ihre eigenen eBay-Zugangsdaten und ntfy ein.

Damit der Link von außen funktioniert, trage unter *Einstellungen → Standort und Suche* die **Adresse von Heuhaufen** ein, so wie die eingeladene Person sie erreicht. Sonst enthält der Link die Adresse, über die du gerade angemeldet bist.

Die Konten sind völlig getrennt. Auch der Admin sieht nur die Konten selbst (Benutzername, E-Mail-Adresse, letzte Anmeldung), keine Gesuche oder Einstellungen. Unter **Nutzer** kann er ein Konto sperren (Anmeldung nicht möglich, Gesuche ruhen), löschen (mit allen Gesuchen und Einstellungen) oder einen Link zum Zurücksetzen des Passworts erzeugen.

## Updates

Mit Docker Compose:

```bash
docker compose pull && docker compose up -d
```

In Portainer den Stack öffnen, **Update the stack** wählen und dabei das erneute Laden des Images aktivieren.

Deine Gesuche und Einstellungen bleiben im Datenordner erhalten. Mit dem Update auf Version 0.4 (mehrere Konten) gehört alles Bisherige automatisch dem Admin. Was sich geändert hat, steht unter [Releases](https://github.com/Serifenlos/Heuhaufen/releases). Die laufende Version zeigt Heuhaufen unter *Einstellungen → Über Heuhaufen*.

Welche Version du bekommst, legst du über den Image-Tag in der Compose-Datei fest:

| Tag | Bedeutung |
| --- | --- |
| `latest` | immer die neueste Version |
| `0.1` | die neueste Version aus der Reihe 0.1.x |
| `0.1.3` | genau diese Version |


### Umstieg von „Ebay Watcher“

Bis November 2026 hieß Heuhaufen „Ebay Watcher“ (Image `ghcr.io/serifenlos/ebaywatcher`). Beim ersten Start übernimmt Heuhaufen die alte Datenbank `ebay-watcher.db` aus dem Datenordner unter dem neuen Namen `heuhaufen.db`, mit allen Gesuchen, Einstellungen, Durchschnittspreisen und Anmeldungen. Du bleibst angemeldet. Stehen in der alten Compose-Datei noch `EBAY_CLIENT_ID` und `EBAY_CLIENT_SECRET`, übernimmt Heuhaufen sie einmal in die Einstellungen; danach kannst du die beiden Zeilen löschen.

1. Den alten Container stoppen und den Datenordner sichern (einfach kopieren).
2. In der Compose-Datei das Image auf `ghcr.io/serifenlos/heuhaufen:latest` ändern (neue Vorlage: [`docker/docker-compose.yml`](docker/docker-compose.yml)). Wichtig: derselbe Datenordner wie bisher (links bei `volumes`). Wer den Ordner umbenennen möchte, macht das, solange der Container gestoppt ist, und trägt den neuen Pfad ein.
3. Starten. Im Container-Log steht einmal „Datenbank ebay-watcher.db übernommen als heuhaufen.db“.

In Portainer am einfachsten: den alten Stack stoppen, einen neuen Stack `heuhaufen` mit der neuen Compose-Datei und deinen Werten anlegen, prüfen, ob alles da ist, und erst dann den alten Stack löschen. Der Datenordner bleibt dabei erhalten, weil er auf dem Server liegt und nicht im Stack. Alter und neuer Container dürfen nie gleichzeitig laufen.

## Sicherheit und HTTPS

Heuhaufen ist für das eigene Heimnetz gedacht. Gib den Port nicht im Router frei; von unterwegs erreichst du ihn am besten per VPN.

**HTTPS:** Über `http://SERVER:8765` gehen Passwort und Anmeldung unverschlüsselt durchs Netz. Schalte deshalb einen Reverse Proxy mit HTTPS davor, etwa den von Synology DSM, Nginx Proxy Manager oder Caddy, mit Ziel `http://SERVER:8765`, und erlaube dort am besten nur Zugriffe aus dem eigenen Netz. Sobald die Seite per HTTPS aufgerufen wird, setzt Heuhaufen seine Cookies automatisch mit dem Secure-Flag. Soll Heuhaufen nur noch über den Proxy erreichbar sein, trage in der Compose-Datei bei `ports` `127.0.0.1:8765:8000` ein. HSTS („immer HTTPS“) schaltest du bei Bedarf im Proxy ein; Heuhaufen setzt es nicht selbst, weil es für den ganzen Rechnernamen gilt und andere Dienste unter demselben Namen aussperren kann.

**Reverse Proxy und echte Adressen:** Hinter einem Proxy sieht Heuhaufen nur dessen Adresse. Wer wirklich anfragt und ob die Verbindung verschlüsselt war, steht in den Kopfzeilen `X-Forwarded-For` und `X-Forwarded-Proto`. Die kann jeder mitschicken, deshalb glaubt Heuhaufen sie nur dem eigenen Container und seinem Docker-Gateway. Darüber kommt ein Proxy an, der auf demselben Server läuft, zum Beispiel der von Synology DSM. Läuft dein Proxy in einem anderen Container oder auf einem anderen Rechner, trage seine Adresse oder sein Netz in `FORWARDED_ALLOW_IPS` ein. Im Protokoll des Containers steht beim Start, wem Heuhaufen diese Angaben glaubt.

**Was Heuhaufen selbst tut:**

- Passwörter liegen nur als Argon2-Hash in der Datenbank, Sitzungen und Einladungs-Links nur als Hash. Die Datenbank ist nur für den Besitzer des Datenordners lesbar.
- Nach fünf Fehlversuchen von einer Adresse oder zwanzig für einen Benutzernamen ist die Anmeldung eine Viertelstunde gesperrt, nach fünf falschen Codes auch die Zwei-Faktor-Anmeldung. Die Zwei-Faktor-Anmeldung schaltest du unter *Einstellungen → Anmeldung und Sicherheit* ein.
- Jedes Konto sieht nur seine eigenen Gesuche, Einstellungen und Zugangsdaten, auch der Admin sieht die der anderen nicht.
- Eingeladene Konten können Benachrichtigungen nur an den ntfy-Server des Admins oder an einen öffentlichen Server mit `https://` schicken, nicht an Geräte im Heimnetz.
- Der Container läuft ohne Root-Rechte und kann sich keine dazuholen. Er nimmt nur Anfragen bis 256 KB an.
- Seiten gehen komprimiert raus. Damit sich dabei kein Geheimnis über die Größe der Antworten erraten lässt (BREACH), steht das Formular-Token in jeder Antwort anders verpackt da.
- Nach außen spricht Heuhaufen nur mit eBay (Suche und Bilder) und mit deinem ntfy-Server. Es gibt keine Statistik, keine Fernwartung und kein Konto, das du nicht selbst angelegt hast.
- Beim Bauen des Images läuft ein Selbsttest (`docker/selbsttest.py`). Passt etwas nicht, entsteht kein neues Image.

**Aktuell bleiben:** Sicherheitslücken in den verwendeten Paketen behebt ein neues Image. Hol dir deshalb gelegentlich das neueste (`docker compose pull && docker compose up -d` bzw. in Portainer **Update the stack** mit **Re-pull image**).

Bei einem öffentlichen ntfy-Server wie `ntfy.sh` kann jeder mitlesen, der den Topic-Namen kennt. Wähle dort einen schwer zu erratenden Namen oder nutze einen eigenen Server mit Access-Token.

## Passwort vergessen

Für eingeladene Konten erzeugt der Admin unter **Nutzer** einen **Link zum Zurücksetzen** (24 Stunden gültig, nur einmal). Damit legt die Person ein neues Passwort fest; die Zwei-Faktor-Anmeldung ist danach aus und alle Geräte sind abgemeldet.

Für das Konto des Admins: In der Compose-Datei `ADMIN_PASSWORD` auf ein neues Passwort setzen (mindestens 10 Zeichen), die Zeile `ADMIN_RESET: "true"` einkommentieren und den Container neu starten (`docker compose up -d` bzw. in Portainer **Update the stack**). Beim Start wird das Passwort zurückgesetzt, die Zwei-Faktor-Anmeldung ausgeschaltet und alle Geräte werden abgemeldet. Danach `ADMIN_RESET` wieder entfernen.

## Umgebungsvariablen

| Variable | Standard | Bedeutung |
| --- | --- | --- |
| `ADMIN_USER` | `admin` | Benutzername des Admins beim ersten Start |
| `ADMIN_PASSWORD` | zufällig | Passwort beim ersten Start, mindestens 10 Zeichen. Fehlt es, ist es kürzer oder steht noch der Platzhalter aus der Vorlage da, erzeugt Heuhaufen ein zufälliges und schreibt es ins Container-Log |
| `ADMIN_RESET` | – | `true` setzt beim Start das Passwort des Admins auf `ADMIN_PASSWORD` zurück und schaltet 2FA ab |
| `PUID` / `PGID` | `1000` | Benutzer und Gruppe, denen der Datenordner gehört. Auf Synology meist `1026` und `100`; per SSH zeigt `id` deine Werte |
| `TZ` | `Europe/Berlin` | Zeitzone für die Anzeige |
| `COOKIE_SECURE` | `auto` | `true` erzwingt Secure-Cookies, `auto` setzt sie nur bei HTTPS |
| `FORWARDED_ALLOW_IPS` | Container und Docker-Gateway | Wem Heuhaufen `X-Forwarded-For` und `X-Forwarded-Proto` glaubt: Adressen oder Netze mit Komma, etwa `172.20.0.5, 10.0.0.0/24`. `none` glaubt niemandem, `*` allen (nur wenn wirklich jede Anfrage über den Proxy kommt) |
| `EBAY_CLIENT_ID` / `EBAY_CLIENT_SECRET` | – | nicht mehr nötig: Die eBay-Zugangsdaten stehen in den Einstellungen. Sind sie hier noch gesetzt, übernimmt Heuhaufen sie beim Start einmal in die Einstellungen des Admins |

Den Datenordner legst du in der Compose-Datei bei `volumes` fest (links der Ordner auf dem Server).

## Gut zu wissen

- **eBay begrenzt die Abfragen pro Tag** (für die Browse API standardmäßig 5.000), und zwar je Keyset. Weil jedes Konto eigene Zugangsdaten hat, hat auch jedes sein eigenes Tageslimit. Wie viele heute verbraucht sind und wofür (Suche, Endspurt, Erinnerung, Durchschnittspreis, Galerie), zeigt Heuhaufen unter *Einstellungen → eBay-Verbindung*. Seiten anschauen kostet keine Abfragen. Heuhaufen spart von selbst: Bei „Auktion und Sofortkauf“ reicht eine Abfrage für beide, solange es höchstens 200 Treffer gibt, und Abholangebote im Umkreis sucht es höchstens einmal pro Stunde. Jede gewählte Kategorie ist bei eBay eine eigene Suche: Ein Gesuch mit drei Kategorien braucht pro Suchlauf dreimal so viele Abfragen. Je Angebotsformat und Kategorie holt ein Suchlauf höchstens so viele Treffer, wie im Gesuch unter *Weitere Optionen* eingestellt (200, 600 oder 1.000, Vorgabe in den Einstellungen; je 200 Treffer eine Abfrage). Gibt es mehr, zählen die Auktionen, die zuerst enden, und die neuesten Sofortkäufe; die Seite des Gesuchs weist darauf hin. Bei vielen Gesuchen hilft ein längeres Suchintervall, für einzelne Gesuche unter *Weitere Optionen*. Bei reinen Auktionen reichen meist 60 Minuten, weil Heuhaufen jede gemerkte Auktion kurz vor Ende ohnehin eigens prüft. Die Galerie fragt beim Öffnen einmal nach Beschreibung und Geboten, für dasselbe Angebot höchstens alle 10 Minuten.
- **Durchschnittspreis:** Verkaufte Preise gibt die eBay-API nicht heraus. Der Ø ist deshalb der Median der Sofortkauf-Angebote desselben Produkts, also ein Angebotspreis. Heuhaufen merkt sich die Angebote, die es dabei sieht, und zählt alle, die im eingestellten Zeitraum (Vorgabe 6 Monate) zu sehen waren, jedes nur einmal. So wächst der Vergleich mit der Zeit, ohne zusätzliche Abfragen. Angebote, die vor ihrem Ende verschwinden, weist Heuhaufen als vermutlich verkauft aus. Als dasselbe Produkt gelten Angebote mit gleicher eBay-Katalognummer, gleicher Artikelnummer im Titel (etwa `87 01 250` oder `576982`) oder gleichem Modell und ähnlichem Titel (etwa „1220E“, aber nicht „1260E + 1220E“), und zwar nur mit derselben Stückzahl: ein „2er Set“ wird nicht mit Einzelgeräten verglichen. Gibt es weniger als drei Vergleichsangebote oder liegen ihre Preise beim Titelvergleich weit auseinander, steht kein Ø da. Dafür braucht Heuhaufen pro Gesuch eine Abfrage am Tag und für Angebote mit Artikel- oder Katalognummer gezielte Abfragen, deren Zahl pro Tag du unter *Einstellungen → Durchschnittspreis* begrenzt. Die gesammelten Vergleichsangebote nutzen alle Konten gemeinsam; die Abfragen zählen bei dem Konto, dessen Gesuch sie braucht.
- **Kategorien:** Den Kategorienbaum von eBay lädt Heuhaufen einmal und speichert ihn im Datenordner, für alle Konten gemeinsam. Einmal pro Woche fragt es nach, ob eBay ihn geändert hat, und lädt ihn nur dann neu. Das Formular für Gesuche kommt so ohne Abfrage bei eBay aus; nur die Vorschläge zum Suchbegriff fragt es an (höchstens einmal am Tag je Suchbegriff). Kategorien laufen bei eBay über eine eigene Schnittstelle mit eigenem Tageslimit und zählen nicht bei den Abfragen für die Suche.
- **Artikelmerkmale:** eBay filtert danach nur innerhalb einer Kategorie, deshalb gehen Merkmale nur zusammen mit einer gewählten Kategorie. Merkmal und Wert müssen so geschrieben sein wie bei eBay unter „Artikelmerkmale“; die Vorschläge im Formular helfen dabei. Sie kosten je Kategorie eine Abfrage und gelten einen Tag. Die Suche selbst braucht mit Merkmalen keine zusätzlichen Abfragen. Ausnahme: eBay kennt Merkmale je Kategorie und übergeht in einer Oberkategorie wie „Herrenmode“ eines wie „Größe“ ohne Warnung (Hemden, Jeans und Socken haben verschiedene Größen; die Marke dagegen gilt überall). Das erkennt Heuhaufen (zwei kleine Abfragen je Kategorie und Merkmal, eine Woche gemerkt) und prüft solche Merkmale dann selbst: Die Merkmale jedes neuen Angebots holt es einmal (eine Abfrage je Angebot, höchstens 50 je Suchlauf, der Rest beim nächsten). Hat das Angebot das Merkmal, zählt sein Wert, sonst der Titel („Größe M“, „Gr. M“, „Size M“); sonst fällt es weg. Wer in einer passenden Unterkategorie sucht, etwa „Pullover & Strick“, braucht das nicht.
- **Knöpfe in der Benachrichtigung:** „1 Min vorher erinnern“ erscheint nur, wenn unter *Einstellungen → Standort und Suche* die **Adresse von Heuhaufen** eingetragen ist (das kann nur der Admin, sie gilt für alle Konten). Beim Tippen schickt das Handy eine Anfrage an diese Adresse, es muss sie also erreichen können.
- **Bilder:** Jedes Artikelbild lädt Heuhaufen nur einmal bei eBay und speichert es im Datenordner unter `cache/bilder`: für Listen und Kacheln klein (300 px, WebP), für Benachrichtigungen mittelgroß (500 px, JPEG), für die Galerie in großer Auflösung (WebP) beim ersten Öffnen. Das kostet keine API-Abfragen, die Bildadressen kommen schon mit der Suche. Bilder, die 14 Tage nicht angezeigt wurden, löscht es von selbst, und insgesamt belegt der Ordner höchstens etwa 500 MB. Ist unter *Einstellungen → Standort und Suche* die **Adresse von Heuhaufen** eingetragen, kommen auch die Bilder in den Benachrichtigungen aus diesem Cache. Das Handy muss diese Adresse dann erreichen können, sonst fehlt das Bild in der Benachrichtigung.
- **Auktionen mit Herz:** Das Herz oben in der Galerie gibt es nur bei Auktionen. Mit Herz bleibt die Auktion bei den Treffern, auch wenn das Gebot über dein Limit steigt. Die Benachrichtigung vor dem Ende kommt wie bei jeder Auktion zur eingestellten Zeit (Vorgabe 10 Minuten), mit ❤️ vorn und, falls nötig, dem Hinweis „Über deinem Limit“. Tippst du darin auf „1 Min vorher erinnern“, kommt 1 Minute vor Ende noch eine Nachricht, mit Herz auch dann, wenn der Preis über dem Limit liegt. Weil die Suche bei eBay nur Angebote bis zum Höchstpreis findet, holt Heuhaufen den Stand solcher Auktionen bei jedem Suchlauf einzeln (je eine Abfrage). Ohne Herz bleibt alles wie bisher: Über dem Limit meldet sich Heuhaufen nicht.
- **Wieder eingestellte Angebote:** Hast du ein Angebot ausgeblendet und der Verkäufer stellt es neu ein (bei eBay mit neuer Artikelnummer), blendet Heuhaufen die Neueinstellung im selben Gesuch 60 Tage lang von selbst aus. Erkannt wird sie am gleichen Titel und dazu am selben Hauptfoto oder am selben groben Standort mit denselben Versandkosten, nie an Verkäuferdaten. Sie steht unter „Ausgeblendet“ mit dem Hinweis „Wieder eingestellt“; holst du sie dort zurück, blendet Heuhaufen dieses Angebot auch künftig nicht mehr von selbst aus.
- **Langsame Leitung:** Heuhaufen schickt seine Seiten komprimiert, Vorschaubilder klein als WebP, und CSS und JavaScript bleiben im Browser gespeichert, bis sich etwas ändert. Wie lange Heuhaufen selbst für eine Seite braucht, zeigen die Entwicklertools des Browsers (Netzwerk → Timing, „app“); Anfragen über eine halbe Sekunde stehen im Protokoll des Containers.
- **Zugangsdaten und Backup:** Die Cert ID speichert Heuhaufen verschlüsselt in der Datenbank. Der Schlüssel liegt daneben im Datenordner in der Datei `geheim.key`. Sichere immer den ganzen Datenordner; ohne `geheim.key` musst du die Cert ID neu eintragen.
- **Datenschutz:** Heuhaufen speichert nur Artikelnummer, Titel, Artikelbilder, Zustand, Preise, Versandkosten, Standort-Land und Endzeit der gefundenen Angebote, für die Galerie außerdem Beschreibung, Artikelmerkmale und die Zahl der Gebote und Bieter (Artikelmerkmale zum Prüfen von Größe & Co. 30 Tage). Daten über Verkäufer oder Käufer werden nicht gespeichert. Beendete Angebote werden nach sieben Tagen gelöscht. Um Neueinstellungen ausgeblendeter Angebote zu erkennen, merkt sich Heuhaufen 60 Tage lang Prüfwerte (Hashes) von Titel, Bildnummer sowie grobem Standort mit Versandkosten, nicht die Angaben selbst. Von den Personen mit Konto speichert Heuhaufen nur Benutzername, E-Mail-Adresse, Passwort-Hash und die letzte Anmeldung; von Einladungs-Links nur einen Hash.

## Fremdsoftware

Die Bilder-Galerie nutzt [PhotoSwipe](https://photoswipe.com) von Dmytro Semenov (MIT-Lizenz). Es ist als Paket in `package.json` eingetragen und wird beim Bauen unverändert eingebunden: das Skript in `js/photoswipe-min.js`, die Stile in `css/app-min.css`.
