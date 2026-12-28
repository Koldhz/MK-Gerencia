const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function app() {
  const nodes = {};
  const context = vm.createContext({
    document: {querySelector: key => {
      if (key === '#client-results') return null;
      return nodes[key] ||= {innerHTML:'',textContent:'',style:{},classList:{toggle(){}},showModal(){},close(){},addEventListener(){},replaceChildren(){}};
    },querySelectorAll(){return [];},addEventListener(){}},
    localStorage:{getItem(){return null;},setItem(){}},
    location:{hash:''},window:{addEventListener(){}},
    crypto:require('node:crypto').webcrypto, URLSearchParams, setTimeout(){},clearTimeout(){},setInterval(){},
    fetch:async()=>({ok:false,status:401,json:async()=>({error:'No session'})}), AbortSignal, console
  });
  vm.runInContext(fs.readFileSync('web/features.js','utf8'),context);
  vm.runInContext(fs.readFileSync('web/management.js','utf8'),context);
  vm.runInContext(fs.readFileSync('web/operations.js','utf8'),context);
  vm.runInContext(fs.readFileSync('web/app.js','utf8'),context);
  return {nodes,run:code=>vm.runInContext(code,context)};
}
test('startup is empty, no seeded counts or clients',()=>{const a=app();assert.equal(a.run('state.clients.length'),0);assert.equal(a.run('state.plans.length'),0);assert.match(a.nodes['#main'].innerHTML,/Não conectado/);assert.ok(!a.nodes['#main'].innerHTML.includes('140'));});
test('missing connection renders no fabricated empty total',()=>{const a=app();assert.match(a.run('stats()'),/<strong>—<\/strong>/);});
test('actual snapshot replaces state and escapes client text',()=>{const a=app();a.run("acceptSnapshot({source:'routeros',clients:[{id:'*1',name:'<img src=x>',login:'test',plan:'fiber',status:'online',online:true,ip:'10.0.0.2'}],plans:[],logs:[],resource:{},warnings:[]})");const html=a.run('table(state.clients)');assert.ok(!html.includes('<img'));assert.ok(html.includes('&lt;img'));assert.equal(a.run('state.clients.length'),1);});
test('non RouterOS source cannot populate the dashboard',()=>{const a=app();assert.throws(()=>a.run("acceptSnapshot({source:'demo',clients:[],plans:[],logs:[]})"),/inválida/);});
test('disconnect clears all real data',()=>{const a=app();a.run("acceptSnapshot({source:'routeros',clients:[{}],plans:[],logs:[],resource:{},warnings:[]});clearLive()");assert.equal(a.run('state.clients.length'),0);assert.equal(a.run('liveSnapshot'),null);});
test('all screens are read-only and available while disconnected',()=>{const a=app();for(const code of ['overview()','plansPage()','logsPage()','routersPage()','clientsPage()'])assert.ok(a.run(code).length>100);assert.ok(!a.run('clientsPage()').includes('Novo cliente'));assert.ok(!a.run('plansPage()').includes('Novo plano'));});
test('client UI omits VLAN',()=>{const a=app();assert.ok(!a.run('clientsPage()').includes('PON'));});
test('status cards link to filtered lists',()=>{const a=app();for(const href of ['#clientes','#online','#clientes?status=offline','#clientes?status=bloqueado'])assert.ok(a.run('stats()').includes(`href="${href}"`));});
test('recent ordering keeps missing history at end',()=>{const a=app();a.run("filter='offline'");assert.deepEqual(JSON.parse(a.run("JSON.stringify(newestFirst([{login:'old',disconnectedAt:'2026-01-01'},{login:'unknown'},{login:'new',disconnectedAt:'2026-02-01'}]).map(c=>c.login))")),['new','old','unknown']);});

test('router script uses exact IP SAN and restricted TLS service',()=>{const a=app();const r=JSON.parse(a.run("JSON.stringify(buildRouterScript({host:'10.80.0.2',source:'10.80.0.1',port:8729,password:'Synthetic-Api9!',enableApi:true},'abcd1234'))"));assert.match(r.script,/subject-alt-name="IP:10\.80\.0\.2"/);assert.match(r.script,/address=10\.80\.0\.1\/32 tls-version=only-1\.2/);assert.ok(r.script.indexOf('API-SSL ja esta ativa')<r.script.indexOf('/certificate add'));assert.ok(!r.script.includes('export-passphrase'));assert.ok(!r.script.includes('/ip firewall'));assert.match(r.script,/file-name="mk-ca-abcd1234"/);});
test('certificate-only script never changes services',()=>{const a=app();const s=a.run("buildRouterScript({host:'10.80.0.2',source:'10.80.0.1',port:8729,enableApi:false},'abcd1234').script");assert.ok(!s.includes('/ip service'));assert.match(s,/\/certificate export-certificate/);});
test('router script rejects command injection and broad or local addresses',()=>{const a=app();for(const host of ['10.0.0.1; /system reboot','10.0.0.1/24','127.0.0.1','0.0.0.0','169.254.169.254','224.0.0.1','256.1.1.1','010.1.1.1'])assert.throws(()=>a.run(`buildRouterScript({host:${JSON.stringify(host)},source:'10.0.0.2',port:8729},'abcd1234')`));assert.throws(()=>a.run("buildRouterScript({host:'10.0.0.1',source:'0.0.0.0/0',port:8729},'abcd1234')"));assert.throws(()=>a.run("buildRouterScript({host:'10.0.0.1',source:'10.0.0.2',port:65536},'abcd1234')"));});

test('built-in plans filtered from snapshots',()=>{const a=app();a.run("acceptSnapshot({source:'routeros',clients:[],plans:[{name:'default'},{name:'default-encryption'},{name:'Fiber'}],logs:[]})");assert.equal(a.run('state.plans.length'),1);});
test('generator escapes RouterOS expansion and avoids unsupported certificate argument',()=>{const a=app();const s=a.run(`buildRouterScript({host:'10.80.0.2',source:'10.80.0.1',port:8729,password:'Synthetic-$Api9!'},'abcd1234').script`);assert.ok(s.includes('\\$Api'));assert.ok(!s.includes('digest-algorithm'));assert.ok(s.includes('policy=read,write,api,sensitive'));assert.ok(s.includes('/user add'));});
test('uptime ordering puts offline last in both directions',()=>{const a=app();a.run("state.clients=[{login:'short',online:true,uptime:'2m'},{login:'offline',online:false},{login:'long',online:true,uptime:'1d02:00:00'}]");a.run("sortOrder='longest'");assert.equal(a.run('newestFirst(state.clients)[0].login'),'long');a.run("sortOrder='shortest'");assert.equal(a.run('newestFirst(state.clients)[0].login'),'short');assert.equal(a.run('newestFirst(state.clients)[2].login'),'offline');});
test('traffic never fabricates zero and log severity uses exact topics',()=>{const a=app();assert.equal(a.run('formatRate(null)'),'—');assert.equal(a.run('formatRate(0)'),'0 bps');assert.equal(a.run("logSeverity('pppoe,error')"),'error');assert.equal(a.run("logSeverity('errorless,info')"),'info');});


test('sorting offers two nonduplicated choices',()=>{const a=app();const html=a.run('clientsPage()');assert.ok(!html.includes('value="recent"'));assert.ok(html.includes('Conexões recentes'));assert.ok(html.includes('Mais tempo conectado'));});
test('V6 and V7 scripts guard version and preserve password literals',()=>{const a=app();const data={host:'10.80.0.2',source:'10.80.0.1',port:8729,password:require('node:crypto').randomBytes(12).toString('hex')+'Az9! /user group /ip service'};for(const version of ['6','7']){const r=JSON.parse(a.run(`JSON.stringify(buildRouterScript(${JSON.stringify({...data,version})},'abcd1234'))`));assert.ok(r.script.includes(`!= "${version}."`));assert.ok(r.script.includes(data.password));assert.ok(r.script.includes(version==='7'?'/user/group add':'/user group add'));assert.ok(r.script.indexOf('Versao diferente')<r.script.indexOf('/certificate add'));}assert.throws(()=>a.run(`buildRouterScript(${JSON.stringify({...data,version:'8'})},'abcd1234')`));});

test('permission repair scopes user and preserves service credentials',()=>{const a=app();for(const version of ['6','7']){const s=a.run(`buildPermissionScript('mk-gerencia','${version}','abcd1234')`);assert.ok(s.includes('policy=read,write,api,sensitive'));assert.ok(s.includes('[:pick $oldGroup 0 3]'));assert.ok(!s.includes('password='));assert.ok(!s.includes('/certificate'));assert.ok(!s.includes('/ip service'));}assert.throws(()=>a.run("buildPermissionScript('admin','6','abcd1234')"));assert.throws(()=>a.run("buildPermissionScript('bad;reboot','6','abcd1234')"));});
