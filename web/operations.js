'use strict';
// DHCP, monitoring, history, alerts, reports, audit and backup screens.
let selectedRouter='',openAlerts=0,dhcpQuery='',dhcpFilter='',historySearch='',historyKind='sessions',historyDays='7',listPage=1;
const many=()=>(liveSnapshot?.routers||[]).length>1;
const when=value=>{const date=new Date(typeof value==='number'?value*1000:value);return value&&Number.isFinite(date.getTime())?date.toLocaleString('pt-BR'):'—';};
const durationText=seconds=>{if(!Number.isFinite(seconds)||seconds<0)return '—';const d=Math.floor(seconds/86400),h=Math.floor(seconds%86400/3600),m=Math.floor(seconds%3600/60);return [d&&d+'d',h&&h+'h',(m||(!d&&!h))&&m+'min'].filter(Boolean).join(' ');};
const alertNames={queda:'Queda coletiva',coleta:'MikroTik sem resposta','dhcp-capacidade':'Pool de endereços quase cheio',cpu:'CPU alta','interface-inativa':'Interface sem link','interface-saturada':'Interface saturada'};
const eventNames={'dhcp-novo':'Novo equipamento','dhcp-ativo':'DHCP ativo','dhcp-inativo':'DHCP inativo','dhcp-ip':'IP alterado',reinicio:'Reinício'};
const actionNames={'client-create':'Criar cliente','client-plan':'Trocar plano','client-update':'Editar cliente','client-delete':'Apagar cliente','client-disconnect':'Derrubar conexão','client-password':'Consultar senha PPPoE','plan-create':'Criar plano','plan-update':'Editar plano','plan-delete':'Apagar plano','dhcp-reserve':'Reservar IP','dhcp-create':'Criar reserva','dhcp-update':'Editar reserva','dhcp-remove':'Remover reserva','mikrotik-salvar':'Salvar conexão','mikrotik-remover':'Remover MikroTik','mikrotik-renomear':'Renomear MikroTik','alertas-silenciar':'Silenciar alertas','backup-criar':'Criar backup','backup-baixar':'Baixar backup','backup-apagar':'Apagar backup','backup-enviar':'Enviar backup','backup-restaurar':'Restaurar backup','backup-senha':'Definir senha dos backups','usuario-create':'Criar usuário','usuario-update':'Editar usuário','usuario-delete':'Apagar usuário','senha-propria':'Trocar a própria senha','provedor-nome':'Nome do provedor','interface-trafego':'Interface de tráfego','interface-monitorar':'Monitorar interface','interface-ignorar':'Parar de monitorar','limites-alterar':'Alterar limites','dominio-configurar':'Configurar domínio'};

function viewOf(snapshot){
  if(!selectedRouter||!snapshot.routers)return snapshot;
  const id=Number(selectedRouter),mine=list=>(list||[]).filter(item=>item.router===id),info=snapshot.routers.find(r=>r.id===id);
  if(!info){selectedRouter='';return snapshot;}
  const clients=mine(snapshot.clients),dhcp=snapshot.dhcp||{};
  return {...snapshot,clients,plans:mine(snapshot.plans),logs:mine(snapshot.logs),resource:info.resource||{},traffic:info.traffic,sessionsCount:clients.reduce((sum,c)=>sum+(c.sessionCount||0),0),
    dhcp:{...dhcp,leases:mine(dhcp.leases),servers:mine(dhcp.servers),pools:mine(dhcp.pools)}};
}
function paintRouterSelect(){
  const select=$('#router-select');if(!select||!deployment)return;
  select.hidden=!many();if(!many())return;
  const options='<option value="">Todos os MikroTiks</option>'+liveSnapshot.routers.map(r=>`<option value="${r.id}">${esc(r.name)}${r.site?' · '+esc(r.site):''}${r.error?' (sem coleta)':''}</option>`).join('');
  if(select.dataset.options!==options&&document.activeElement!==select){select.innerHTML=options;select.dataset.options=options;}
  select.value=selectedRouter;
}
function routerField(selected=''){
  if(!many())return '';
  return `<label class="field">MikroTik<select name="router" required>${liveSnapshot.routers.map(r=>`<option value="${r.id}" ${String(r.id)===String(selected||selectedRouter)?'selected':''}>${esc(r.name)}</option>`).join('')}</select></label>`;
}
const routerTag=item=>many()&&item.routerName?`<small>${esc(item.routerName)}</small>`:'';
const daysSelect=(id,value)=>`<select id="${id}" aria-label="Período">${[['1','Último dia'],['7','7 dias'],['30','30 dias'],['90','90 dias']].map(([n,text])=>`<option value="${n}" ${n===String(value)?'selected':''}>${text}</option>`).join('')}</select>`;
const pager=more=>listPage>1||more?`<div class="table-foot"><span>Página ${listPage}</span><div><button class="row-button" data-list-page="-1" aria-label="Página anterior" ${listPage===1?'disabled':''}>←</button><button class="row-button" data-list-page="1" aria-label="Próxima página" ${more?'':'disabled'}>→</button></div></div>`:'';
const simpleTable=(heads,rows,empty)=>rows.length?`<div class="table-scroll"><table class="data-table"><thead><tr>${heads.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(cells=>`<tr>${cells.map((cell,i)=>`<td data-label="${heads[i]}">${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:`<div class="empty">${empty}</div>`;

// DHCP -------------------------------------------------------------------
const leaseMatches=(lease,text)=>[lease.ip,lease.mac,lease.hostname,lease.comment].some(v=>String(v||'').toLocaleLowerCase('pt-BR').includes(text.toLocaleLowerCase('pt-BR')));
function leaseTable(leases){
  return simpleTable(['EQUIPAMENTO','IP','SERVIDOR','SITUAÇÃO','VALIDADE','AÇÕES'],leases.map(l=>[
    `<strong>${esc(l.comment||l.hostname||'Sem nome')}</strong><small>${esc(l.mac||'—')}</small>${routerTag(l)}`,esc(l.ip||'—')+(l.reservedIp&&l.reservedIp!==l.ip?`<small>Reservado: ${esc(l.reservedIp)}</small>`:''),esc(l.server||'todos'),
    `<span class="badge ${l.online?'online':'offline'}">${l.online?'● Ativo':'Inativo'}</span><small>${l.dynamic?'Dinâmico':'Reservado'}</small>`,esc(l.online?l.expires||'—':l.lastSeen?'Visto há '+l.lastSeen:'—'),
    `<div class="row-actions">${deployment?`<button class="row-button" data-diagnose="${esc(l.id)}" data-kind="dhcp">Diagnóstico</button>`:''}${isAdmin()?(l.dynamic?`<button class="row-button" data-lease-reserve="${esc(l.id)}">Reservar IP</button>`:`<button class="row-button" data-lease-edit="${esc(l.id)}">Editar</button><button class="row-button danger-text" data-lease-remove="${esc(l.id)}">Remover reserva</button>`):''}</div>`]),'Nenhum equipamento encontrado.');
}
function dhcpPage(){
  const dhcp=state.dhcp||{leases:[],pools:[]};
  return heading('DHCP','Equipamentos que recebem IP automaticamente.',isAdmin()&&ready()?'<button class="primary" data-lease-create="1">+ Criar reserva</button>':'')+
    (dhcp.pools.length?`<div class="pools">${dhcp.pools.map(p=>{const pct=p.total?Math.round(p.used/p.total*100):0;return `<section class="panel pool"><strong>${esc(p.name)}</strong>${routerTag(p)}<meter min="0" max="100" high="80" value="${pct}">${pct}%</meter><small>${p.used} de ${p.total} endereços em uso (${pct}%)</small></section>`;}).join('')}</div>`:'')+
    `<section class="panel"><div class="toolbar"><input id="dhcp-search" type="search" placeholder="Buscar nome, IP ou MAC…" aria-label="Buscar equipamentos" value="${esc(dhcpQuery)}"><select id="dhcp-filter" aria-label="Filtrar equipamentos"><option value="">Todos</option><option value="online">Ativos</option><option value="static">Reservados</option></select></div><div id="dhcp-results"></div></section>`;
}
function updateDhcp(){
  if(!ready()){$('#dhcp-results').innerHTML=disconnected();return;}
  if(!state.dhcp?.available){$('#dhcp-results').innerHTML='<div class="empty">O MikroTik não forneceu os dados de DHCP. Confira as permissões do usuário da API.</div>';return;}
  const list=state.dhcp.leases.filter(l=>(!dhcpFilter||(dhcpFilter==='online'?l.online:!l.dynamic))&&leaseMatches(l,dhcpQuery)),pages=Math.max(1,Math.ceil(list.length/25));
  listPage=Math.min(listPage,pages);$('#dhcp-filter').value=dhcpFilter;
  $('#dhcp-results').innerHTML=leaseTable(list.slice((listPage-1)*25,listPage*25))+pager(listPage<pages);
}
function leaseEditor(id){
  const lease=id&&state.dhcp.leases.find(l=>l.id===id);
  actionDialog(lease?'Editar reserva':'Criar reserva',(lease?`<p>${esc(lease.mac)}</p>`:routerField()+editField('MAC do equipamento','mac')+`<label class="field">Servidor DHCP<select name="server" required>${[...new Set(state.dhcp.servers.map(s=>s.name))].map(name=>`<option>${esc(name)}</option>`).join('')}</select></label>`)+
    editField('IP reservado','address',lease?.reservedIp||lease?.ip||'')+editField('Nome / observação','comment',lease?.comment||'','text',false)+'<p class="note">O painel confere no MikroTik se o IP já está em uso antes de salvar.</p>',
    async data=>{data.action=lease?'dhcp-update':'dhcp-create';if(lease)data.id=lease.id;await changeRouter(data);});
}

// Diagnosis --------------------------------------------------------------
async function diagnose(id,kind='',ping=false){
  const item=kind==='dhcp'?state.dhcp.leases.find(l=>l.id===id):state.clients.find(c=>c.id===id);if(!item)return;
  if(!$('#dialog').open)openDialog('Diagnóstico','<p id="diagnosis">Consultando…</p>');
  else{$('#dialog-title').textContent='Diagnóstico';$('#fields').innerHTML='<p id="diagnosis">Consultando…</p>';$('#edit-form .primary').hidden=true;}
  try{
    const d=await apiRequest('api/diagnostic',{id,kind,ping});if(!$('#diagnosis'))return;
    const line=(name,value)=>`<div class="details"><span>${name}</span><b>${value}</b></div>`;
    const pingText=!d.ping?'Não executado':!d.ping.available?'Sem permissão. O grupo da API precisa da política test.':d.ping.received?`${d.ping.received} de ${d.ping.sent} respostas (${esc(d.ping.times.join(', '))})`:`Sem resposta em ${d.ping.sent} tentativas`;
    $('#fields').innerHTML=(d.stale?'<div class="warning">A última coleta falhou. Os dados abaixo podem estar desatualizados.</div>':'')+
      line('Cliente',esc(item.login||item.comment||item.hostname||item.mac))+line('Situação na última coleta',(kind==='dhcp'?item.online:item.online)?'Com conexão ativa':item.status==='bloqueado'?'Bloqueado':'Sem conexão ativa')+line('Última coleta',esc(when(d.fetchedAt)))+
      line('MikroTik',esc(d.router)+(d.site?' · '+esc(d.site):''))+line(kind==='dhcp'?'Servidor DHCP':'Interface',esc(d.interface||'Não informada'))+line('IP',esc(item.ip||'—'))+line('MAC',esc(d.mac||'—'))+
      (kind==='dhcp'?'':line('Tempo conectado',esc(item.online?item.uptime:'—'))+line('Plano',esc(planName(item.plan)))+line('Limite do plano',esc(d.planRate||'Não definido'))+line('Limite aplicado agora',esc(d.queue||'Não identificado'))+line('Desconexões em 30 dias',d.disconnections))+
      line('Ping',pingText)+'<p class="note">Muitos roteadores bloqueiam ping. Falta de resposta não prova que o cliente está sem internet. O limite não é a velocidade medida.</p>'+
      (item.online&&item.ip?`<button class="secondary" type="button" data-diagnose="${esc(id)}" data-kind="${esc(kind)}" data-ping="1">Testar ping</button>`:'')+
      (d.sessions.length?'<h3>Últimas conexões</h3>'+sessionTable(d.sessions,false):'')+(d.logs.length?`<h3>Logs relacionados</h3>${simpleTable(['HORÁRIO','EVENTO'],d.logs.map(l=>[esc(l.time),esc(l.message)]),'')}`:'');
  }catch(error){if($('#diagnosis'))$('#diagnosis').textContent=error.message;}
}

// Monitoring -------------------------------------------------------------
function monitoringPage(){return heading('Monitoramento','Saúde dos MikroTiks e das interfaces.')+'<div id="monitoring">Carregando…</div>';}
async function loadMonitoring(){
  const target=$('#monitoring');if(!target)return;if(!ready()){target.innerHTML=`<section class="panel">${disconnected()}</section>`;return;}
  try{
    const extra=deployment?await apiRequest('api/monitoring'):{routers:{}};if(!target.isConnected)return;
    const routers=(liveSnapshot.routers||[{id:0,name:'MikroTik',resource:liveSnapshot.resource,health:liveSnapshot.health,interfaces:liveSnapshot.interfaces,fetchedAt:liveSnapshot.fetchedAt}]).filter(r=>!selectedRouter||String(r.id)===selectedRouter);
    target.innerHTML=routers.map(r=>{
      const info=extra.routers[r.id]||{monitored:{},peaks:{},usage:{}},health=r.health||{},pct=v=>v===null||v===undefined?'—':Math.round(v)+'%';
      return `<section class="panel"><div class="panel-head"><h2>${esc(r.name)}${r.site?' · '+esc(r.site):''}</h2><span class="badge ${r.error?'bloqueado':'online'}">${r.error?'Sem coleta':'● Respondendo'}</span></div>${r.error?`<div class="warning">${esc(r.error)}</div>`:''}
        <div class="health-row"><span>Modelo<b>${esc(r.resource?.['board-name']||'—')}</b></span><span>RouterOS<b>${esc(r.resource?.version||'—')}</b></span><span>Ligado há<b>${esc(r.resource?.uptime||'—')}</b></span><span>CPU agora<b>${pct(health.cpu)}</b><small>Pico 24 h: ${pct(info.usage.cpu_peak)}</small></span><span>Memória em uso<b>${pct(health.memory)}</b></span><span>Última coleta<b>${esc(when(r.fetchedAt))}</b></span></div>
        ${simpleTable(['INTERFACE','LINK','RECEBENDO','ENVIANDO','PICO 24 H','ERROS / DESCARTES',''],(r.interfaces||[]).map(i=>{const capacity=info.monitored[i.name],peak=info.peaks[i.name],watched=capacity!==undefined;return [
          `<strong>${esc(i.name)}</strong><small>${esc(i.comment||i.type)}</small>`,`<span class="badge ${i.running?'online':'offline'}">${i.disabled?'Desativada':i.running?'● Ativo':'Sem link'}</span>`,formatRate(i.rx_bps),formatRate(i.tx_bps),
          peak?`${formatRate(peak.rx_peak)} / ${formatRate(peak.tx_peak)}`:'—',`${i.errors} / ${i.drops}`,isAdmin()?`<button class="row-button" data-monitor="${esc(i.name)}" data-router="${r.id}" data-watched="${watched?1:0}" data-capacity="${capacity||0}">${watched?'Monitorada'+(capacity?` · ${capacity} Mbps`:''):'Monitorar'}</button>`:watched?'Monitorada':''];}),'Nenhuma interface informada.')}</section>`;}).join('');
  }catch(error){if(target.isConnected)target.textContent=error.message;}
}
function monitorEditor(d){
  const watched=d.watched==='1';
  actionDialog('Monitorar '+d.monitor,`<label class="field">Situação<select name="enabled"><option value="true">Monitorar</option><option value="false">Não monitorar</option></select></label>`+editField('Capacidade do link em Mbps (0 = não avisar saturação)','capacity',d.capacity,'number')+'<p class="note">O painel guarda o histórico de tráfego e avisa se a interface ficar sem link ou saturada.</p>',
    async data=>{await apiRequest('api/monitor',{router:Number(d.router),interface:d.monitor,enabled:data.enabled==='true',capacity:Number(data.capacity)});toast(data.enabled==='true'?'Interface monitorada.':'Monitoramento removido.');void loadMonitoring();});
  $('#fields [name=enabled]').value='true';if(!watched)$('#fields [name=enabled]').closest('label').hidden=true;
}

// Alerts -----------------------------------------------------------------
function alertsPage(){return heading('Alertas','Quedas coletivas e problemas de capacidade ou coleta.',isAdmin()?'<button class="secondary" data-limits="1">Ajustar limites</button>':'')+'<section class="panel" id="alerts-list">Carregando…</section>';}
async function loadAlerts(){
  if(!deployment)return;
  try{
    const data=await apiRequest('api/alerts');openAlerts=data.open;paintAlerts();const target=$('#alerts-list');if(!target)return;
    const list=data.alerts.filter(a=>!selectedRouter||String(a.router_id)===selectedRouter);
    target.innerHTML=list.length?list.map(a=>`<article class="alert-row ${a.end?'closed':''}"><div><strong>${esc(alertNames[a.kind]||a.kind)}${a.scope?' · '+esc(a.scope):''}</strong> <span class="badge ${a.end?'online':'bloqueado'}">${a.end?'Resolvido':a.silenced?'Em andamento (silenciado)':'Em andamento'}</span><small>${esc(a.routerName)} · início ${esc(when(a.start))}${a.end?` · fim ${esc(when(a.end))} · durou ${durationText(a.end-a.start)}`:''}</small><p>${esc(a.detail)}</p>${a.affected?`<details><summary>${a.affected} clientes afetados, ${a.recovered} de volta</summary><p>${a.members.slice(0,200).map(esc).join(', ')}</p></details>`:''}</div></article>`).join(''):'<div class="empty">Nenhum alerta nos últimos 30 dias.</div>';
  }catch(error){if($('#alerts-list'))$('#alerts-list').textContent=error.message;}
}
function paintAlerts(){const link=openAlerts||deployment?document.querySelector('#nav a[href="#alertas"]'):null;if(!link)return;let badge=link.querySelector('.nav-count');if(!badge){badge=document.createElement('b');badge.className='nav-count';link.append(badge);}badge.textContent=openAlerts;badge.hidden=!openAlerts;}
const limitFields=[['interval','Intervalo da coleta em segundos'],['retention_days','Guardar histórico por (dias)'],['outage_min','Queda coletiva: mínimo de clientes'],['outage_pct','Queda coletiva: mínimo em % dos conectados'],['dhcp_pct','Avisar pool com uso acima de (%)'],['cpu_pct','Avisar CPU acima de (%)'],['interface_pct','Avisar interface acima de (% da capacidade)']];
async function limitsEditor(){
  try{const {settings}=await apiRequest('api/operations/settings');actionDialog('Coleta e limites',limitFields.map(([key,text])=>editField(text,key,settings[key],'number')).join('')+'<p class="note">Quedas mais curtas que o intervalo da coleta podem não aparecer.</p>',async data=>{await apiRequest('api/operations/settings',Object.fromEntries(Object.entries(data).map(([k,v])=>[k,Number(v)])));toast('Limites salvos.');});}catch(error){toast(error.message);}
}

// History and audit ------------------------------------------------------
function sessionTable(rows,names=true){return simpleTable([...(names?['LOGIN']:[]),'CONECTOU','DESCONECTOU','DURAÇÃO','IP'],rows.map(s=>[...(names?[`<strong>${esc(s.login)}</strong>${routerTag(s)}`]:[]),esc(when(s.started)),s.ended?esc(when(s.ended))+(s.certain?'':'<small>Horário aproximado: houve período sem coleta</small>'):'<span class="badge online">● Conectado</span>',durationText((s.ended||Date.now()/1000)-s.started),esc(s.ip||'—')]),'Nenhuma conexão observada no período.');}
function historyPage(){return heading('Histórico','O que o painel observou, mesmo com o navegador fechado.')+`<section class="panel"><div class="toolbar"><input id="history-search" type="search" placeholder="Login, IP ou MAC exato…" aria-label="Buscar no histórico" value="${esc(historySearch)}"><select id="history-kind" aria-label="Tipo de histórico"><option value="sessions">Conexões PPPoE</option><option value="events" ${historyKind==='events'?'selected':''}>Mudanças DHCP e reinícios</option></select>${daysSelect('history-days',historyDays)}</div><div id="history-results">Carregando…</div></section>`;}
async function loadHistory(){
  const target=$('#history-results');if(!target)return;$('#history-search').hidden=historyKind==='events';
  try{
    const data=await apiRequest('api/history?'+new URLSearchParams({kind:historyKind,search:historySearch,days:historyDays,page:listPage,router:selectedRouter||0}));if(!target.isConnected)return;
    target.innerHTML=(data.gaps.length?`<div class="warning">Períodos sem coleta: ${data.gaps.slice(0,3).map(g=>`${esc(g.routerName)}, ${esc(when(g.start))} até ${esc(when(g.end))}`).join('; ')}${data.gaps.length>3?` e mais ${data.gaps.length-3}`:''}. O que ocorreu neles pode não aparecer.</div>`:'')+
      (historyKind==='events'?simpleTable(['HORÁRIO','EVENTO','EQUIPAMENTO','DETALHE'],data.rows.map(e=>[esc(when(e.time)),esc(eventNames[e.kind]||e.kind),`<strong>${esc(e.subject)}</strong>${routerTag(e)}`,esc(e.detail)]),'Nenhuma mudança no período.'):sessionTable(data.rows))+pager(data.more);
  }catch(error){if(target.isConnected)target.textContent=error.message;}
}
function auditPage(){return heading('Registro de ações','Quem fez o quê no painel. Senhas nunca são registradas.')+`<section class="panel"><div class="toolbar"><input id="audit-search" type="search" placeholder="Operador, alvo ou MikroTik…" aria-label="Buscar ações" value="${esc(historySearch)}">${daysSelect('audit-days',historyDays)}</div><div id="audit-results">Carregando…</div></section>`;}
async function loadAudit(){
  const target=$('#audit-results');if(!target)return;
  try{const data=await apiRequest('api/audit?'+new URLSearchParams({search:historySearch,days:historyDays,page:listPage}));if(!target.isConnected)return;
    target.innerHTML=simpleTable(['HORÁRIO','OPERADOR','AÇÃO','ALVO','RESULTADO'],data.rows.map(a=>[esc(when(a.time)),`<strong>${esc(a.username)}</strong><small>${a.role==='admin'?'Administrador':a.role==='technician'?'Técnico':esc(a.role)}</small>`,esc(actionNames[a.action]||a.action),esc(a.target||'—')+(a.router?`<small>${esc(a.router)}</small>`:''),`<span class="badge ${a.result==='ok'?'online':'bloqueado'}">${a.result==='ok'?'Concluído':a.result==='erro'?'Recusado':'Não confirmado'}</span>${a.detail?`<small>${esc(a.detail)}</small>`:''}`]),'Nenhuma ação registrada no período.')+pager(data.more);
  }catch(error){if(target.isConnected)target.textContent=error.message;}
}

// Reports ----------------------------------------------------------------
function reportsPage(){return heading('Relatórios','Resumo da operação para consulta ou planilha.')+`<div class="toolbar panel">${daysSelect('report-days',historyDays)}${[['acessos','Clientes agora'],['desconexoes','Desconexões'],['quedas','Alertas e quedas'],...(isAdmin()?[['operacoes','Registro de ações']]:[])].map(([name,text])=>`<a class="secondary" data-report="${name}" href="api/reports/${name}.csv?days=${historyDays}" download>${text} (CSV)</a>`).join('')}</div><div id="report-results">Carregando…</div>`;}
async function loadReports(){
  const target=$('#report-results');if(!target)return;document.querySelectorAll('[data-report]').forEach(a=>{a.href=`api/reports/${a.dataset.report}.csv?days=${historyDays}`;});
  try{const d=await apiRequest('api/reports?days='+historyDays);if(!target.isConnected)return;const block=(title,html)=>`<section class="panel"><div class="panel-head"><h2>${title}</h2></div>${html}</section>`;
    target.innerHTML=block('Acessos PPPoE por MikroTik',simpleTable(['MIKROTIK','ONLINE','OFFLINE','COLETA'],d.acessos.map(r=>[`<strong>${esc(r.mikrotik)}</strong><small>${esc(r.local)}</small>`,r.online??'—',r.offline??'—',esc(when(r.coleta))]),'Nenhum MikroTik conectado.'))+
      block('Clientes com mais desconexões',simpleTable(['LOGIN','DESCONEXÕES','ÚLTIMA'],d.desconexoes.map(r=>[`<strong>${esc(r.login)}</strong><small>${esc(r.mikrotik||'')}</small>`,r.desconexoes+(r.em_periodo_sem_coleta?`<small>${r.em_periodo_sem_coleta} em período sem coleta</small>`:''),esc(when(r.ultima))]),'Nenhuma desconexão observada no período.'))+
      block('Alertas e quedas',simpleTable(['INÍCIO','TIPO','AFETADOS','DURAÇÃO'],d.quedas.map(r=>[esc(when(r.inicio)),`<strong>${esc(alertNames[r.tipo]||r.tipo)}</strong><small>${esc([r.mikrotik,r.ponto_comum].filter(Boolean).join(' · '))}</small>`,r.afetados||'—',r.fim?durationText(r.fim-r.inicio):'Em andamento']),'Nenhum alerta no período.'));
  }catch(error){if(target.isConnected)target.textContent=error.message;}
}

// Backup -----------------------------------------------------------------
function backupPage(){return heading('Backup','Cópia protegida das contas, conexões e histórico do painel.')+'<div id="backup-area">Carregando…</div>';}
async function loadBackup(){
  const target=$('#backup-area');if(!target)return;
  try{const d=await apiRequest('api/backup');if(!target.isConnected)return;
    target.innerHTML=`<section class="panel"><div class="panel-head"><h2>Fazer backup</h2><span class="badge ${d.passphrase?'online':'bloqueado'}">${d.passphrase?'Senha definida':'Defina a senha'}</span></div><div class="connection-form"><p>O arquivo é cifrado com a senha dos backups. <b>Sem essa senha não há como restaurar.</b> Guarde-a fora da VM e baixe uma cópia do arquivo.</p><div class="actions-wrap"><button class="primary" data-backup="create" ${d.passphrase?'':'disabled'}>Criar backup agora</button><button class="secondary" data-backup="passphrase">${d.passphrase?'Trocar senha dos backups':'Definir senha dos backups'}</button><button class="secondary" data-backup="schedule" ${d.passphrase?'':'disabled'}>${d.settings.backup_hours?`Automático a cada ${d.settings.backup_hours} h`:'Agendar'}</button><label class="secondary upload-button">Enviar arquivo<input type="file" id="backup-file" accept=".mkb"></label></div><p id="backup-progress" role="status"></p><p class="note">Este backup não inclui a configuração do MikroTik, o domínio nem os certificados da VM.</p></div></section>
      <section class="panel"><div class="panel-head"><h2>Arquivos na VM</h2></div>${simpleTable(['ARQUIVO','DATA','TAMANHO','AÇÕES'],d.files.map(f=>[`<strong>${esc(f.name)}</strong>`,esc(when(f.time)),Math.max(1,Math.round(f.size/1024))+' KB',`<div class="row-actions"><a class="row-button" href="api/backup/file/${esc(f.name)}" download>Baixar</a><button class="row-button" data-backup="restore" data-name="${esc(f.name)}">Restaurar</button><button class="row-button danger-text" data-backup="delete" data-name="${esc(f.name)}">Apagar</button></div>`]),'Nenhum backup criado.')}</section>`;
  }catch(error){if(target.isConnected)target.textContent=error.message;}
}
async function uploadBackup(file){
  const progress=$('#backup-progress'),size=15000;
  try{if(file.size>32*1024*1024)throw Error('O arquivo passa de 32 MB.');const bytes=new Uint8Array(await file.arrayBuffer());
    for(let offset=0;offset<bytes.length;offset+=size){await apiRequest('api/backup/upload',{offset,data:btoa(String.fromCharCode(...bytes.subarray(offset,offset+size))),last:offset+size>=bytes.length});if(progress.isConnected)progress.textContent=`Enviando ${Math.min(100,Math.round((offset+size)/bytes.length*100))}%`;}
    toast('Arquivo enviado. Clique em Restaurar para conferir o conteúdo.');void loadBackup();
  }catch(error){if(progress.isConnected)progress.textContent=error.message;}
}
function restoreDialog(name){
  let checked=false;
  openDialog('Restaurar backup',`<p>${esc(name)}</p>`+editField('Senha deste backup','passphrase','','password')+'<div id="restore-summary"></div>',()=>{});
  const button=$('#edit-form .primary');button.textContent='Conferir arquivo';
  $('#edit-form').onsubmit=async event=>{event.preventDefault();if(button.disabled)return;button.disabled=true;$('#form-error').textContent='';
    try{const data=Object.fromEntries(new FormData(event.target));
      if(!checked){const {summary:s}=await apiRequest('api/backup/check',{name,passphrase:data.passphrase});checked=true;$('#fields [name=passphrase]').readOnly=true;button.textContent='Restaurar';
        $('#restore-summary').innerHTML=`<div class="details"><span>Criado em</span><b>${esc(when(s.created))} (versão ${esc(s.app)})</b></div><div class="details"><span>Contas</span><b>${s.users}</b></div><div class="details"><span>MikroTiks</span><b>${esc(s.routers.join(', ')||'Nenhum')}</b></div><div class="details"><span>Conexões no histórico</span><b>${s.sessions}</b></div><div class="warning">As contas, conexões e o histórico atuais serão substituídos. Uma cópia do estado atual é salva antes, com esta mesma senha. Todos precisarão entrar novamente.</div>${editField('Digite RESTAURAR para confirmar','confirmation')}`;}
      else{await apiRequest('api/backup/restore',{name,...data});location.assign(new URL('login',document.baseURI));}
    }catch(error){$('#form-error').textContent=error.message;}finally{button.disabled=false;}};
}

// Router list ------------------------------------------------------------
function routerList(){
  if(!deployment||!liveSnapshot?.routers)return '';
  return `<section class="panel"><div class="panel-head"><h2>MikroTiks conectados</h2></div>${liveSnapshot.routers.map(r=>`<div class="user-row"><div><strong>${esc(r.name)}</strong><small>${esc(r.site||'Sem local informado')} · ${r.error?'Sem coleta':'Respondendo'}${r.silenced?` · alertas silenciados até ${esc(when(r.silencedUntil))}`:''}</small></div>${isAdmin()?`<div class="row-actions"><button class="secondary" data-router-rename="${r.id}">Nome e local</button><button class="secondary" data-router-silence="${r.id}">${r.silenced?'Reativar alertas':'Silenciar alertas'}</button><button class="secondary danger-text" data-router-remove="${r.id}">Remover</button></div>`:''}</div>`).join('')}</section>`;
}
function connectionTarget(){
  if(!deployment)return '';
  const routers=liveSnapshot?.routers||[];
  return `<div class="form-grid"><label class="field">Esta conexão é para<select name="router"><option value="new">Um novo MikroTik</option>${routers.map(r=>`<option value="${r.id}">Atualizar ${esc(r.name)}</option>`).join('')}</select></label><label class="field">Nome<input name="router_name" maxlength="60" placeholder="Ex.: CCR Centro"></label><label class="field">Local / POP<input name="router_site" maxlength="60" placeholder="Opcional"></label></div>`;
}
async function manageRouter(body,message){try{await apiRequest('api/routers/manage',body);toast(message);void refreshLive(true);}catch(error){toast(error.message);}}

const operationPages={dhcp:[dhcpPage,updateDhcp],monitoramento:[monitoringPage,loadMonitoring],alertas:[alertsPage,loadAlerts],historico:[historyPage,loadHistory],relatorios:[reportsPage,loadReports],registro:[auditPage,loadAudit],backup:[backupPage,loadBackup]};
document.addEventListener('click',async event=>{
  const button=event.target.closest('button');if(!button)return;const d=button.dataset;
  if(d.diagnose)void diagnose(d.diagnose,d.kind||'',d.ping==='1');
  if(d.leaseCreate)leaseEditor();if(d.leaseEdit)leaseEditor(d.leaseEdit);
  if(d.leaseReserve&&confirm('Reservar o IP atual para este equipamento?'))changeRouter({action:'dhcp-reserve',id:d.leaseReserve}).catch(error=>toast(error.message));
  if(d.leaseRemove&&confirm('Remover esta reserva? O equipamento pode receber outro IP.'))changeRouter({action:'dhcp-remove',id:d.leaseRemove,confirmed:true}).catch(error=>toast(error.message));
  if(d.monitor)monitorEditor(d);if(d.limits)void limitsEditor();
  if(d.listPage){listPage+=Number(d.listPage);operationPages[route]?.[1]();}
  if(d.routerRename){const r=liveSnapshot.routers.find(x=>String(x.id)===d.routerRename);actionDialog('Nome e local',editField('Nome','name',r.name)+editField('Local / POP','site',r.site,'text',false),async data=>{await apiRequest('api/routers/manage',{action:'rename',router:r.id,...data});toast('Salvo.');void refreshLive(true);});}
  if(d.routerSilence){const r=liveSnapshot.routers.find(x=>String(x.id)===d.routerSilence);if(r.silenced)void manageRouter({action:'silence',router:r.id,hours:0},'Alertas reativados.');else actionDialog('Silenciar alertas',editField('Por quantas horas? (até 168)','hours','2','number')+'<p class="note">Use durante manutenção. Os alertas continuam registrados, sem aviso no menu.</p>',async data=>{await apiRequest('api/routers/manage',{action:'silence',router:r.id,hours:Number(data.hours)});toast('Alertas silenciados.');void refreshLive(true);});}
  if(d.routerRemove){const r=liveSnapshot.routers.find(x=>String(x.id)===d.routerRemove);if(confirm(`Remover ${r.name} do painel? O histórico já observado é mantido. Nada é alterado no MikroTik.`))try{await apiRequest('api/connection/disconnect',{router:r.id});toast('MikroTik removido.');clearLive();void refreshLive(true);render();}catch(error){toast(error.message);}}
  if(d.backup==='passphrase')actionDialog('Senha dos backups',editField('Nova senha (12 caracteres ou mais)','passphrase','','password')+editField('Confirme a senha','confirmation','','password')+'<p class="note">Backups antigos continuam com a senha usada quando foram criados.</p>',async data=>{if(data.passphrase!==data.confirmation)throw Error('As senhas não coincidem.');await apiRequest('api/backup/passphrase',{passphrase:data.passphrase});toast('Senha definida.');void loadBackup();});
  if(d.backup==='schedule'){const {settings}=await apiRequest('api/operations/settings');actionDialog('Backup automático',editField('Fazer a cada quantas horas? (0 = desligado)','backup_hours',settings.backup_hours||24,'number')+editField('Quantos arquivos manter na VM','backup_keep',settings.backup_keep,'number')+'<p class="note">O arquivo fica na própria VM. Baixe uma cópia com frequência.</p>',async data=>{await apiRequest('api/operations/settings',{backup_hours:Number(data.backup_hours),backup_keep:Number(data.backup_keep)});toast('Agendamento salvo.');void loadBackup();});}
  if(d.backup==='create'){button.disabled=true;try{await apiRequest('api/backup/create',{});toast('Backup criado. Baixe uma cópia.');}catch(error){toast(error.message);}void loadBackup();}
  if(d.backup==='restore')restoreDialog(d.name);
  if(d.backup==='delete'&&confirm(`Apagar ${d.name}? Não é possível desfazer.`))try{await apiRequest('api/backup/delete',{name:d.name});void loadBackup();}catch(error){toast(error.message);}
});
document.addEventListener('input',event=>{
  if(event.target.id==='dhcp-search'){dhcpQuery=event.target.value;listPage=1;updateDhcp();}
  if(event.target.id==='history-search'||event.target.id==='audit-search'){historySearch=event.target.value;listPage=1;clearTimeout(loadHistory.timer);loadHistory.timer=setTimeout(()=>operationPages[route]?.[1](),350);}
});
document.addEventListener('change',event=>{
  const id=event.target.id;
  if(id==='router-select'){selectedRouter=event.target.value;state=viewOf(liveSnapshot);page=1;listPage=1;render();}
  if(id==='dhcp-filter'){dhcpFilter=event.target.value;listPage=1;updateDhcp();}
  if(id==='history-kind'){historyKind=event.target.value;listPage=1;void loadHistory();}
  if(['history-days','audit-days','report-days'].includes(id)){historyDays=event.target.value;listPage=1;operationPages[route]?.[1]();}
  if(id==='backup-file'&&event.target.files[0])void uploadBackup(event.target.files[0]);
  if(event.target.name==='router'&&event.target.closest('#connection-form')){const r=liveSnapshot?.routers?.find(x=>String(x.id)===event.target.value),form=$('#connection-form');form.elements.router_name.value=r?.name||'';form.elements.router_site.value=r?.site||'';}
});
