(()=>{'use strict';
const $=id=>document.getElementById(id),root=$('bitrix-connection-card');if(!root)return;
const input=$('bitrix-connection-secret'),form=$('bitrix-connection-form'),status=$('bitrix-connection-status'),message=$('bitrix-connection-message'),save=$('bitrix-connection-save'),check=$('bitrix-connection-check');
const url='/api/admin/bitrix-connection';let busy=false,configured=false;
function render(value){configured=value===true;status.textContent=configured?'Подключено':'Не настроено';status.classList.toggle('connected',configured);check.disabled=busy||!configured}
function setBusy(next){busy=next;input.disabled=save.disabled=busy;check.disabled=busy||!configured}
async function request(path,body){const options={cache:'no-store',credentials:'same-origin'};if(body!==undefined){options.method='POST';options.headers={'Content-Type':'application/json','X-Requested-With':'OSK-Map'};options.body=JSON.stringify(body)}const res=await fetch(path,options);const data=await res.json().catch(()=>({}));if(typeof data.configured==='boolean')render(data.configured);if(!res.ok)throw Error(data.error||'Не удалось выполнить действие. Повторите позже.');return data}
async function action(path,body){if(busy)return;setBusy(true);message.classList.remove('error');message.textContent='Проверяю подключение…';try{const data=await request(path,body);message.textContent=data.message||'Готово.'}catch(e){message.textContent=e.message;message.classList.add('error')}finally{setBusy(false);input.value=''}}
form.onsubmit=e=>{e.preventDefault();if(busy||!input.value)return;const candidate=input.value;input.value='';action(url,{webhook:candidate})};
check.onclick=()=>action(url+'/check',{});
window.addEventListener('pagehide',()=>{input.value=''});
new MutationObserver(()=>{if(root.closest('[data-panel]')?.hidden)input.value=''}).observe(root.closest('[data-panel]'),{attributes:true,attributeFilter:['hidden']});
setBusy(true);request(url).catch(()=>{status.textContent='Не настроено';message.textContent='Не удалось проверить настройку.';message.classList.add('error')}).finally(()=>setBusy(false));
})();