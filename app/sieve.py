"""Sperrliste per ManageSieve in das aktive Filterskript bei mailbox.org schreiben.

Es wird nur eine einzige Regel (Name siehe RULE) angelegt, ersetzt oder entfernt.
Alle anderen Regeln im Skript bleiben unverändert.
"""
import base64
import re
import socket
import ssl

RULE = "Alias-Sperrliste"
MARK = '"x-original-to"'  # daran ist die eigene Regel zu erkennen
DEFAULT_SCRIPT = "Open-Xchange"  # so heißt das Skript des mailbox.org-Webmailers


class SieveError(Exception):
    pass


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


class ManageSieve:
    def __init__(self, host, port, user, password, context=None):
        self.sock = socket.create_connection((host, port), timeout=20)
        try:
            self.file = self.sock.makefile("rb")
            caps = self._response()
            if not any(l and l[0].upper() == b"STARTTLS" for l in caps):
                raise SieveError("Server bietet keine Verschlüsselung an, Abbruch")
            self._command("STARTTLS")
            context = context or ssl.create_default_context()
            self.sock = context.wrap_socket(self.sock, server_hostname=host)
            self.file = self.sock.makefile("rb")
            self._response()
            token = base64.b64encode(f"\0{user}\0{password}".encode()).decode()
            try:
                self._command(f'AUTHENTICATE "PLAIN" "{token}"')
            except SieveError as e:
                raise SieveError(f"Anmeldung abgelehnt ({e})") from None
        except BaseException:
            self.sock.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self._command("LOGOUT")
        except (OSError, SieveError):
            pass
        self.sock.close()

    def _line(self):
        """Eine Antwortzeile: (beginnt mit bloßem Wort statt String?, Tokens als bytes)."""
        tokens, bare = [], None
        while True:
            raw = self.file.readline()
            if not raw.endswith(b"\n"):
                raise SieveError("Verbindung vom Server beendet")
            if bare is None:
                bare = raw[:1] not in (b'"', b"{")
            literal = re.search(rb"\{(\d+)\+?\}\r?\n$", raw)
            text = raw[: literal.start()] if literal else raw.rstrip(b"\r\n")
            for m in re.finditer(rb'"((?:[^"\\]|\\.)*)"|([^\s"]+)', text):
                if m.group(1) is not None:
                    tokens.append(re.sub(rb"\\(.)", rb"\1", m.group(1)))
                else:
                    tokens.append(m.group(2))
            if not literal:
                return bare, tokens
            size = int(literal.group(1))
            data = self.file.read(size)
            if len(data) != size:
                raise SieveError("Verbindung vom Server beendet")
            tokens.append(data)

    def _response(self):
        lines = []
        while True:
            bare, line = self._line()
            word = line[0].upper() if bare and line else b""
            if word == b"OK":
                return lines
            if word in (b"NO", b"BYE"):
                raise SieveError(b" ".join(line[1:]).decode("utf-8", "replace") or "ohne Begründung")
            lines.append(line)

    def _command(self, text, literal=None):
        data = text.encode()
        if literal is not None:
            data += b" {%d+}\r\n" % len(literal) + literal
        self.sock.sendall(data + b"\r\n")
        return self._response()

    def active(self):
        for line in self._command("LISTSCRIPTS"):
            if len(line) > 1 and line[-1].upper() == b"ACTIVE":
                return line[0].decode()
        return None

    def names(self):
        return [l[0].decode() for l in self._command("LISTSCRIPTS") if l]

    def get(self, name):
        return self._command(f"GETSCRIPT {quote(name)}")[0][0].decode()

    def put(self, name, script):
        self._command(f"PUTSCRIPT {quote(name)}", script.encode())

    def activate(self, name):
        self._command(f"SETACTIVE {quote(name)}")


def build_rule(addresses, folder="", uid=0):
    lst = ", ".join(quote(a) for a in sorted(addresses))
    # An/Cc zählt nur, wenn der Server die echte Zustelladresse nicht mitliefert
    action = f"fileinto {quote(folder)};" if folder else "discard;"
    return (
        f"## Flag: |UniqueId:{uid}|Rulename: {RULE}\n"
        f'if anyof (header :is ["x-original-to", "delivered-to"] [{lst}],\n'
        f'          allof (not exists "x-original-to", address :is ["to", "cc"] [{lst}]))\n'
        "{\n"
        f"    {action}\n"
        "    stop;\n"
        "}\n"
    )


def _skip(script, i):
    """Leerraum und Kommentare ab i überspringen."""
    return re.compile(r"(?:\s+|#[^\n]*|/\*.*?\*/)*", re.S).match(script, i).end()


def _strip_one(script, m):
    """Die eigene Regel mit Kopfzeile m entfernen, ohne je eine fremde Regel anzutasten."""
    following = re.compile(r"^## Flag:", re.M).search(script, m.end())
    limit = following.start() if following else len(script)
    if _skip(script, m.end()) >= limit:  # Regel ist auskommentiert oder leer
        return script[: m.start()] + script[limit:]
    # Auskommentiert, und darunter steht etwas Fremdes ohne eigene Kopfzeile
    off = re.compile(r"(?:#[^\n]*\n)+").match(script, m.end())
    if off and MARK in off.group().lower():
        return script[: m.start()] + script[off.end() :]
    start = _skip(script, m.end())
    depth = 0
    for t in re.compile(r'"(?:[^"\\]|\\.)*"|#[^\n]*|/\*.*?\*/|[{}]', re.S).finditer(script, start, limit):
        if t.group() == "{":
            depth += 1
        elif t.group() == "}":
            depth -= 1
            if depth == 0:
                rule = script[start : t.end()].lower()
                if not re.match(r"if\b", rule) or MARK not in rule:
                    break
                return script[: m.start()] + script[t.end() :].lstrip("\r\n")
    raise SieveError(f"Die Regel „{RULE}“ im Filterskript wurde verändert. Bitte im Webmailer löschen, dann erneut übertragen")


def _strip_rule(script):
    """Alle eigenen Regeln entfernen. Gibt (Skript, alte UniqueId oder None) zurück."""
    uid = None
    while m := re.search(rf"^## Flag:[^\n]*Rulename: {re.escape(RULE)}[ \t]*(?:\r?\n|$)", script, re.M):
        found = re.search(r"UniqueId:(\d+)", m.group())
        if uid is None and found:
            uid = int(found.group(1))
        script = _strip_one(script, m)
    return script, uid


def blocked_in(script):
    """Adressen, die eine wirksame eigene Regel im Skript gerade sperrt."""
    found = set()
    for m in re.finditer(rf"^## Flag:[^\n]*Rulename: {re.escape(RULE)}[^\n]*\n((?:(?!^## Flag:).*\n?)*)", script, re.M):
        code = re.sub(r"^[ \t]*#[^\n]*", "", m.group(1), flags=re.M).split("}")[0]
        if MARK in code.lower():
            found.update(a.lower() for a in re.findall(r'"([^"@\s\\]+@[^"@\s\\]+)"', code))
    return found


def _requires(script):
    """Ende der require-Zeilen am Anfang und was sie laden."""
    pos = 0
    required = set()
    while True:
        i = _skip(script, pos)
        m = re.compile(r'require\s*(\[[^\]]*\]|"[^"]*")\s*;[ \t]*(?:\r?\n)?', re.I).match(script, i)
        if not m:
            break
        required.update(re.findall(r'"([^"]*)"', m.group(1)))
        pos = m.end()
    return pos, required


def merge(script, addresses, folder=""):
    """Skript mit aktueller Sperrliste. Die Regel steht direkt nach den require-Zeilen."""
    script, uid = _strip_rule(script)
    if not addresses:
        return script
    if uid is None:
        uid = max(map(int, re.findall(r"UniqueId:(\d+)", script)), default=-1) + 1
    pos, required = _requires(script)
    head, tail = script[:pos], script[pos:]
    if head and not head.endswith("\n"):
        head += "\n"
    if folder and "fileinto" not in required:
        head += 'require ["fileinto"];\n'
    return head + "\n" + build_rule(addresses, folder, uid) + "\n" + tail.lstrip("\r\n")


def _lf(text):
    return text.replace("\r\n", "\n")


def sync(cfg, choose, backup):
    """Sperrliste übertragen und Ergebnis zurücklesen.

    choose(vorhanden) bekommt die bisher beim Anbieter gesperrten Adressen und gibt die neuen zurück.
    backup(text) sichert das alte Skript.
    """
    with ManageSieve(cfg["host"], cfg["port"], cfg["user"], cfg["password"], cfg.get("context")) as ms:
        name = ms.active()
        active = name is not None
        if active:
            old = ms.get(name)
        else:
            name, old, names = DEFAULT_SCRIPT, "", ms.names()
            if names == [DEFAULT_SCRIPT]:
                old = ms.get(name)  # Rest einer abgebrochenen ersten Übertragung?
            rest = _strip_rule(old)[0]
            if names and (names != [DEFAULT_SCRIPT] or _skip(rest, _requires(rest)[0]) < len(rest)):
                raise SieveError("Es gibt Filterskripte, aber keines ist aktiv. Bitte erst im Webmailer prüfen")
        addresses = choose(blocked_in(old))
        if not active and not addresses:
            return
        new = merge(old, addresses, cfg.get("folder", ""))
        if active and _lf(new) == _lf(old):
            return
        if old:
            backup(old)
        ms.put(name, new)
        ms.activate(name)
        if _lf(ms.get(name)).strip() != _lf(new).strip():
            raise SieveError("Server hat das Skript anders gespeichert als gesendet")
