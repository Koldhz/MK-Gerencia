'use strict';
let account=null;
const isAdmin=()=>deployment&&account?.role==='admin';
const canManage=()=>deployment&&account&&!account.must_change;
async function apiRequest(path,body){
  const response=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(25000)});
  const data=await response.json();if(response.status===401){location.assign(new URL('login',document.baseURI));throw Error('Sessão expirada.');}if(!response.ok)throw Error(data.error||'Não foi possível concluir.');return data;
}
function actionDialog(title,html,save){
  openDialog(title,html,()=>{});
  $('#edit-form').onsubmit=async event=>{event.preventDefault();const button=$('#edit-form .primary');if(button.disabled)return;button.disabled=true;$('#form-error').textContent='';try{await save(Object.fromEntries(new FormData(event.target)));$('#dialog').close();}catch(error){$('#form-error').textContent=error.message;}finally{button.disabled=false;}};
}
const editField=(label,name,value='',type='text',required=true)=>`<label class="field">${label}<input name="${name}" type="${type}" value="${esc(value)}" maxlength="${type==='password'?512:256}" ${required?'required':''} autocomplete="off"></label>`;
function passwordEditor(required=false){
  actionDialog(required?'Troque a senha para continuar':'Alterar minha senha',editField('Senha atual','old','','password')+editField('Nova senha','new','','password')+editField('Confirme a nova senha','confirmation','','password')+'<p class="note">No mínimo 12 caracteres, com maiúscula, minúscula, símbolo e número. Depois entre novamente.</p>',async data=>{if(data.new!==data.confirmation)throw Error('As senhas não coincidem.');await apiRequest('api/password',{old:data.old,new:data.new});location.assign(new URL('login',document.baseURI));});
  if(required){$('#dialog').oncancel=e=>e.preventDefault();$('#close-dialog').hidden=true;$('#cancel-dialog').hidden=true;}
}
async function setupAccount(){
  if(!deployment)return true;
  try{account=(await apiRequest('api/me')).user;if(account.must_change){$('#main').innerHTML='<div class="empty">Troca de senha obrigatória antes de acessar os dados.</div>';passwordEditor(true);return false;}providerName=(await apiRequest('api/provider')).name;if(isAdmin()&&providerName==='Meu provedor'){try{const previous=localStorage.getItem('mk-provider-name');if(previous?.trim()){providerName=(await apiRequest('api/provider',{name:previous})).name;localStorage.removeItem('mk-provider-name');}}catch{}}$('#account-label').textContent=account.username;render();return true;}
  catch{location.assign(new URL('login',document.baseURI));return false;}
}
function planSelect(selected='',router){const plans=state.plans.filter(p=>!router||p.router===router).filter((p,i,all)=>all.findIndex(x=>x.name===p.name)===i);return `<label class="field">Plano<select name="profile" required>${selected&&!plans.some(p=>p.name===selected)?`<option value="${esc(selected)}" selected>Manter perfil atual (${esc(selected)})</option>`:''}${plans.map(p=>`<option value="${esc(p.name)}" ${p.name===selected?'selected':''}>${esc(p.name)}</option>`).join('')}</select></label>`;}
async function changeRouter(data){
  if(liveBusy)throw Error('Aguarde a atualização atual e tente novamente.');
  liveBusy=true;
  try{const result=await apiRequest('api/router/action',data);toast(result.message);}
  finally{liveBusy=false;void refreshLive(true);}
}
function clientEditor(id,onlyPlan=false){
  const client=state.clients.find(c=>c.id===id);
  const action=onlyPlan?'client-plan':client?'client-update':'client-create';
  let html=planSelect(client?.plan,client?.router);
  if(!onlyPlan)html=(client?'':routerField())+editField('Login PPPoE','name',client?.login||'')+editField(client?'Nova senha PPPoE (opcional)':'Senha PPPoE','password','','password',!client)+editField('Nome / observação','comment',client?.name||'','text',false)+html+(client?`<label class="field">Situação<select name="disabled"><option value="false">Liberado</option><option value="true" ${client.status==='bloqueado'?'selected':''}>Bloqueado</option></select></label>`:'');
  actionDialog(onlyPlan?'Trocar plano do cliente':client?'Editar PPPoE':'Criar PPPoE',html+'<p class="note">A alteração pode depender da próxima conexão do cliente. O painel não derruba sessões ativas automaticamente.</p>',async data=>{data.action=action;if(client)data.id=client.id;if('disabled' in data)data.disabled=data.disabled==='true';await changeRouter(data);});
}
function planEditor(id){
  const plan=state.plans.find(p=>p.id===id);
  actionDialog(plan?'Editar plano':'Criar plano',(plan?'':routerField())+editField('Nome do perfil','name',plan?.name||'')+editField('Rate limit RouterOS (ex.: 100M/100M)','rate_limit',plan?.rateLimit||'','text',false)+editField('Endereço local','local_address',plan?.localAddress||'','text',false)+editField('Endereço remoto / pool','remote_address',plan?.remoteAddress||'','text',false)+'<p class="note">Editar a velocidade afeta os clientes vinculados conforme as regras do RouterOS. Perfis existentes mantêm o nome.</p>',async data=>{data.action=plan?'plan-update':'plan-create';if(plan)data.id=plan.id;await changeRouter(data);});
  if(plan)$('#fields [name=name]').readOnly=true;
}
async function disconnectClient(id){
  const client=state.clients.find(c=>c.id===id);if(!client?.online)return;
  if(!confirm(`Derrubar a conexão de ${client.login}? Todas as sessões PPPoE atuais desse login serão encerradas. O cadastro será mantido e o equipamento poderá reconectar automaticamente.`))return;
  try{await changeRouter({action:'client-disconnect',id,confirmed:true});if($('#dialog').open)$('#dialog').close();}catch(error){toast(error.message);}
}
async function deleteRouter(kind,id){
  const item=(kind==='client'?state.clients:state.plans).find(item=>item.id===id);if(!item)return;
  if(!confirm(`Apagar ${kind==='client'?'o PPPoE':'o plano'} ${item.login||item.name}? Esta ação não pode ser desfeita pelo painel.`))return;
  try{await changeRouter({action:kind+'-delete',id});}catch(error){toast(error.message);}
}
async function usersPage(){
  $('#main').innerHTML=heading('Usuários','', '<button class="primary" data-manage="user-create">+ Criar usuário</button>')+'<section class="panel" id="users-list">Carregando…</section>';
  try{const data=await apiRequest('api/users');if(route!=='usuarios')return;window.panelUsers=data.users;$('#users-list').innerHTML=data.users.map(user=>`<div class="user-row"><div><strong>${esc(user.username)}</strong><small>${user.role==='admin'?'Administrador':'Técnico'} · ${user.enabled?'Ativo':'Desativado'}${user.must_change?' · Troca de senha pendente':''}</small></div><div class="row-actions">${user.id===account.id?'<span class="badge">Sua conta</span>':`<button class="secondary" data-user-edit="${user.id}">Editar</button><button class="secondary danger-text" data-user-delete="${user.id}">Apagar</button>`}</div></div>`).join('');}catch(error){if($('#users-list'))$('#users-list').textContent=error.message;}
}
function userEditor(id){
  const user=window.panelUsers?.find(user=>user.id===Number(id));
  actionDialog(user?'Editar usuário':'Criar usuário',(user?`<p>${esc(user.username)}</p>`:editField('Nome de usuário','username'))+editField(user?'Redefinir senha (opcional)':'Senha temporária','password','','password',!user)+`<label class="field">Perfil<select name="role"><option value="admin">Administrador</option><option value="technician" ${user?.role==='technician'?'selected':''}>Técnico</option></select></label>`+(user?`<label class="field">Situação<select name="enabled"><option value="true">Ativo</option><option value="false" ${!user.enabled?'selected':''}>Desativado</option></select></label>`:'')+'<p class="note">A senha temporária deve ter 12 caracteres ou mais, com maiúscula, minúscula, número e símbolo. O usuário será obrigado a trocá-la.</p>',async data=>{data.action=user?'update':'create';if(user){data.id=user.id;data.enabled=data.enabled==='true';}await apiRequest('api/users',data);void usersPage();});
}
document.addEventListener('click',async event=>{
  const button=event.target.closest('button');if(!button)return;const d=button.dataset;
  if(d.manage==='password')passwordEditor();if(d.manage==='client-create')clientEditor();if(d.manage==='plan-create')planEditor();if(d.manage==='user-create')userEditor();
  if(d.clientDisconnect)void disconnectClient(d.clientDisconnect);if(d.clientEdit)clientEditor(d.clientEdit);if(d.clientPlan)clientEditor(d.clientPlan,true);if(d.clientDelete)void deleteRouter('client',d.clientDelete);
  if(d.planEdit)planEditor(d.planEdit);if(d.planDelete)void deleteRouter('plan',d.planDelete);if(d.userEdit)userEditor(d.userEdit);
  if(d.userDelete&&confirm('Apagar esta conta do painel?'))try{await apiRequest('api/users',{action:'delete',id:Number(d.userDelete)});void usersPage();}catch(error){toast(error.message);}
});
