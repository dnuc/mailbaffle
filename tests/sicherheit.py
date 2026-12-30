import sys,os,json,threading,time,sqlite3,socket,ssl,http.client,tempfile,pathlib
sys.path.insert(0,os.environ['MAILBAFFLE_APP']); D=tempfile.mkdtemp()
os.environ.update(DATA_DIR=D,APP_PASSWORD='geh$im',PROTECTED='ich@example.com',SIEVE_USER='s@x',SIEVE_PASSWORD='geheim',SIEVE_HOST='localhost')
import app,sieve; app.SIEVE['context']=ssl.create_default_context(cafile='/tmp/mailbaffle-test/c.pem')
ok=lambda n,c:print(('ok  ' if c else 'FEHLER ')+n)
def ms(): return sieve.ManageSieve('localhost',4190,'s@x','geheim',app.SIEVE['context'])
def script(new=None):
    with ms() as m:
        if new is not None: m.put('Open-Xchange',new); m.activate('Open-Xchange')
        return m.get('Open-Xchange') if m.names() else ''
# 9: abgebrochene erste Übertragung
with ms() as m: m.put('Open-Xchange',sieve.merge('',['x@example.com']))
sieve.sync(app.SIEVE,lambda f:['x@example.com'],lambda s:0)
with ms() as m: ok('abgebrochene erste Übertragung repariert sich',m.active()=='Open-Xchange')
# 3: leere Datenbank übernimmt Sperren
other='## Flag: |UniqueId:9|Rulename: Rest\nif true { keep; }\n'
script(sieve.merge(other,['alt.ab2c@example.com','neu.xy3z@example.com','ich@example.com']))
app.init(); app.push_on_start(); c=app.db()
ok('leere Datenbank übernimmt Sperren',sorted(r[0] for r in c.execute('select address from alias where blocked=1'))==['alt.ab2c@example.com','neu.xy3z@example.com'])
s=script(); ok('Regel noch da, geschützte raus',s.count('alt.ab2c')==2 and 'ich@' not in s and other.strip() in s)
i=c.execute("select id from alias where address like 'alt%'").fetchone()[0]; app.delete(c,{'address':'alt.ab2c@example.com'}); app.push_on_start()
ok('gelöschter Eintrag kommt nicht zurück','alt.ab2c' not in script() and app.meta(c,'synced')==app.target())
# 8: Fehler zwischen Änderung und Vermerk
real=app.set_meta
def boom(*a): raise sqlite3.OperationalError('disk is full')
j=c.execute("select address from alias").fetchone()[0]; app.set_meta=boom
try: app.change(c,{'address':j,'blocked':False}); print('FEHLER keine Ausnahme')
except sqlite3.Error: ok('Änderung ganz zurückgenommen',c.execute('select blocked from alias').fetchone()[0]==1 and not c.in_transaction)
app.set_meta=real
# 4 geschützt
for n,f in (('anlegen',lambda:app.create(c,{'provider':'x','address':'Ich@example.com'})),):
    try: f(); print('FEHLER')
    except app.Problem as e: ok('geschützte Adresse '+n+': '+str(e),True)
c.execute("insert into alias(address,provider,created) values('ich@example.com','Ich','2026')")
try: app.change(c,{'address':'ich@example.com','blocked':True}); print('FEHLER')
except app.Problem: ok('geschützte Adresse sperren abgelehnt',True)
# 5/7
r=sieve.build_rule(['a@example.com'],'',1); h,b=r.split('\n',1); off=h+'\n'+''.join('#'+l+'\n' for l in b.splitlines()); hand='if header :contains "subject" "R" { fileinto "R"; }\n'
ok('fremde Regel ohne Kopf bleibt',sieve.merge(off+hand,[])==hand)
ok('mehrere Kopien weg',sieve.merge(r+other+r+off,[]).strip()==other.strip())
try: sieve.merge(h+'\n'+hand,[]); print('FEHLER')
except sieve.SieveError as e: ok('verändert -> Abbruch',True)
ok('auskommentierte Sperre zählt nicht',sieve.blocked_in(off)==set() and sieve.blocked_in(r+other)=={'a@example.com'})
# HTTP
srv=app.Server(('127.0.0.1',0),app.Handler); P=srv.server_port; threading.Thread(target=srv.serve_forever,daemon=True).start()
def call(m,p,body=None,host='mailbaffle.example.com',**h):
    k=http.client.HTTPConnection('127.0.0.1',P,timeout=20); h={a.replace('_','-'):v for a,v in h.items()}; h['Host']=host
    k.request(m,p,None if body is None else json.dumps(body),h); x=k.getresponse(); d=x.read(); return x.status,(json.loads(d) if d[:1]==b'{' else d),x.headers
X={'X_MailBaffle':'1'}
ok('fremder Host abgelehnt',[call('GET','/',host=h)[0] for h in ('evil.example','evil.example:8095','example.com.evil.com','')]==[421]*4)
ok('eigene Hosts gehen',[call('GET','/',host=h)[0] for h in ('mailbaffle.example.com','192.168.1.5:8095','[::1]:8095','localhost','nas','nas.local')]==[200]*6)
s,_,hd=call('POST','/api/login',{'password':'geh$im','https':True},**X); ck=hd['Set-Cookie']; C=ck.split(';')[0]; ok('Cookie: '+ck.split('=',1)[0]+ck[ck.index(';'):],s==200 and 'Secure' in ck)
s2=call('POST','/api/login',{'password':'geh$im'},**X)[2]['Set-Cookie']; C2=s2.split(';')[0]
ok('Sitzungen verschieden, Token nicht im Klartext in der DB',C!=C2 and C.split('=')[1].encode() not in pathlib.Path(D,'mailbaffle.db').read_bytes())
BW='/api/alias/random/new'
ok('Schnittstelle anfangs aus',call('POST',BW,{},Authentication='')[0]==401)
K=call('POST','/api/key',{'name':'bitwarden'},Cookie=C,**X)[1]['key']
ok('Schlüssel nicht in der DB',K.encode() not in b''.join(p.read_bytes() for p in pathlib.Path(D).glob('*') if p.is_file()) and 'key' not in call('GET','/api/state',Cookie=C)[1])
g=lambda q='',k=K:call('POST',BW+q,{'note':'x'},Authentication=k)
s,d,hd=g('?hostname=bank.or.at'); ok('Alias '+d['alias']+', ohne CORS',s==201 and 'Access-Control-Allow-Origin' not in hd)
a={h:g('?hostname='+h)[1]['alias'] for h in ('bank.or.at','shop.or.at','192.168.178.5','192.168.178.6','a.github.io','b.github.io','accounts.google.com')}
print('    ',a); ok('verschiedene Seiten verschieden, gleiche gleich',len(set(a.values()))==7 and a['bank.or.at']==d['alias'])
codes=[g()[0] for _ in range(20)]; ok('Stundengrenze '+str(codes.count(201))+' + 429',codes[-1]==429 and codes.count(201)==13)
ok('falsch/leer/OPTIONS',(g(k='x')[0],g(k='')[0],call('OPTIONS',BW)[0])==(401,401,501))
ok('Schlüssel ist keine Anmeldung',call('GET','/api/state',Authentication=K)[0]==401 and call('GET','/api/state',Cookie='mailbaffle='+K)[0]==401)
call('POST','/api/keyoff',{'name':'bitwarden'},Cookie=C,**X); ok('getrennt',g()[0]==401)
ok('ohne X-MailBaffle',call('POST','/api/delete',{'id':1},Cookie=C)[0]==403)
ok('alter Header X-Alias geht noch',call('POST','/api/delete',{'id':1},Cookie=C,X_Alias='1')[0]==404)
ok('Server-Header ohne Python-Version',call('GET','/')[2]['Server']=='MailBaffle')
call('POST','/api/logout',{},Cookie=C2,**X); ok('Abmelden trifft nur dieses Gerät',(call('GET','/api/state',Cookie=C2)[0],call('GET','/api/state',Cookie=C)[0])==(401,200))
L=lambda pw,ip:call('POST','/api/login',{'password':pw},X_Forwarded_For=ip,**X)[0]
res=[]; T=[threading.Thread(target=lambda:res.append(L('falsch','9.9.9.9'))) for _ in range(20)]; t=time.time(); [x.start() for x in T]; [x.join() for x in T]
ok(f'20 parallele Versuche: {res.count(401)} geprüft, Rest 429 ({time.time()-t:.1f}s)',res.count(401)==5 and res.count(429)==15)
ok('anderes Gerät kommt rein, Angemeldete auch',L('geh$im','1.1.1.1')==200 and call('GET','/api/state',Cookie=C)[0]==200)
for n in range(60): L('falsch',f'7.7.7.{n}')
ok('Gesamtgrenze bei wechselnden Adressen',L('falsch','8.8.8.8')==429)
app.PASSWORD='neu'; app.init(); ok('neues Passwort meldet alle ab',call('GET','/api/state',Cookie=C)[0]==401)
S=[socket.create_connection(('127.0.0.1',P)) for _ in range(45)]; time.sleep(.5); ok('Verbindungen begrenzt, Threads: '+str(threading.active_count()),threading.active_count()<100)
[x.close() for x in S]; time.sleep(.5); ok('danach wieder erreichbar',call('GET','/')[0]==200)
for bad in (b'POST /api/login HTTP/1.1\r\nHost: nas\r\nX-MailBaffle: 1\r\nContent-Length: abc\r\n\r\n',b'POST /api/alias/random/new HTTP/1.1\r\nHost: nas\r\nContent-Length: -5\r\n\r\n',b'GET / HTTP/1.1\r\nHost: [::\r\n\r\n',b'GET / HTTP/1.1\r\n\r\n'):
    k=socket.create_connection(('127.0.0.1',P)); k.sendall(bad); print('     kaputt ->',k.recv(100).split(b'\r\n')[0].decode())
