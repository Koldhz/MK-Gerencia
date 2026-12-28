'use strict';
const demo=document.documentElement?.dataset?.mode==='demo';
const deployment=location.protocol==='https:'||demo;
let connectionTicket='';
let providerName='Meu provedor';
let liveSnapshot=null,liveEnabled=false,liveBusy=false,liveError='';
const REFRESH_MS=20000;

function routerIPv4(value){
  if(typeof value!=='string'||!/^\d{1,3}(\.\d{1,3}){3}$/.test(value))throw Error('Informe um IPv4, sem porta, máscara ou comandos adicionais.');
  const parts=value.split('.');
  if(parts.some(p=>Number(p)>255||String(Number(p))!==p)||Number(parts[0])===0||Number(parts[0])===127||Number(parts[0])>=224||(parts[0]==='169'&&parts[1]==='254'))throw Error('Use um IPv4 válido e alcançável entre a VM e o MikroTik.');
  return value;
}
function routerLiteral(value){
  if(typeof value!=='string'||/[\x00-\x1f\x7f]/.test(value))throw Error('O valor contém caracteres de controle.');
  return '"'+value.replace(/\\/g,'\\\\').replace(/"/g,'\\"').replace(/\$/g,'\\$')+'"';
}
function buildRouterScript(data,tag){
  const version=String(data.version||'6');if(!['6','7'].includes(version))throw Error('Escolha RouterOS V6 ou V7.');
  const host=routerIPv4(data.host),source=routerIPv4(data.source),port=Number(data.port);
  if(!/^[a-f0-9]{8}$/.test(tag))throw Error('Identificador inválido.');
  if(!Number.isInteger(port)||port<1||port>65535||port===8728)throw Error('Use uma porta API-SSL válida, normalmente 8729. A porta 8728 é reservada para API sem TLS.');
  const configure=data.enableApi!==false;
  const username=data.username||'mk-gerencia';
  if(!/^[A-Za-z0-9_.-]{3,64}$/.test(username))throw Error('Usuário: 3 a 64 letras, números, ponto, traço ou sublinhado.');
  if(configure&&(typeof data.password!=='string'||data.password.length<12||data.password.length>128||!/[A-Z]/.test(data.password)||!/[a-z]/.test(data.password)||!/[0-9]/.test(data.password)||!/[!@#%&*+=?_.$-]/.test(data.password)||/[^\x20-\x7e]/.test(data.password)))throw Error('Use 12 a 128 caracteres ASCII, com maiúscula, minúscula, número e símbolo.');
  const ca='mk-ca-'+tag,server='mk-api-'+tag,group='mk-painel-'+tag;
  const lines=['{',`# RouterOS V${version}${version==='6'?' (6.49)':''}. Confira data e hora no roteador.`,
    ':local rosVersion [/system resource get version]',
    `:if ([:pick $rosVersion 0 2] != "${version}.") do={ :error "Versao diferente da selecionada. Gere o bloco correto." }`,
    `:if ([:len [/certificate find where name="${ca}"]] > 0) do={ :error "CA ja existe." }`,
    `:if ([:len [/certificate find where name="${server}"]] > 0) do={ :error "Certificado ja existe." }`];
  if(configure)lines.push(
    ':if ([/ip service get [find where name="api-ssl"] disabled] = false) do={ :error "API-SSL ja esta ativa. Preserve a conexao existente." }',
    `:if ([:len [/ip service find where port=${port} and name!="api-ssl"]] > 0) do={ :error "Porta usada por outro servico." }`,
    `:if ([:len [/user find where name="${username}"]] > 0) do={ :error "Usuario ja existe. Escolha outro nome." }`,
    `:if ([:len [/user group find where name="${group}"]] > 0) do={ :error "Grupo ja existe." }`);
  lines.push(
    `/certificate add name="${ca}" common-name="${ca}" key-size=2048 days-valid=3650 key-usage=key-cert-sign,crl-sign`,
    `/certificate sign [find where name="${ca}"]`,
    `/certificate set [find where name="${ca}"] trusted=yes`,
    `/certificate add name="${server}" common-name="${server}" subject-alt-name="IP:${host}" key-size=2048 days-valid=365 key-usage=tls-server,digital-signature,key-encipherment`,
    `/certificate sign [find where name="${server}"] ca="${ca}"`,
    `/certificate export-certificate [find where name="${ca}"] type=pem file-name="${ca}"`);
  if(configure)lines.push(
    `/user group add name="${group}" policy=read,write,api,sensitive`,
    `/user add name="${username}" group="${group}" address=${source}/32 password=${routerLiteral(data.password)}`,
    `/ip service set [find where name="api-ssl"] certificate="${server}" port=${port} address=${source}/32 tls-version=only-1.2 disabled=no`);
  lines.push(`:put "Baixe ${ca}.crt em Files e envie no campo CA do painel."`,'}');
  const script=lines.join('\n');
  return {script:version==='7'?script.replace(/^:local rosVersion \[\/system resource get version\]/m,':local rosVersion [/system/resource get version]').replace(/^\/ip service /gm,'/ip/service ').replace(/^\/user group /gm,'/user/group '):script,ca,server,source,port,username,version};
}
function buildPermissionScript(username,version,tag){
  if(username==='admin'||!/^[A-Za-z0-9_.-]{3,64}$/.test(username)||!['6','7'].includes(version)||!/^[a-f0-9]{8}$/.test(tag))throw Error('Informe o usuário da API e a versão correta.');
  const group='mk-painel-'+tag,path=version==='7'?'/user/group':'/user group',resource=version==='7'?'/system/resource':'/system resource';
  return ['{',`:local rosVersion [${resource} get version]`,`:if ([:pick $rosVersion 0 2] != "${version}.") do={ :error "Versao diferente da selecionada." }`,
    `:if ([:len [/user find where name="${username}"]] != 1) do={ :error "Usuario da API nao encontrado." }`,
    `:if ([:len [${path} find where name="${group}"]] > 0) do={ :error "Grupo ja existe." }`,
    `:local oldGroup [/user get [find where name="${username}"] group]`,
    ':if ([:pick $oldGroup 0 3] != "mk-") do={ :error "Use o usuario dedicado ao painel em grupo mk-. Revise em System Users." }',
    `${path} add name="${group}" policy=read,write,api,sensitive`,
    `/user set [find where name="${username}"] group="${group}"`,
    ':put "Permissoes ajustadas. Consulte a senha novamente no painel."','}'].join('\n');
}
function permissionScriptDialog(){
  openDialog('Liberar leitura de senhas',field('Usuário exclusivo usado na conexão API','api_user',$('#connection-form [name=username]')?.value||'mk-gerencia')+'<label class="field">RouterOS<select name="api_version"><option value="6">V6 (6.49)</option><option value="7">V7</option></select></label><p class="note">Execute com administrador no WinBox. O comando atribui ao usuário indicado um novo grupo exclusivo com read, write, api e sensitive. Use somente a conta dedicada ao painel, atualmente em grupo mk-; certificado, senha e IP permitido permanecem iguais.</p><textarea id="permission-script" rows="9" readonly hidden aria-label="Comando de permissão"></textarea><button class="secondary" type="button" id="copy-permission" hidden>Copiar comando</button>',()=>{});
  $('#edit-form .primary').textContent='Gerar comando';
  $('#edit-form').onsubmit=event=>{event.preventDefault();try{const data=Object.fromEntries(new FormData(event.target)),tag=Array.from(crypto.getRandomValues(new Uint8Array(4)),b=>b.toString(16).padStart(2,'0')).join('');$('#permission-script').value=buildPermissionScript(data.api_user.trim(),data.api_version,tag);$('#permission-script').hidden=false;$('#copy-permission').hidden=false;$('#form-error').textContent='';}catch(error){$('#form-error').textContent=error.message;}};
  $('#copy-permission').onclick=async()=>{try{await navigator.clipboard.writeText($('#permission-script').value);toast('Comando copiado.');}catch{$('#permission-script').select();}};
  $('#fields').oninput=()=>{$('#permission-script').value='';$('#permission-script').hidden=true;$('#copy-permission').hidden=true;};
  $('#dialog').addEventListener('close',()=>{$('#fields').oninput=null;},{once:true});
}
function routerScriptDialog(){
  openDialog('Preparar MikroTik',
    '<p class="dialog-intro">Configuração inicial. Se a API-SSL já funciona, mantenha sua conexão atual.</p><div class="form-grid">'+
    '<label class="field">Versão RouterOS<select name="router_version" required><option value="6">V6 (6.49)</option><option value="7" '+(String(state.resource?.version||'').startsWith('7.')?'selected':'')+'>V7</option></select></label>'+
    field('IP do MikroTik','router_host',$('#connection-form [name=host]')?.value||'')+
    field('IP de saída do painel / VM','vm_source')+
    field('Porta API-SSL','router_port',$('#connection-form [name=port]')?.value||'8729')+
    field('Usuário da API','router_user','mk-gerencia')+'</div>'+
    '<label class="field">Senha do usuário da API<input name="router_password" type="password" autocomplete="new-password" minlength="12" maxlength="128" required><small>12 ou mais caracteres: maiúscula, minúscula, número e símbolo.</small></label>'+
    '<p class="note">Use o IP de origem visto pelo MikroTik (considere NAT). O comando restringe o serviço e o usuário a esse IP. Confira data e hora da CCR. Se o firewall bloquear a porta, permita TCP somente dessa origem antes da regra de bloqueio.</p><p id="script-note" role="status"></p><textarea id="router-script" rows="10" readonly hidden aria-label="Comandos RouterOS gerados" spellcheck="false"></textarea><div class="actions-wrap"><button type="button" class="secondary" id="copy-router-script" hidden>Copiar comandos</button><button type="button" class="secondary" id="download-router-script" hidden>Baixar .rsc</button></div>',()=>{});
  const save=$('#edit-form .primary');save.textContent='Gerar comandos';
  let generated='';
  const clear=()=>{generated='';$('#router-script').value='';$('#router-script').hidden=true;$('#copy-router-script').hidden=true;$('#download-router-script').hidden=true;};
  $('#edit-form').onsubmit=event=>{
    event.preventDefault();$('#form-error').textContent='';
    try{
      const data=Object.fromEntries(new FormData(event.target));
      const bytes=crypto.getRandomValues(new Uint8Array(4));const tag=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
      const result=buildRouterScript({version:data.router_version,host:data.router_host.trim(),source:data.vm_source.trim(),port:data.router_port,username:data.router_user.trim(),password:data.router_password},tag);
      generated=result.script;$('#router-script').value=generated;$('#router-script').hidden=false;$('#copy-router-script').hidden=false;$('#download-router-script').hidden=false;
      $('#script-note').textContent=`Cole o bloco inteiro em WinBox → New Terminal e aguarde a assinatura terminar. Em Files, baixe ${result.ca}.crt. No painel, preencha os mesmos IP, porta ${result.port}, usuário ${result.username} e senha; envie o .crt, teste e salve. Alternativa: envie mk-gerencia-setup.rsc em Files e execute /import file-name=mk-gerencia-setup.rsc. O script contém a senha: apague o .rsc da CCR e do computador após usar. O certificado do servidor vale por 365 dias.`;
    }catch(error){$('#form-error').textContent=error.message;clear();}
  };
  $('#copy-router-script').onclick=async()=>{try{await navigator.clipboard.writeText(generated);toast('Comandos copiados.');}catch{$('#router-script').focus();$('#router-script').select();toast('Copie o bloco selecionado.');}};
  $('#download-router-script').onclick=()=>{const url=URL.createObjectURL(new Blob([generated],{type:'text/plain'}));const a=document.createElement('a');a.href=url;a.download='mk-gerencia-setup.rsc';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  $('#fields').oninput=()=>{clear();$('#script-note').textContent='Gere novamente após alterar os dados.';};
  $('#dialog').addEventListener('close',()=>{generated='';$('#fields').oninput=null;},{once:true});
}
document.addEventListener('click',event=>{if(event.target.closest('[data-action="permission-script"]'))permissionScriptDialog();if(event.target.closest('[data-action="router-script"]'))routerScriptDialog();});

function paintProvider(){
  document.querySelectorAll('[data-provider-name]').forEach(el=>{el.textContent=providerName;el.title=providerName;});
  document.title=providerName+' · MK Gerência';document.querySelectorAll('[data-action=provider-settings]').forEach(el=>{el.disabled=deployment&&!isAdmin();el.title=isAdmin()?'Alterar nome do provedor':providerName;});
}
function providerEditor(){
  if(!isAdmin()){toast('Somente o administrador pode alterar o nome.');return;}
  actionDialog('Nome do provedor',field('Nome do provedor','provider',providerName),async data=>{
    const result=await apiRequest('api/provider',{name:data.provider});providerName=result.name;paintProvider();toast('Nome salvo.');
  });
}
function tutorial(){return `<section class="panel tutorial"><div class="panel-head"><h2>Configuração inicial</h2></div><div class="tutorial-body"><ol class="connection-steps"><li><strong>Prepare a CCR</strong><p>Gere os comandos abaixo e execute no WinBox → New Terminal. Eles criam certificados, grupo e usuário exclusivo para a API.</p><button class="primary" type="button" data-action="router-script">Gerar comandos</button></li><li><strong>Baixe o certificado</strong><p>No WinBox → Files, localize <b>mk-ca-….crt</b>, selecione e clique em Download. Envie esse arquivo no campo Certificado público da CA.</p></li><li><strong>Teste e salve</strong><p>Informe os mesmos dados usados no gerador. Clique em Testar conexão e, após a aprovação, em Salvar e usar.</p></li></ol><details><summary>Já tenho a API configurada</summary><p>Use seus dados atuais e a CA correspondente. Se a senha aparece como asteriscos, confira o usuário em System → Users e habilite sensitive em seu grupo exclusivo. Para gerenciar clientes e consultar senhas PPPoE, o grupo precisa de <b>read, write, api, sensitive</b>. Ajuste em System → Users → Groups.</p><button type="button" class="secondary" data-action="permission-script">Gerar ajuste de permissões</button></details><details><summary>O teste falhou</summary><p>Confira IP, porta e firewall. Para erro TLS, confira relógio, validade, CA e IP do certificado. Para acesso recusado, confira usuário, senha e permissões.</p></details></div></section>`;}

function acceptSnapshot(data){
  if(data.source!=='routeros'||!Array.isArray(data.clients)||!Array.isArray(data.plans)||!Array.isArray(data.logs))throw Error('Resposta de dados reais inválida.');
  data.plans=data.plans.filter(p=>!['default','default-encryption'].includes(p.name));liveSnapshot=data;state=viewOf(data);
}
function paintLive(){
  const target=$('#topology-results');if(!target)return;
  if(!liveSnapshot){target.innerHTML=liveError?`<p class="error" role="alert">${esc(liveError)}</p>`:'';return;}
  target.innerHTML=`<div class="live-status ${liveError?'stale':''}"><strong>${liveError?'Dados desatualizados':'Conectado'}</strong><small>Última coleta: ${esc(new Date(liveSnapshot.fetchedAt).toLocaleString('pt-BR'))}</small><p>${state.clients.length} clientes · ${state.plans.length} perfis · ${isAdmin()?state.logs.length+' eventos':'consulta de clientes'}</p>${liveError?`<p role="alert">${esc(liveError)}</p>`:''}${liveEnabled&&!deployment?'<button type="button" class="secondary" data-action="disconnect-live">Desconectar e limpar dados</button>':''}</div>`;
}
function paintRefresh(){
  const button=$('[data-action=refresh]');if(button){button.disabled=liveBusy;button.classList.toggle('refreshing',liveBusy);}const target=$('#refresh-state');if(!target)return;
  target.textContent=liveError?'Dados desatualizados · '+liveError:liveEnabled&&liveSnapshot?'Atualização: '+new Date(liveSnapshot.fetchedAt).toLocaleTimeString('pt-BR')+' · a cada 20 s':'Não conectado';
  target.classList.toggle('stale',Boolean(liveError));
}
function paintData(){
  paintRefresh();paintRouterSelect();if($('#dialog').open)return;
  if(route==='clientes'||route==='online')updateResults();
  else if(route==='logs')updateLogs($('#log-search')?.value||'');
  else if(route==='inicio'){const input=$('#overview-search'),focused=document.activeElement===input;$('#main').innerHTML=overview();if(focused)$('#overview-search').focus({preventScroll:true});}
  else if(route==='planos')$('#main').innerHTML=plansPage();
  else if(route==='dhcp')updateDhcp();
  else if(route==='monitoramento')void loadMonitoring();
  else if(route==='roteadores')paintLive();
}
function clearLive(){liveEnabled=false;liveSnapshot=null;state=emptyState();paintData();}
async function refreshLive(resume=false,force=false){
  if((!liveEnabled&&!resume)||liveBusy)return;
  liveBusy=true;paintRefresh();
  try{
    const response=await fetch('api/connection/refresh',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({force}),signal:AbortSignal.timeout(25000)});
    const data=await response.json();
    if(response.status===404){clearLive();liveError='';return;}if(!response.ok||!data.ok){if(response.status===401){if(deployment){location.assign(new URL('login',document.baseURI));return;}clearLive();if(!resume)liveError='Sessão expirada. Conecte novamente.';return;}throw Error(data.error||'Falha na coleta.');}
    acceptSnapshot(data);liveEnabled=true;liveError='';
  }catch(error){if(deployment)liveEnabled=true;if(!resume||liveSnapshot||deployment)liveError=error.name==='TimeoutError'?'Tempo excedido. Nova tentativa em 20 s.':error.message;}
  finally{liveBusy=false;paintData();void loadAlerts();}
}
async function disconnectLive(){
  if(liveBusy){toast('Aguarde a consulta atual terminar.');return;}
  try{const response=await fetch('api/connection/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',signal:AbortSignal.timeout(8000)});if(!response.ok)throw Error();liveError='';clearLive();toast('Conexão removida. Dados limpos.');}
  catch{toast('Não foi possível confirmar a desconexão. Tente novamente.');}
}
async function setupFeatures(){
  if(!await setupAccount())return;
  paintProvider();paintRefresh();if(demo){const note=document.createElement('div');note.className='demo-note';note.textContent='Demonstração: todos os dados são fictícios.';document.body.prepend(note);}void refreshLive(true);
  if(deployment){const button=document.createElement('button');button.className='secondary';button.textContent='Sair';const passwordButton=document.createElement('button');passwordButton.className='secondary';passwordButton.textContent='Senha';passwordButton.dataset.manage='password';document.querySelector('.header-right').append(passwordButton);button.onclick=async()=>{const r=await fetch('api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});if(r.ok)location.assign(new URL('login',document.baseURI));};document.querySelector('.header-right').append(button);}
  setInterval(()=>void refreshLive(),REFRESH_MS);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)void refreshLive();});

}

async function loadInterfaces(){
  const select=$('#traffic-interface'),result=$('#traffic-result');if(!select)return;
  const target=selectedRouter||liveSnapshot?.routers?.[0]?.id||'';result.dataset.router=target;
  try{const data=await apiRequest('api/interfaces?router='+target);if(!select.isConnected)return;select.innerHTML='<option value="">Não monitorar</option>'+data.interfaces.map(i=>`<option value="${esc(i.name)}" ${i.name===data.selected?'selected':''}>${esc(i.name)} · ${esc(i.type)}${i.running?'':' · inativa'}</option>`).join('');select.disabled=false;$('#traffic-form .primary').disabled=false;result.textContent=data.selected?'Interface salva: '+data.selected:'';}catch(error){if(result.isConnected)result.textContent=error.message;}
}
document.addEventListener('submit',async event=>{
  if(event.target.id!=='traffic-form')return;event.preventDefault();const form=event.target,button=form.querySelector('.primary');button.disabled=true;
  try{await apiRequest('api/interfaces',{name:form.elements.interface.value,router:$('#traffic-result').dataset.router});$('#traffic-result').textContent='Interface salva.';void refreshLive(true,true);}catch(error){if($('#traffic-result'))$('#traffic-result').textContent=error.message;}finally{button.disabled=false;}
});

let domainPoll=null;
async function loadDomain(){
  const result=$('#domain-result');if(!result)return;
  try{const data=await apiRequest('api/domain');if(!result.isConnected)return;$('#domain-dns').textContent='Crie um registro A apontando para '+data.ip+'. Não use proxy/CDN ou registro AAAA neste assistente.';if(data.domain)$('#domain-form [name=domain]').value=data.domain;result.textContent=data.status.message||'';if(data.status.state==='complete'&&data.status.url){const link=document.createElement('a');link.className='text-link';link.href=data.status.url;link.textContent=' Abrir painel no domínio';result.append(link);}if(data.status.state==='complete'||data.status.state==='error'){clearInterval(domainPoll);domainPoll=null;$('#domain-form .primary').disabled=false;}}
  catch(error){if(result.isConnected)result.textContent=error.message;}
}
document.addEventListener('submit',async event=>{
  if(event.target.id!=='domain-form')return;event.preventDefault();const form=event.target,button=form.querySelector('.primary');button.disabled=true;
  try{const data=await apiRequest('api/domain',{domain:form.elements.domain.value,agree:form.elements.agree.checked});$('#domain-result').textContent=data.message;clearInterval(domainPoll);domainPoll=setInterval(()=>{if(!$('#domain-result')){clearInterval(domainPoll);domainPoll=null;return;}void loadDomain();},5000);}
  catch(error){if($('#domain-result'))$('#domain-result').textContent=error.message;button.disabled=false;}
});
