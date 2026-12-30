"""MailBaffle: kleine Web-App ohne Fremdpakete (nur Python-Standardbibliothek)."""
import base64
import csv
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import sieve

HERE = Path(__file__).parent
DATA = Path(os.environ.get("DATA_DIR", "/data"))
DOMAIN = os.environ.get("ALIAS_DOMAIN", "").strip().lower()
PASSWORD = os.environ.get("APP_PASSWORD", "")
SIEVE = {
    "host": os.environ.get("SIEVE_HOST") or "imap.mailbox.org",
    "port": int(os.environ.get("SIEVE_PORT", "4190")),
    "user": os.environ.get("SIEVE_USER", ""),
    "password": os.environ.get("SIEVE_PASSWORD", ""),
    "folder": os.environ.get("BLOCK_FOLDER", ""),
}
SIEVE_ON = bool(SIEVE["user"] and SIEVE["password"])
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # ohne i, l, o, 0, 1, wie in index.html
SHORTCUT = "/api/shortcut"  # für den Kurzbefehl auf dem iPhone
KEYS = {"bitwarden": "apikey_hash", "shortcut": "shortcut_hash"}  # Zugänge, die nur Aliasse anlegen dürfen
BITWARDEN = "/api/alias/random/new"  # Schnittstelle von SimpleLogin, die Bitwarden aufruft
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/icon.png": ("icon.png", "image/png"),
    **{f"/{p.name}": (p.name, "font/woff2") for p in HERE.glob("*.woff2")},
    "/manifest.json": ("manifest.json", "application/manifest+json"),
}
HOSTS = {h.strip().lower() for h in os.environ.get("APP_HOST", "").split(",") if h.strip()}
# Diese Adressen lassen sich weder anlegen noch sperren
PROTECTED = {a.strip().lower() for a in os.environ.get("PROTECTED", "").split(",") if a.strip()}
PROTECTED |= {f"{n}@{DOMAIN}" for n in ("postmaster", "abuse", "hostmaster", "webmaster")} | {SIEVE["user"].lower()}
SESSION_DAYS = 90
KEY_PER_HOUR = 20  # neue Aliasse über Bitwarden und Kurzbefehl zusammen
KEY_LOCK = threading.Lock()
MAX_DAYS = 366
TICK = 300  # Sekunden zwischen zwei Prüfungen auf abgelaufene Aliasse
PUSH_LOCK = threading.Lock()  # nur eine Übertragung zu mailbox.org gleichzeitig
RETRY = threading.Event()  # letzte Übertragung scheiterte am Netz


class Problem(Exception):
    def __init__(self, text, status=400):
        super().__init__(text)
        self.status = status


class Throttle:
    """Bremst das Raten von Passwörtern: je Gerät 5 und insgesamt 50 Fehlversuche in 15 Minuten.

    Angemeldete Geräte sind davon nie betroffen.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.fails = []  # (Zeitpunkt, Gerät)

    def check(self, client):
        with self.lock:
            self.fails = [f for f in self.fails if f[0] > time.monotonic() - 900]
            if len(self.fails) >= 50 or sum(f[1] == client for f in self.fails) >= 5:
                raise Problem("Zu viele Fehlversuche. Bitte in 15 Minuten noch einmal versuchen", 429)
            # Zählt sofort, damit parallele Versuche die Grenze nicht umgehen
            self.fails.append((time.monotonic(), client))

    def success(self, client):
        with self.lock:
            self.fails = [f for f in self.fails if f[1] != client]


THROTTLE = Throttle()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def db(name="mailbaffle.db"):
    con = sqlite3.connect(DATA / name, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    return con


def alias_count(path):
    if not path.exists():
        return 0
    # Exklusiv öffnen: Nach einem Absturz spielt SQLite dabei sein Journal ein, das am Dateinamen hängt
    con = db(path.name)
    con.execute("BEGIN EXCLUSIVE")
    try:
        return con.execute("SELECT COUNT(*) FROM alias").fetchone()[0]
    except sqlite3.OperationalError:  # leere Datei ohne Tabellen
        return 0
    finally:
        con.execute("COMMIT")
        con.close()


def rename_db():
    """Bis Dezember 2026 hieß die Datenbank aliase.db. Die alte Fassung muss vorher gestoppt sein."""
    old, new = DATA / "aliase.db", DATA / "mailbaffle.db"
    if not old.exists():
        return
    count = alias_count(old)
    if new.exists():
        if not count:
            return
        if alias_count(new):
            raise SystemExit("Im Ordner data liegen aliase.db und mailbaffle.db, beide mit Aliassen. "
                             "Bitte die Datei, die nicht mehr gelten soll, woanders hinlegen und neu starten")
        new.rename(DATA / "mailbaffle-leer.db")
    old.rename(new)
    print("Datenbank umbenannt: aliase.db heißt jetzt mailbaffle.db", flush=True)


def init():
    DATA.mkdir(parents=True, exist_ok=True)
    rename_db()
    con = db()
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS alias (
            id INTEGER PRIMARY KEY,
            address TEXT NOT NULL UNIQUE,
            provider TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            blocked INTEGER NOT NULL DEFAULT 0,
            created TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS session (token TEXT PRIMARY KEY, expires REAL NOT NULL);
        INSERT OR IGNORE INTO meta VALUES
            ('synced', 'manuell'), ('error', ''), ('apikey_hash', ''), ('shortcut_hash', ''), ('password', '');
        INSERT OR IGNORE INTO meta SELECT 'adopted', CAST(EXISTS (SELECT 1 FROM alias) AS TEXT);
        DELETE FROM meta WHERE key = 'apikey';
        """
    )
    con.execute("INSERT OR IGNORE INTO meta VALUES ('secret', ?)", (secrets.token_hex(32),))
    columns = {c["name"] for c in con.execute("PRAGMA table_info(alias)")}
    if "bitwarden" not in columns:
        # Über Bitwarden oder Kurzbefehl angelegt: Name der Webseite, sonst NULL
        con.execute("ALTER TABLE alias ADD COLUMN bitwarden TEXT")
    if "own" not in columns:
        # 1 = selbst gewählter Name, könnte also eine echte Adresse sein. Vor dem Sperren wird nachgefragt
        con.execute("ALTER TABLE alias ADD COLUMN own INTEGER NOT NULL DEFAULT 1")
        for r in con.execute("SELECT id, address, provider FROM alias").fetchall():
            if re.fullmatch(rf"{re.escape(slug(r['provider']))}\.[{ALPHABET}]{{4}}@{re.escape(DOMAIN)}", r["address"]):
                con.execute("UPDATE alias SET own = 0 WHERE id = ?", (r["id"],))
    if "expires" not in columns:
        # Alias auf Zeit: ab dann automatisch gesperrt, sonst NULL
        con.execute("ALTER TABLE alias ADD COLUMN expires TEXT")
    if "source" not in columns:
        # Worüber angelegt, leer = unbekannt. Früher stand das nur in der Notiz
        con.execute("ALTER TABLE alias ADD COLUMN source TEXT NOT NULL DEFAULT ''")
        con.execute("UPDATE alias SET source = substr(note, 6) WHERE bitwarden IS NOT NULL AND note IN ('Über Bitwarden', 'Über iPhone')")
    # Neu geschützte Adressen entsperren
    for address in PROTECTED:
        con.execute("UPDATE alias SET expires = NULL WHERE address = ?", (address,))
        if con.execute("UPDATE alias SET blocked = 0 WHERE address = ? AND blocked = 1", (address,)).rowcount:
            set_meta(con, "synced", "")
    # Bis Dezember 2026 hießen die Cookies „alias“. Anmeldungen von damals einmalig beenden, abmelden könnte sie niemand mehr
    if con.execute("INSERT OR IGNORE INTO meta VALUES ('cookies', 'mailbaffle')").rowcount:
        con.execute("DELETE FROM session")
    # Neues Passwort im Stack: alle Geräte abmelden
    check = hashlib.scrypt(PASSWORD.encode(), salt=meta(con, "secret").encode(), n=2**14, r=8, p=1).hex()
    if meta(con, "password") != check:
        con.execute("DELETE FROM session")
        set_meta(con, "password", check)
    con.close()


def meta(con, key):
    return con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()[0]


def set_meta(con, key, value):
    con.execute("UPDATE meta SET value = ? WHERE key = ?", (value, key))


def allowed_host(header):
    """Nur eigene Namen: verhindert, dass eine fremde Domain auf diesen Server umgebogen wird (DNS-Rebinding)."""
    host = (urlsplit("//" + header).hostname or "").rstrip(".")
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return bool(host) and ("." not in host or host.endswith((".local", "." + DOMAIN)) or host in HOSTS | {DOMAIN})


def field(body, key, limit):
    value = body.get(key, "")
    if not isinstance(value, str):
        raise Problem("Ungültige Eingabe")
    value = " ".join(value.split())
    if len(value) > limit:
        raise Problem(f"Text zu lang (höchstens {limit} Zeichen)")
    return value


def stamp(**offset):
    return (datetime.now() + timedelta(**offset)).isoformat(timespec="seconds")


def expiry(body):
    """Ablaufzeitpunkt aus der Zahl der Tage, 0 oder nichts heißt unbegrenzt."""
    days = body.get("days") or 0
    if type(days) is not int or not 0 <= days <= MAX_DAYS:
        raise Problem("Ungültige Laufzeit")
    return stamp(days=days) if days else None


def create(con, body, bitwarden=None, source="App"):
    provider, note = field(body, "provider", 80), field(body, "note", 500)
    if not provider:
        raise Problem("Bitte einen Anbieter eingeben")
    local, _, domain = field(body, "address", 200).lower().partition("@")
    if domain != DOMAIN or len(local) > 64 or not re.fullmatch(r"[a-z0-9_+-]+(\.[a-z0-9_+-]+)*", local):
        raise Problem(f"Das ist keine gültige Adresse auf {DOMAIN}")
    if f"{local}@{DOMAIN}" in PROTECTED:
        raise Problem("Diese Adresse ist geschützt und kann kein Alias sein")
    try:
        con.execute(
            "INSERT INTO alias (address, provider, note, bitwarden, own, expires, created, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (f"{local}@{DOMAIN}", provider, note, bitwarden, int(body.get("own") is not False), expiry(body), stamp(), source),
        )
    except sqlite3.IntegrityError:
        raise Problem("Diese Adresse gibt es schon", 409) from None


def slug(text):
    text = text.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text)[:40].strip("-")


def site_name(website):
    """Anbietername aus einer Webadresse, wie siteName in index.html."""
    try:
        host = urlsplit(website if "//" in website else "//" + website).hostname or ""
    except ValueError:
        return ""
    if re.fullmatch(r"[\d.]+|.*:.*", host):
        return host  # IP-Adresse
    parts = host.split(".")
    if len(parts) > 1:
        parts.pop()
    if len(parts) > 1 and parts[-1] in ("co", "com", "org", "net", "ac", "gov", "or", "gv", "edu", "ne", "go"):
        parts.pop()
    return parts[-1][:80].capitalize()


def create_by_key(con, website, source):
    provider, website = site_name(website), website[:300].lower()
    if not slug(provider):
        provider, website = source, ""

    if website:
        # Für dieselbe Webseite mehrmals auf „Neu generieren“ geklickt: keine ungenutzten Aliasse sammeln
        row = con.execute("SELECT address FROM alias WHERE bitwarden = ? AND blocked = 0 AND created > ? ORDER BY id DESC",
                          (website, stamp(minutes=-10))).fetchone()
        if row:
            return row["address"]
    count = con.execute("SELECT COUNT(*) FROM alias WHERE bitwarden IS NOT NULL AND created > ?", (stamp(hours=-1),))
    if count.fetchone()[0] >= KEY_PER_HOUR:
        raise Problem(f"Höchstens {KEY_PER_HOUR} neue Aliasse pro Stunde", 429)
    while True:
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(4))
        body = {"provider": provider, "note": f"Über {source}", "own": False, "address": f"{slug(provider)}.{suffix}@{DOMAIN}"}
        try:
            create(con, body, website, source)
            return body["address"]
        except Problem as e:
            if e.status != 409:
                raise


def backup(script):
    folder = DATA / "filter-sicherungen"
    folder.mkdir(exist_ok=True)
    (folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}.sieve").write_text(script)
    for old in sorted(folder.glob("*.sieve"))[:-50]:
        old.unlink()


def target():
    """Wohin und wie übertragen wird. Der Wert steht nach Erfolg in meta.synced.

    Leeres synced heißt: Übertragung steht aus. "manuell" heißt: von Hand erledigt.
    """
    return json.dumps([SIEVE["host"], SIEVE["user"], SIEVE["folder"]])


def expire(con):
    """Abgelaufene Aliasse sperren."""
    due = "blocked = 0 AND expires <= ?"
    if con.execute(f"SELECT 1 FROM alias WHERE {due}", (stamp(),)).fetchone():
        change_blocked(con, f"UPDATE alias SET blocked = 1 WHERE {due}", (stamp(),))
        return True
    return False


def tick():
    con = db()
    try:
        # Bei Netzausfall später noch einmal. Bei falschem Passwort nicht, sonst sperrt mailbox.org womöglich den Zugang
        if not expire(con) and RETRY.is_set() and meta(con, "synced") == "":
            push(con)
    finally:
        con.close()


def background():
    try:
        if SIEVE_ON:
            push_on_start()
    except Exception as e:
        print("Fehler beim Start:", repr(e), flush=True)
    while True:
        try:
            tick()
        except Exception as e:
            print("Fehler im Hintergrund:", repr(e), flush=True)
        time.sleep(TICK)


def push_on_start():
    con = db()
    if meta(con, "synced") != target() or meta(con, "adopted") == "0":
        push(con)
    con.close()


def blocked(con):
    return [r[0] for r in con.execute("SELECT address FROM alias WHERE blocked = 1 ORDER BY address")]


def manual_rule(con):
    return sieve.merge("", blocked(con), SIEVE["folder"]).strip()


def done(con, body):
    """Regel von Hand eingetragen. Gilt nur, wenn die Seite den aktuellen Stand gezeigt hat."""
    con.execute("BEGIN IMMEDIATE")
    current = body.get("rule") == manual_rule(con)
    if current:
        set_meta(con, "synced", "manuell")
    con.execute("COMMIT")
    if not current:
        raise Problem("Die Sperrliste hat sich inzwischen geändert. Bitte die neue Regel eintragen", 409)


def push(con):
    """Sperrliste zu mailbox.org übertragen. Fehler landen sichtbar in der Oberfläche."""
    with PUSH_LOCK:
        set_meta(con, "synced", "")
        if not SIEVE_ON:
            # Die Regel wird von Hand gepflegt, maßgeblich ist ab jetzt diese Datenbank
            set_meta(con, "adopted", "1")
            return
        sent = None

        def choose(existing):
            nonlocal sent
            if meta(con, "adopted") == "0":
                # Neue oder leere Datenbank: Sperren übernehmen, die es bei mailbox.org schon gibt
                now = stamp()
                for address in sorted(existing):
                    if address.endswith("@" + DOMAIN) and address not in PROTECTED:
                        con.execute(
                            "INSERT OR IGNORE INTO alias (address, provider, note, blocked, created) VALUES (?, ?, ?, 1, ?)",
                            (address, address.split("@")[0].split(".")[0].capitalize(), "Aus der Sperrliste übernommen", now))
                set_meta(con, "adopted", "1")
            sent = blocked(con)
            return sent

        try:
            sieve.sync(SIEVE, choose, backup)
        except Exception as e:
            print("Übertragung fehlgeschlagen:", repr(e), flush=True)
            RETRY.set() if isinstance(e, OSError) else RETRY.clear()
            set_meta(con, "error", str(e) or type(e).__name__)
        else:
            RETRY.clear()
            con.execute("BEGIN IMMEDIATE")
            # Kam inzwischen eine weitere Sperre dazu, bleibt die Übertragung offen. Die nächste wartet schon
            if blocked(con) == sent:
                set_meta(con, "synced", target())
            set_meta(con, "error", "")
            con.execute("COMMIT")


def state(con):
    rows = [dict(r) for r in con.execute("SELECT * FROM alias ORDER BY id DESC")]
    return {
        "domain": DOMAIN,
        "aliases": rows,
        "keys": {name: meta(con, key) != "" for name, key in KEYS.items()},
        "sync": {
            "enabled": SIEVE_ON,
            "pending": meta(con, "synced") == "",
            "error": meta(con, "error"),
            "folder": SIEVE["folder"],
            "rule": "" if SIEVE_ON else manual_rule(con),
        },
    }


def find(con, body):
    # Nicht über die id: SQLite vergibt die eines gelöschten Eintrags neu
    row = con.execute("SELECT * FROM alias WHERE address = ?", (field(body, "address", 200),)).fetchone()
    if not row:
        raise Problem("Eintrag nicht gefunden", 404)
    return row


def change_blocked(con, sql, values):
    """Sperrliste ändern. Änderung und Vermerk „noch nicht übertragen“ gelten nur zusammen."""
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(sql, values)
        set_meta(con, "synced", "")
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    push(con)


def change(con, body):
    row = find(con, body)
    if "note" in body:
        con.execute("UPDATE alias SET note = ? WHERE id = ?", (field(body, "note", 500), row["id"]))
    if "days" in body:
        if row["address"] in PROTECTED:
            raise Problem("Diese Adresse ist geschützt und kann nicht ablaufen")
        con.execute("UPDATE alias SET expires = ? WHERE id = ?", (expiry(body), row["id"]))
    if "blocked" in body and bool(body["blocked"]) != bool(row["blocked"]):
        if body["blocked"] and row["address"] in PROTECTED:
            raise Problem("Diese Adresse ist geschützt und lässt sich nicht sperren")
        # Beim Entsperren gilt ein schon verstrichener Ablauf nicht mehr, sonst wäre der Alias gleich wieder gesperrt
        change_blocked(con, "UPDATE alias SET blocked = ?, expires = CASE WHEN expires > ? THEN expires END WHERE id = ?"
                       if not body["blocked"] else "UPDATE alias SET blocked = ? WHERE id = ?",
                       (0, stamp(), row["id"]) if not body["blocked"] else (1, row["id"]))


def delete(con, body):
    row = find(con, body)
    if row["blocked"]:
        change_blocked(con, "DELETE FROM alias WHERE id = ?", (row["id"],))
    else:
        con.execute("DELETE FROM alias WHERE id = ?", (row["id"],))


def export(con):
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Adresse", "Anbieter", "Notiz", "Status", "Angelegt", "Läuft ab"])
    for r in con.execute("SELECT * FROM alias ORDER BY id"):
        cells = [r["address"], r["provider"], r["note"], "gesperrt" if r["blocked"] else "aktiv", r["created"], r["expires"] or ""]
        w.writerow(["'" + c if c.startswith(("=", "+", "-", "@")) else c for c in cells])  # keine Formeln in Excel
    return ("\ufeff" + out.getvalue()).encode()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def version_string(self):
        return "MailBaffle"  # ohne Python-Version

    def parse_request(self):
        if not super().parse_request():
            return False
        try:
            ok = allowed_host(self.headers.get("Host", ""))
        except ValueError:
            ok = False
        if not ok:
            self.send(421, {"error": "Unbekannter Servername. Bitte APP_HOST im Stack setzen"})
        return ok

    def sessions(self, con):
        """Prüfsummen aller gültigen Anmeldungen. Es können zwei sein: über HTTP und über HTTPS."""
        found = []
        # Von Hand zerlegt: SimpleCookie verwirft alles, sobald ein fremdes Cookie ungewöhnlich ist
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name in ("mailbaffle", "__Host-mailbaffle"):
                token = digest(value)
                if con.execute("SELECT 1 FROM session WHERE token = ? AND expires > ?", (token, time.time())).fetchone():
                    found.append(token)
        return found

    def login(self, con, body):
        # Der letzte Eintrag stammt vom Reverse Proxy, davor kann alles Mögliche stehen
        client = self.client_address[0] + "|" + self.headers.get("X-Forwarded-For", "").split(",")[-1].strip()[:60]
        THROTTLE.check(client)
        if not hmac.compare_digest(str(body.get("password")).encode(), PASSWORD.encode()):
            print("Falsches Passwort von", repr(client), flush=True)
            raise Problem("Passwort stimmt nicht", 401)
        THROTTLE.success(client)
        token = secrets.token_urlsafe(32)
        con.execute("DELETE FROM session WHERE expires <= ?", (time.time(),))
        con.execute("INSERT INTO session VALUES (?, ?)", (digest(token), time.time() + SESSION_DAYS * 86400))
        name, secure = ("__Host-mailbaffle", "; Secure") if body.get("https") is True else ("mailbaffle", "")
        cookie = f"{name}={token}; Path=/; Max-Age={SESSION_DAYS * 86400}; HttpOnly; SameSite=Strict{secure}"
        self.send(200, {"ok": True}, extra=[("Set-Cookie", cookie)])

    def send(self, status, body, ctype="application/json", extra=(), cache="no-store"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in STATIC:
            name, ctype = STATIC[path]
            cache = "max-age=2592000" if ctype == "font/woff2" else "no-store"
            data, extra = (HERE / name).read_bytes(), []
            if path == "/":
                data = data.replace(b"\r\n", b"\n")  # so rechnet auch der Browser die Prüfsumme
                script = re.search(rb"<script>(.*?)</script>", data, re.S).group(1)
                code = base64.b64encode(hashlib.sha256(script).digest()).decode()
                extra = [("Content-Security-Policy", f"default-src 'none'; script-src 'sha256-{code}'; "
                          "style-src 'unsafe-inline'; img-src 'self'; font-src 'self'; connect-src 'self'; "
                          "manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")]
            return self.send(200, data, ctype, extra, cache)
        con = db()
        try:
            if path not in ("/api/state", "/export.csv"):
                return self.send(404, {"error": "Nicht gefunden"})
            if not self.sessions(con):
                return self.send(401, {"error": "Bitte anmelden"})
            if path == "/api/state":
                return self.send(200, state(con))
            self.send(200, export(con), "text/csv; charset=utf-8",
                      [("Content-Disposition", 'attachment; filename="aliasse.csv"')])
        finally:
            con.close()

    def raw_body(self):
        size = self.headers.get("Content-Length", "0")
        return self.rfile.read(min(int(size), 20000) if size.isdecimal() else 0)

    def check_key(self, con, name):
        known = meta(con, KEYS[name])
        if not known or not hmac.compare_digest(digest(self.headers.get("Authentication", "")), known):
            raise Problem("Der API-Schlüssel stimmt nicht", 401)

    def bitwarden(self, con):
        """Ohne CORS-Freigabe: Erweiterung und Apps brauchen keine, fremde Webseiten sollen nichts lesen können."""
        self.raw_body()  # sonst kann die Antwort verloren gehen
        self.check_key(con, "bitwarden")
        website = parse_qs(urlsplit(self.path).query).get("hostname", [""])[0]
        with KEY_LOCK:
            address = create_by_key(con, website, "Bitwarden")
        self.send(201, {"alias": address})

    def shortcut(self, con):
        """Kurzbefehl auf dem iPhone. Antwortet mit reinem Text, damit er ohne Umwege in die Zwischenablage kann."""
        try:
            data = self.raw_body()
            self.check_key(con, "shortcut")
            try:
                shared = str(json.loads(data)["url"])
            except (ValueError, KeyError, TypeError, RecursionError):
                shared = ""
            link = re.search(r"https?://\S+", shared, re.I)
            try:
                website = urlsplit(link.group()).hostname or "" if link else ""
            except ValueError:
                website = ""
            with KEY_LOCK:
                status, text = 201, create_by_key(con, website, "iPhone")
        except Problem as e:
            status, text = e.status, f"Fehler: {e}"
        self.send(status, text.encode(), "text/plain; charset=utf-8")

    def do_POST(self):
        con = db()
        try:
            if urlsplit(self.path).path == BITWARDEN:
                return self.bitwarden(con)
            if self.path == SHORTCUT:
                return self.shortcut(con)
            # Eigener Header: fremde Webseiten können so keine Änderungen auslösen
            # X-Alias: Übergang für Seiten, die vor dem Umbenennen im Dezember 2026 geladen wurden
            if "1" not in (self.headers.get("X-MailBaffle"), self.headers.get("X-Alias")):
                raise Problem("Anfrage abgelehnt", 403)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 20000:
                    raise ValueError
                body = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
                json.dumps(body, ensure_ascii=False).encode()  # halbe Unicode-Zeichen ablehnen
            except ValueError:
                raise Problem("Ungültige Anfrage") from None
            if self.path == "/api/login":
                return self.login(con, body)
            sessions = self.sessions(con)
            if not sessions:
                raise Problem("Bitte anmelden", 401)
            if self.path in ("/api/key", "/api/keyoff") and body.get("name") not in list(KEYS):
                raise Problem("Ungültige Anfrage")
            if self.path == "/api/key":
                # Gespeichert wird nur die Prüfsumme, der Schlüssel selbst ist nur dieses eine Mal zu sehen
                key = secrets.token_urlsafe(32)
                set_meta(con, KEYS[body["name"]], digest(key))
                return self.send(200, state(con) | {"key": key})
            if self.path == "/api/logout":
                con.executemany("DELETE FROM session WHERE token = ?", [(t,) for t in sessions])
                return self.send(200, {"ok": True}, extra=[
                    ("Set-Cookie", f"{name}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict{secure}")
                    for name, secure in (("mailbaffle", ""), ("__Host-mailbaffle", "; Secure"))])
            if self.path == "/api/create":
                create(con, body)
            elif self.path == "/api/change":
                change(con, body)
            elif self.path == "/api/delete":
                delete(con, body)
            elif self.path == "/api/sync":
                push(con)
            elif self.path == "/api/done" and not SIEVE_ON:
                done(con, body)
            elif self.path == "/api/keyoff":
                set_meta(con, KEYS[body["name"]], "")
            else:
                raise Problem("Nicht gefunden", 404)
            self.send(200, state(con))
        except Problem as e:
            self.send(e.status, {"error": str(e)})
        except sqlite3.Error as e:
            print("Datenbankfehler:", repr(e), flush=True)
            self.send(500, {"error": "Die Datenbank ist gerade nicht erreichbar. Bitte die Seite neu laden und prüfen"})
        finally:
            con.close()

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    """Höchstens 40 Verbindungen gleichzeitig, jede höchstens 90 Sekunden."""

    slots = threading.BoundedSemaphore(40)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        def cut():
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(90, cut)
        timer.daemon = True
        timer.start()
        try:
            super().process_request_thread(request, client_address)
        finally:
            timer.cancel()
            self.slots.release()


if __name__ == "__main__":
    if not PASSWORD or PASSWORD.startswith("<"):
        raise SystemExit("Bitte APP_PASSWORD im Stack auf ein eigenes Passwort setzen")
    if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z0-9-]+", DOMAIN):
        raise SystemExit("Bitte ALIAS_DOMAIN im Stack auf die eigene Domain setzen, z. B. example.com")
    if any("<" in a for a in PROTECTED):
        raise SystemExit("Bitte PROTECTED im Stack auf die eigene Adresse setzen oder leer lassen")
    os.umask(0o077)  # Datenbank und Sicherungen nur für den Container lesbar
    init()
    for path in [*DATA.glob("*.db*"), *DATA.glob("filter-sicherungen/*.sieve")]:  # aus älteren Fassungen
        try:
            path.chmod(0o600)
        except OSError as e:  # manche Freigaben erlauben das nicht
            print("Dateirechte nicht geändert:", e, flush=True)
    port = int(os.environ.get("PORT", "8080"))
    print(f"MailBaffle für {DOMAIN} auf Port {port}, "
          f"Sperren beim Mailanbieter: {'an' if SIEVE_ON else 'aus'}", flush=True)
    threading.Thread(target=background, daemon=True).start()
    Server(("", port), Handler).serve_forever()
