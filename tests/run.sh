#!/bin/bash
# Alle Tests gegen einen lokalen Mailserver und im echten Browser. Berührt weder mailbox.org noch einen echten Server.
# Braucht: root, dovecot-managesieved (2.3), Benutzer vmail, openssl, node mit playwright, Google Chrome und Chromium.
export ALIAS_DOMAIN=example.com TESTS=$(cd "$(dirname "$0")" && pwd); export MAILBAFFLE_APP=$TESTS/../app
W=/tmp/mailbaffle-test; PW=${PLAYWRIGHT:-$(readlink -f "$(npm root -g)/playwright")}
rm -rf $W; mkdir -p $W/vm; chown vmail $W/vm
openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout $W/k.pem -out $W/c.pem 2>/dev/null
cp "$TESTS/dovecot.conf" $W/d.conf
dovecot -c $W/d.conf || exit 1
trap 'dovecot -c $W/d.conf stop; kill $(jobs -p) 2>/dev/null' EXIT
frisch() { rm -rf $W/vm/sieve $W/vm/.dovecot*; }
app() { # Port, weitere Umgebung
  local port=$1; shift
  (cd "$MAILBAFFLE_APP" && exec env DATA_DIR=$W/daten-$port APP_PASSWORD="test pw" PORT=$port "$@" python3 -B app.py) >$W/app-$port.log 2>&1 &
}
py() { timeout 60 python3 -u -B "$TESTS/$1.py" "${@:2}" >$W/$1${2:+-$2}.log 2>&1 || echo "FEHLER Abbruch" >>$W/$1${2:+-$2}.log; }
js() { timeout 60 node "$TESTS/browser/$1.js" "${@:2}" >$W/browser-$1.log 2>&1 || echo "FEHLER Abbruch" >>$W/browser-$1.log; }

# Browser ohne Mailserver laufen nebenher
app 8097; app 8099; sleep 2
js randfaelle $PW & A=$!
js ablauf $PW & B=$!
py umzug & C=$!
# Mailserver-Tests teilen sich ein Postfach, daher nacheinander
py sieve_sync; frisch; py randfaelle an; py randfaelle aus; frisch; py sicherheit; frisch; py ablauf; frisch
POST="SIEVE_HOST=localhost SSL_CERT_FILE=$W/c.pem SIEVE_USER=s@x SIEVE_PASSWORD=geheim"
app 8095 $POST
python3 "$TESTS/https_proxy.py" $W/c.pem $W/k.pem 2>$W/proxy.log &
sleep 2; js https $PW; js lesezeichen $PW; frisch
app 8096 $POST; sleep 2
IP=$(hostname -I | cut -d' ' -f1); NO_PROXY=$IP js ansicht http://$IP:8096 $PW
wait $A $B $C
for f in $W/{sieve_sync,randfaelle-an,randfaelle-aus,sicherheit,ablauf,umzug}.log $W/browser-*.log; do
  if grep -q 'FEHLER\|JSERR\|^!!\|Traceback' "$f"; then echo "FEHLER  $(basename "$f")"; grep -A5 'FEHLER\|JSERR\|^!!\|Traceback' "$f"; schlecht=1; else echo "ok      $(basename "$f")"; fi
done
echo "Protokolle und Bildschirmfotos: $W"; exit ${schlecht:-0}
