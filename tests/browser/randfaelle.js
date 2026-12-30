const {chromium}=require(process.argv[2]);(async()=>{const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});
const U='http://localhost:8097/',ok=(n,c)=>console.log((c?'ok  ':'FEHLER ')+n);
const c=await b.newContext({viewport:{width:1270,height:800}});const p=await c.newPage();p.setDefaultTimeout(5000);p.on('pageerror',e=>console.log('JSERR',e.message));
await p.goto(U);await p.fill('#pw','test pw');await p.click('#login button');await p.waitForSelector('#app:not([hidden])');
const mk=async(n,own)=>{await p.fill('#provider',n);if(own){await p.click('#opts');await p.fill('#own',own)}await p.click('#draft .go');await p.waitForSelector('#after:not([hidden])');await p.click('#next')};
// Antwort geht verloren
await p.route('**/api/create',async r=>{await r.fetch();await r.abort()},{times:1});
await p.fill('#provider','Shop');const a=await p.textContent('#preview');await p.click('#draft .go');await p.waitForSelector('#toast.err');ok('Meldung: '+await p.textContent('#toast span'),true);
await p.click('#draft .go');await p.waitForSelector('#after:not([hidden])');ok('zweiter Versuch übernimmt '+a,await p.textContent('#preview')===a&&await p.locator('#list li').count()===1&&await p.isHidden('#toast'));await p.click('#next');
// Zufallsteil schon vergeben
await p.fill('#provider','Shop');await p.evaluate(x=>{suffix=x.split('.')[1].slice(0,4);preview()},a);await p.click('#draft .go');await p.waitForSelector('#toast.err');ok('vergeben: neuer Zufallsteil',await p.textContent('#preview')!==a);await p.click('#draft .go');await p.waitForSelector('#after:not([hidden])');await p.click('#next');
await mk('Anna','anna.beck');await mk('Otto');
const li=n=>p.locator('#list li',{hasText:n});const open=n=>li(n).locator('button[aria-expanded]').click();
await open('anna.beck');await li('anna.beck').locator('text=Sperren').click();ok('Nachfrage bei anna.beck',await li('anna.beck').locator('text=Trotzdem sperren').isVisible());await li('anna.beck').locator('text=Abbrechen').click();
const note=()=>li('anna.beck').locator('input').inputValue();
await li('anna.beck').locator('input').fill('lange Notiz');await li('anna.beck').locator('text=Eintrag löschen').click();await li('anna.beck').locator('text=Behalten').click();ok('Notiz bleibt nach Behalten',await note()==='lange Notiz');
await p.fill('#q','anna');ok('Notiz bleibt beim Suchen',await note()==='lange Notiz');await p.fill('#q','');
await li('anna.beck').locator('text=Speichern').click();await p.waitForFunction(()=>/gespeichert/.test(document.querySelector('#toast').textContent));ok('gespeichert',(await li('anna.beck').innerText()).includes('lange Notiz'));
await open('Otto');ok('Notiz springt nicht zum nächsten Eintrag',await li('Otto').locator('input').inputValue()==='');
// neuesten löschen, neuen anlegen
await li('Otto').locator('text=Eintrag löschen').click();await li('Otto').locator('button.bad').click();await p.waitForFunction(()=>!/Otto/.test(document.querySelector('#list').textContent));await mk('Neu');ok('neuer Eintrag ist zugeklappt',await p.locator('.panel').count()===0);
// Handbetrieb: zwei Geräte
const q=await c.newPage();q.setDefaultTimeout(5000);await q.goto(U);await q.waitForSelector('#list li');
await open('Neu');await li('Neu').locator('text=Sperren').click();await p.waitForSelector('#sync pre');
const q1=q.locator('#list li',{hasText:'shop.'}).first();await q1.locator('button[aria-expanded]').click();await q1.locator('text=Sperren').click();await q.waitForSelector('#sync pre');
await p.click('text=Erledigt');await p.waitForFunction(()=>/shop\./.test(document.querySelector('#sync pre').textContent));ok('Erledigt abgelehnt, neue Regel gezeigt: '+await p.textContent('#toast span'),true);await p.click('#toast button');await p.click('#sync >> text=Erledigt');await p.waitForSelector('#sync',{state:'hidden'});ok('dann erledigt',true);
// Lesezeichen ohne Verbindung
await c.route('**/api/state',r=>r.abort());const n=await c.newPage();n.setDefaultTimeout(5000);await n.goto(U+'#neu=www.example.com');await n.waitForSelector('#down:not([hidden])');await c.unroute('**/api/state');await n.click('#retry');await n.waitForSelector('#app:not([hidden])');await n.waitForTimeout(200);ok('Lesezeichen nach Erneut versuchen',await n.inputValue('#provider')==='Example'&&!n.url().includes('#'));
await b.close()})().catch(e=>{console.log(e);process.exit(1)});
