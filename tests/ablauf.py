import sys,os,threading,tempfile,ssl,json,http.client,time
sys.path.insert(0,os.environ['MAILBAFFLE_APP']); D=tempfile.mkdtemp()
os.environ.update(DATA_DIR=D,APP_PASSWORD='p',SIEVE_HOST='localhost',SIEVE_USER='s@x',SIEVE_PASSWORD='geheim',PROTECTED='info@example.com')
import app,sieve; ok=lambda n,c:print(('ok  ' if c else 'FEHLER ')+n,flush=True)
X=ssl.create_default_context(cafile='/tmp/mailbaffle-test/c.pem'); app.SIEVE['context']=X; app.init(); c=app.db()
def rule():
    with sieve.ManageSieve('localhost',4190,'s@x','geheim',X) as m: a=m.active(); return m.get(a) if a else ''
mk=lambda a,**k:app.create(c,{'provider':a.split('.')[0],'address':a+'@example.com',**k})
row=lambda a:dict(c.execute('select * from alias where address=?',(a+'@example.com',)).fetchone())
past=lambda a:c.execute('update alias set expires=? where address=?',(app.stamp(seconds=-5),a+'@example.com'))
def bad(f,st=400):
    try: f(); return False
    except app.Problem as e: return e.status==st
app.push_on_start(); mk('kurz.ab2c',days=7); mk('lang.ab2c'); ok('Ablauf in 7 Tagen',row('kurz.ab2c')['expires'][:10]==app.stamp(days=7)[:10] and row('lang.ab2c')['expires'] is None)
app.tick(); ok('noch nicht gesperrt',not row('kurz.ab2c')['blocked'])
past('kurz.ab2c'); app.tick(); ok('nach Ablauf gesperrt und bei mailbox.org angekommen',row('kurz.ab2c')['blocked'] and 'kurz.ab2c@' in rule() and 'lang' not in rule() and app.meta(c,'synced')==app.target())
app.change(c,{'address':'kurz.ab2c@example.com','blocked':False}); app.tick(); ok('Entsperren hält',not row('kurz.ab2c')['blocked'] and row('kurz.ab2c')['expires'] is None and 'kurz' not in rule())
app.change(c,{'address':'lang.ab2c@example.com','days':30}); app.change(c,{'address':'lang.ab2c@example.com','blocked':True}); app.change(c,{'address':'lang.ab2c@example.com','blocked':False}); ok('Frist bleibt bei Sperren und Entsperren',row('lang.ab2c')['expires'][:10]==app.stamp(days=30)[:10])
app.change(c,{'address':'lang.ab2c@example.com','days':0}); ok('Frist aufgehoben',row('lang.ab2c')['expires'] is None)
ok('Unsinn abgelehnt',all(bad(lambda d=d:mk('x.ab2c',days=d)) for d in (-1,99999,'7',1.5,True,[1])))
c.execute("insert into alias(address,provider,created,expires) values('info@example.com','I','2026','2020')"); app.init(); app.tick(); ok('geschützte Adresse läuft nie ab',not row('info')['blocked'] and bad(lambda:app.change(c,{'address':'info@example.com','days':7})))
# Netzausfall: später noch einmal; falsches Passwort: nicht
app.SIEVE['port']=1; past_=past; mk('netz.ab2c',days=7); past('netz.ab2c'); app.tick(); ok('Netzausfall: offen, wird wiederholt',app.meta(c,'synced')=='' and app.RETRY.is_set())
app.SIEVE['port']=4190; app.tick(); ok('beim nächsten Mal übertragen','netz.ab2c@' in rule() and app.meta(c,'synced')==app.target())
n=[0]; real=sieve.sync
def cnt(*a): n[0]+=1; raise sieve.SieveError('Anmeldung abgelehnt')
sieve.sync=cnt; app.change(c,{'address':'lang.ab2c@example.com','blocked':True}); app.tick(); app.tick(); ok('falsches Passwort: nicht wiederholt',n[0]==1); sieve.sync=real; app.push(c)
s=app.Server(('127.0.0.1',0),app.Handler); threading.Thread(target=s.serve_forever,daemon=True).start()
def call(p,b,**h):
    k=http.client.HTTPConnection('127.0.0.1',s.server_port); k.request('POST',p,b if isinstance(b,str) else json.dumps(b),{**h,'Host':'mailbaffle.example.com'}); r=k.getresponse(); return r.status,r.read().decode(),r.headers
ck=call('/api/login',{'password':'p'},**{'X-MailBaffle':'1'})[2]['Set-Cookie'].split(';')[0]; H={'X-MailBaffle':'1','Cookie':ck}
A=json.loads(call('/api/key',{'name':'bitwarden'},**H)[1])['key']; B=json.loads(call('/api/key',{'name':'shortcut'},**H)[1]); ok('zwei Schlüssel',B['keys']=={'bitwarden':True,'shortcut':True}); B=B['key']
ok('Schlüsselname geprüft',[call('/api/key',{'name':x},**H)[0] for x in ('secret',None,[1])]==[400]*3)
S=lambda b,k=B:call('/api/shortcut',b,Authentication=k)[:2]
r=S({'url':'https://www.otto.de/p/schuhe?x=1#a'}); ok('Kurzbefehl: '+r[1],r[0]==201 and r[1].startswith('otto.'))
ok('nochmal geteilt = derselbe',S({'url':'https://www.otto.de/anderes'})==r)
for q in ({'url':'Schau mal: https://shop.example.com/x'},{'url':''},{},'kein json',{'url':['https://a.de']},{'url':'https://['},'[]','['*15000): r=S(q); print('    ',str(q)[:50],r); assert r[0]==201
ok('Schlüssel gelten nur für ihren Zugang',S({},A)==(401,'Fehler: Der API-Schlüssel stimmt nicht') and call('/api/alias/random/new',{},Authentication=B)[0]==401 and S({},'')[0]==401)
call('/api/keyoff',{'name':'shortcut'},**H); ok('getrennt, Bitwarden bleibt',S({})[0]==401 and call('/api/alias/random/new?hostname=dm.de',{},Authentication=A)[0]==201)
ok('CSV mit Ablauf','Läuft ab' in app.export(c).decode())
