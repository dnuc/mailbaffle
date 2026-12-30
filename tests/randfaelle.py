import sys,os,threading,tempfile,ssl,json,http.client,sqlite3
sys.path.insert(0,os.environ["MAILBAFFLE_APP"]); M=sys.argv[1]; D=tempfile.mkdtemp()
os.environ.update(DATA_DIR=D,APP_PASSWORD='p',SIEVE_HOST='localhost')
if M=='an': os.environ.update(SIEVE_USER='s@x',SIEVE_PASSWORD='geheim')
import app,sieve; ok=lambda n,c:print(('ok  ' if c else 'FEHLER ')+n,flush=True)
X=ssl.create_default_context(cafile='/tmp/mailbaffle-test/c.pem'); app.SIEVE['context']=X
app.init(); c=app.db()
mk=lambda a,**k:app.create(c,{'provider':a.split('.')[0],'address':a+'@example.com',**k})
bl=lambda a,v=True,con=None:app.change(con or c,{'address':a+'@example.com','blocked':v})
def srv():
    s=app.Server(('127.0.0.1',0),app.Handler); threading.Thread(target=s.serve_forever,daemon=True).start(); return s.server_port
if M=='an':
    ms=lambda:sieve.ManageSieve('localhost',4190,'s@x','geheim',X)
    # 6 abgebrochen mit Ordner
    with ms() as m: m.put('Open-Xchange',sieve.merge('',['x.ab2c@example.com'],'Spam'))
    app.SIEVE['folder']='Spam'; app.push_on_start()
    with ms() as m: ok('abgebrochene Übertragung mit Ordner geht weiter',m.active()=='Open-Xchange' and app.meta(c,'error')=='')
    ok('übernommen',app.blocked(c)==['x.ab2c@example.com'])
    # fremdes inaktives Skript bleibt tabu
    # 5 Sperre B während A übertragen wird, dann Absturz vor B's Push
    mk('a.ab2c');mk('b.ab2c'); real=sieve.sync
    def slow(cfg,choose,bak):
        real(cfg,choose,bak); k=app.db(); k.execute("update alias set blocked=1 where address='b.ab2c@example.com'"); app.set_meta(k,'synced','')
    sieve.sync=slow; bl('a.ab2c'); sieve.sync=real
    ok('Sperre während einer Übertragung bleibt als offen vermerkt',app.meta(c,'synced')=='')
    app.push_on_start()
    with ms() as m: ok('und wird nach Neustart nachgeholt','b.ab2c@' in m.get('Open-Xchange'))
    # 3 PROTECTED nachträglich
    mk('info'); bl('info'); app.PROTECTED.add('info@example.com'); app.init(); app.push_on_start()
    with ms() as m: ok('nachträglich geschützt = entsperrt','info@' not in m.get('Open-Xchange') and 'info@example.com' not in app.blocked(c))
    # parallel sperren
    for n in range(8): mk(f'p{n}.ab2c')
    T=[threading.Thread(target=lambda n=n:bl(f'p{n}.ab2c',True,app.db())) for n in range(8)]; [t.start() for t in T]; [t.join() for t in T]
    with ms() as m: s=m.get('Open-Xchange'); ok('8 Sperren gleichzeitig',all(f'p{n}.ab2c@' in s for n in range(8)) and app.meta(c,'synced')==app.target())
    with ms() as m: m.put('fremd','keep;'); m.activate('fremd'); m.put('Open-Xchange','if true { keep; }\n')
else:
    mk('shop.ab23'); ok('noch keine Übernahme festgelegt',app.meta(c,'adopted')=='0'); bl('shop.ab23')
    r=app.manual_rule(c); mk('zwei.ab23'); bl('zwei.ab23')
    try: app.done(c,{'rule':r}); print('FEHLER')
    except app.Problem as e: ok('Erledigt mit alter Regel abgelehnt',e.status==409 and app.meta(c,'synced')=='')
    app.done(c,{'rule':app.manual_rule(c)}); ok('Erledigt mit neuer Regel',app.meta(c,'synced')=='manuell')
    app.delete(c,{'address':'shop.ab23@example.com'}); ok('nach Handbetrieb keine alte Sperre zurückholen',app.meta(c,'adopted')=='1')
    # 1 gleiche id
    mk('neu.ab23')
    try: app.delete(c,{'id':3}); print('FEHLER')
    except app.Problem as e: ok('id allein reicht nicht',e.status==404)
    # 2 eigene Namen
    mk('anna.beck',own=True); mk('otto.ab2c',own=False)
    ok('eigener Name gemerkt',[r[0] for r in c.execute("select own from alias where address like 'anna%' or address like 'otto%' order by id")]==[1,0])
    # 4 zwei Cookies + kaputte Eingaben + CRLF
    P=srv()
    def call(p,b,ck=''):
        k=http.client.HTTPConnection('127.0.0.1',P); k.request('POST' if b is not None else 'GET',p,b if isinstance(b,(str,type(None))) else json.dumps(b),{'X-MailBaffle':'1','Cookie':ck,'Host':'nas'}); r=k.getresponse(); return r.status,r.headers.get_all('Set-Cookie') or [],r.read()
    C='; '.join(call('/api/login',{'password':'p','https':h})[1][0].split(';')[0] for h in (True,False))
    s,k,_=call('/api/logout',{},C); ok('Abmelden beendet beide Anmeldungen',len(k)==2 and call('/api/state',None,C)[0]==401)
    ok('halbes Unicode-Zeichen: 400',call('/api/login','{"password":"\\ud800"}')[0]==400)
    import pathlib,shutil; q=pathlib.Path(tempfile.mkdtemp()); [shutil.copy(f,q) for f in app.HERE.iterdir() if f.is_file()]
    (q/'index.html').write_bytes((q/'index.html').read_bytes().replace(b'\n',b'\r\n')); a=call('/',None); app.HERE=q; b=call('/',None); ok('Windows-Zeilenenden egal',a[2]==b[2])
