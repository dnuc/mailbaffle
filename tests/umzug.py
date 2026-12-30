# Alte Datenbank aliase.db wird ohne Verlust zu mailbaffle.db
import os,sys,pathlib,shutil,sqlite3,subprocess,tempfile
D=pathlib.Path(tempfile.mkdtemp()); os.environ['DATA_DIR']=str(D); os.environ['APP_PASSWORD']='x'
sys.path.insert(0,os.environ['MAILBAFFLE_APP']); import app
ok=lambda n,c:print(('ok  ' if c else 'FEHLER ')+n)
old,new=D/'aliase.db',D/'mailbaffle.db'
app.init(); ok('neu: gleich richtiger Name',new.exists() and not old.exists())
c=app.db(); app.create(c,{'provider':'Otto','address':'otto.abcd@example.com','note':'n'}); app.set_meta(c,'apikey_hash','h'); c.execute("INSERT INTO session VALUES ('t',9e9)"); c.close()
stand=lambda:(lambda c:([tuple(r) for r in c.execute('SELECT * FROM alias')],sorted(tuple(r) for r in c.execute('SELECT * FROM meta')),[tuple(r) for r in c.execute('SELECT * FROM session')]))(app.db())
vor=stand(); new.rename(old); app.init(); ok('umbenannt, alles noch da',stand()==vor and not old.exists())
app.init(); ok('zweiter Start ändert nichts',stand()==vor)
# Fassung mit den alten Cookie-Namen: Anmeldungen enden einmalig
c=app.db(); c.execute("DELETE FROM meta WHERE key='cookies'"); c.close(); app.init(); ok('alte Anmeldungen beendet, Rest bleibt',stand()[:2]==vor[:2] and stand()[2]==[])
c=app.db(); c.execute("INSERT INTO session VALUES ('t',9e9)"); c.close(); app.init(); ok('neue Anmeldungen bleiben',stand()==vor)
# Absturz mitten im Schreiben: Journal liegt noch neben der alten Datei
new.rename(old)
subprocess.run([sys.executable,'-c',f"import sqlite3,os\nc=sqlite3.connect({str(old)!r},isolation_level=None)\nc.execute('PRAGMA cache_size=1')\nc.execute('BEGIN')\nc.execute('DELETE FROM alias')\nc.executemany('INSERT INTO alias(address,provider,created) VALUES (?,?,?)',[(str(i),'x'*500,'') for i in range(3000)])\nos._exit(1)"])
ok('Journal liegt da',(D/'aliase.db-journal').stat().st_size>0)
app.init(); ok('halbe Änderung zurückgerollt',stand()==vor and not list(D.glob('aliase.db*')))
# Beide da
sqlite3.connect(old).close(); old.touch(); app.init(); ok('alte Datei leer: neue gilt',stand()==vor)
old.unlink(); new.rename(old); sqlite3.connect(new).execute('CREATE TABLE alias (id)'); app.init(); ok('neue leer: alte übernommen',stand()==vor and not old.exists() and (D/'mailbaffle-leer.db').exists())
shutil.copy(new,old)
try: app.init(); ok('beide mit Aliassen: Abbruch',False)
except SystemExit as e: ok('beide mit Aliassen: '+str(e),old.read_bytes()==new.read_bytes())
shutil.rmtree(D)
