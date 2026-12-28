'use strict';
document.querySelector('#login-form').onsubmit=async event=>{
  event.preventDefault();const form=event.target,button=form.querySelector('button[type=submit]'),message=document.querySelector('#login-error');
  button.disabled=true;message.textContent='Entrando…';
  try{const response=await fetch('api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(form)))});const data=await response.json();if(!response.ok)throw Error(data.error||'Não foi possível entrar.');location.assign(new URL('./',document.baseURI));}
  catch(error){message.textContent=error.message;form.elements.password.value='';}
  finally{button.disabled=false;}
};

(async()=>{
  try{
    const response=await fetch('api/bootstrap-status',{signal:AbortSignal.timeout(10000)});
    if(!response.ok)throw Error();
    const data=await response.json();
    document.querySelector('#activation-field').hidden=!data.activation_required;
    document.querySelector('#bootstrap-hint').hidden=!data.activation_required;
  }catch{document.querySelector('#activation-field').hidden=false;document.querySelector('#login-error').textContent='Não foi possível verificar a ativação. Recarregue a página.';}
})();

document.querySelector('#login-form button[type=submit]').disabled=false;

const eye=document.querySelector('#toggle-login-password');
eye.disabled=false;
eye.onclick=()=>{const input=document.querySelector('#login-password'),visible=input.type==='password';input.type=visible?'text':'password';eye.setAttribute('aria-pressed',String(visible));eye.setAttribute('aria-label',visible?'Ocultar senha':'Mostrar senha');eye.title=visible?'Ocultar senha':'Mostrar senha';document.querySelector('#eye-slash').toggleAttribute('hidden',!visible);};
