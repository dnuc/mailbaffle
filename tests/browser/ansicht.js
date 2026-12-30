const {chromium}=require(process.argv[3]);
(async()=>{const b=await chromium.launch({executablePath:'/usr/bin/google-chrome',args:['--no-sandbox']});const U=process.argv[2];
const go=async(name,o)=>{const c=await b.newContext({deviceScaleFactor:1.5,...o});const p=await c.newPage();p.setDefaultTimeout(6000);
 p.on('pageerror',e=>console.log(name,'JSERR',e.message));p.on('dialog',()=>console.log('DIALOG'));
 const shot=s=>p.screenshot({path:`/tmp/mailbaffle-test/${name}-${s}.png`,fullPage:s!='login'});
 await p.goto(U);await p.waitForSelector('#login:not([hidden])');if(name=='mac'){await p.fill('#pw','x');await p.click('#login button');await p.waitForSelector('#toast.err');}
 await shot('login');await p.fill('#pw','test pw');await p.click('#login button');await p.waitForSelector('#app:not([hidden])');
 if(name=='mac'){await shot('leer');
  for(const [n,no] of [['Zalando',''],['<img src=x onerror=alert(1)>',''],['Bäckerei Müßig','Newsletter mit 10 % Rabatt'],['Deutsche Bahn','BahnCard'],['Netflix',''],['Amazon','']]){
   await p.fill('#provider',n);if(no){await p.click('#opts');await p.fill('#note',no)}
   const pv=await p.textContent('#preview');await p.keyboard.press('Enter');await p.waitForSelector('#after:not([hidden])');
   console.log(n,'->',pv,pv===await p.textContent('#preview'),await p.textContent('#status'),'fokus',await p.evaluate(()=>document.activeElement.id));
   if(n=='Amazon'){await p.waitForTimeout(400);await shot('fertig')} await p.keyboard.press('Enter');}
  console.log('fokus',await p.evaluate(()=>document.activeElement.id));
  await p.keyboard.press('Control+V');console.log('Zwischenablage',await p.inputValue('#provider'));
  await p.fill('#provider','amazon');console.log('bekannt:',await p.textContent('#known span'));
  await p.click('#opts');await p.fill('#own','rechnungen');console.log('wunsch',await p.textContent('#preview'));await p.fill('#own','ä ö');await p.click('#draft .go');await p.waitForSelector('#toast.err');console.log(await p.textContent('#toast span'));
  await p.click('#opts');await p.fill('#provider','');await p.locator('#list li',{hasText:'Netflix'}).locator('button.icon').first().click();console.log(await p.textContent('#toast span'));
  const li=n=>p.locator('#list li',{hasText:n});
  await li('Zalando').locator('button[aria-expanded]').click();await li('Zalando').locator('text=Sperren').click();await p.waitForSelector('li.blocked');console.log(await p.textContent('#toast'));
  await p.click('#toast button');await p.waitForFunction(()=>!document.querySelector('li.blocked'));console.log('rückgängig ok');
  await li('Zalando').locator('text=Sperren').click();await p.waitForSelector('li.blocked');
  await li('<img').locator('button[aria-expanded]').click();await li('<img').locator('text=Eintrag löschen').click();await li('<img').locator('button.bad').click();await p.waitForFunction(()=>document.querySelectorAll('#list li').length==5);
  await li('Netflix').locator('button[aria-expanded]').click();await p.click('#tabs >> text=Gesperrt');console.log('gesperrt',await p.locator('#list li').count());await p.click('#tabs >> text=Alle');
  await p.fill('#q','rabatt');console.log('suche',await p.locator('#list li').count());await p.fill('#q','');
 }
 await p.fill('#provider','Spotify');if(name!='mac')await p.locator('#list li').first().locator('button[aria-expanded]').click();
 await p.evaluate(()=>{document.querySelector('#toast').hidden=true});await shot('liste');
 await p.click('#nav');await p.waitForSelector('#links:not([hidden])');await shot('verbindungen');console.log(name,(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))?'Verbindungen ohne Überbreite':'FEHLER Überbreite',await p.textContent('#mailpill'));await p.click('#nav');await p.waitForSelector('#app:not([hidden])');
 console.log(name,'overflow',await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth));
 if(name=='iphone'){await p.press('#provider','Enter');await p.waitForTimeout(700);await shot('fertig')}
 await c.close()};
await go('mac',{viewport:{width:1270,height:728}});await go('iphone',{viewport:{width:390,height:844},hasTouch:true,isMobile:true});
await go('klein',{viewport:{width:340,height:700}});await go('dunkel',{viewport:{width:1270,height:728},colorScheme:'dark'});await b.close()})().catch(e=>{console.log(e);process.exit(1)});
