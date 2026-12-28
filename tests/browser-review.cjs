// Optional local verification. Requires isolated Edge on debugging port 9331.
const fs = require('node:fs');
const assert = require('node:assert/strict');
(async()=>{
  const target=await (await fetch('http://127.0.0.1:9331/json/new?http://127.0.0.1:8086/',{method:'PUT'})).json();
  const ws=new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject;});
  let id=0;const waiting=new Map();
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id&&waiting.has(m.id)){const {resolve,reject}=waiting.get(m.id);waiting.delete(m.id);m.error?reject(Error(JSON.stringify(m.error))):resolve(m.result);}};
  const send=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;waiting.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}));});
  const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await send('Page.navigate',{url:'http://127.0.0.1:8086/'});
  await new Promise(r=>setTimeout(r,800));

  assert.equal(await evaluate('state.clients.length'),0);
  assert.equal(await evaluate("document.querySelector('.stat strong').textContent"),'â€”');
  await evaluate("localStorage.setItem('mk-demo-v1',JSON.stringify({clients:[{name:'OLD_DEMO_MUST_NOT_LOAD'}],plans:[],logs:[]}))");
  await send('Page.reload');await new Promise(r=>setTimeout(r,500));
  assert.equal(await evaluate('state.clients.length'),0);
  assert.ok(!await evaluate("document.body.textContent.includes('OLD_DEMO_MUST_NOT_LOAD')"));
  await evaluate("document.querySelector('.provider-inline').click(); document.querySelector('[name=provider]').value='Provedor de teste'; document.querySelector('#edit-form').requestSubmit()");
  await evaluate("location.hash='roteadores'");await new Promise(r=>setTimeout(r,100));
  assert.equal(await evaluate("document.querySelectorAll('.tutorial details').length"),5);
  await evaluate(`window.testPolls=0; window.originalFetch=window.fetch; window.fetch=async (url,options)=>{
    if(url.includes('/connect')||url.includes('/refresh')){
      if(url.includes('/refresh'))window.testPolls++;
      return {ok:true,status:200,json:async()=>({ok:true,source:'routeros',fetchedAt:new Date().toISOString(),message:'Isolated test response',clients:[{id:'*1',name:'Test account',login:'test',plan:'test-profile',online:true,status:'online',ip:'10.0.0.2',uptime:'1m',connectedAt:new Date().toISOString(),sessionCount:1,origin:'Cadastro local',pon:null}],plans:[{id:'*1',name:'test-profile',rateLimit:'10M/20M'}],logs:[{time:'12:00:00',type:'ppp',message:'Test log'}],resource:{version:'test', 'board-name':'test'},warnings:[],sessionsCount:1})};
    }return window.originalFetch(url,options);
  };
  document.querySelector('[name=host]').value='10.0.0.1';
  document.querySelector('[name=username]').value='fixture';
  document.querySelector('[name=password]').value='fixture-only';
  document.querySelector('#connection-form').requestSubmit(document.querySelector('button[value=connect]'));`);
  await new Promise(r=>setTimeout(r,100));
  assert.equal(await evaluate('state.clients.length'),1);
  assert.equal(await evaluate("document.querySelector('[name=password]').value"),'');
  for(const [card,status] of [[0,''],[1,'online'],[2,'offline'],[3,'bloqueado']]){
    await evaluate("location.hash='inicio'");await new Promise(r=>setTimeout(r,80));
    await evaluate(`document.querySelectorAll('.stat')[${card}].click()`);await new Promise(r=>setTimeout(r,80));
    assert.equal(await evaluate("route==='online'?'online':filter"),status);
  }
  await evaluate("location.hash='clientes'");await new Promise(r=>setTimeout(r,80));
  await evaluate("document.querySelector('#search').value='test';document.querySelector('#search').dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('#search').focus()");
  await new Promise(r=>setTimeout(r,21000));
  assert.ok(await evaluate('window.testPolls>0'));
  assert.equal(await evaluate("document.querySelector('#search').value"),'test');
  const widths=await evaluate('({viewport:innerWidth,document:document.documentElement.scrollWidth})');
  assert.ok(widths.document<=widths.viewport,JSON.stringify(widths));
  fs.writeFileSync('artifacts/real-mode-mobile.png',Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await evaluate("liveError='Test transport failure';paintData()");
  assert.match(await evaluate("document.querySelector('#refresh-state').textContent"),/desatualizados/);
  assert.equal(await evaluate('state.clients.length'),1);
  await evaluate('liveError="";clearLive()');
  assert.equal(await evaluate('state.clients.length'),0);
  await send('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await evaluate("location.hash='inicio'");await new Promise(r=>setTimeout(r,100));
  fs.writeFileSync('artifacts/disconnected-desktop.png',Buffer.from((await send('Page.captureScreenshot',{format:'png'})).data,'base64'));
  console.log('PASS: no seed or legacy demo data, read-only screens, isolated response pipeline, 20s refresh, stale indicator, clear on disconnect, mobile overflow. Not a physical RouterOS test.');
  await send('Page.close');ws.close();
})().catch(e=>{console.error(e);process.exit(1);});
