(()=>{'use strict';
const $=id=>document.getElementById(id);
const root=$('bitrix-status-card');
if(!root)return;
const preview=$('bitrix-status-preview'),apply=$('bitrix-status-apply'),confirm=$('bitrix-status-confirm'),
  progress=$('bitrix-status-progress'),message=$('bitrix-status-message'),review=$('bitrix-status-review'),
  counts=$('bitrix-status-counts'),breakdown=$('bitrix-status-breakdown'),old=$('bitrix-status-old'),
  snapshot=$('bitrix-status-snapshot');
const url='/api/admin/bitrix-status';
let epoch=0,busy=false,token=null,summary=null;
function buttons(){
 preview.disabled=busy;
 confirm.disabled=busy||!summary||!summary.changeRows;
 apply.disabled=busy||!token||!summary||!summary.changeRows||!confirm.checked;
}
function reset(){
 token=null;summary=null;confirm.checked=false;review.hidden=true;counts.replaceChildren();
 old.replaceChildren();breakdown.hidden=true;snapshot.hidden=true;snapshot.removeAttribute('href');
 progress.textContent='';message.textContent='';message.classList.remove('error');buttons();
}
function problem(error){
 message.textContent=error.message||'Не удалось выполнить действие. Повторите проверку.';
 message.classList.add('error');
}
async function request(path,body){
 const res=await fetch(url+path,{method:'POST',credentials:'same-origin',cache:'no-store',
   headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:JSON.stringify(body)});
 const data=await res.json().catch(()=>({}));
 if(!res.ok){
  const err=new Error(data.error||'Не удалось выполнить действие. Повторите проверку.');
  err.status=res.status;throw err;
 }
 return data;
}
function add(label,value){
 const dt=document.createElement('dt'),dd=document.createElement('dd');
 dt.textContent=label;dd.textContent=String(value);counts.append(dt,dd);
}
function show(data){
 summary=data;counts.replaceChildren();
 add('Всего карточек портала',data.portalRows);
 add('Карточек со связью Битрикс24',data.linkedRows);
 add('Без связи с CRM (пропущены)',data.unlinkedRows);
 add('Проверено уникальных ID',data.totalIds);
 add('Подтверждённых уникальных ID',data.verifiedIds);
 add('Подтверждённых карточек',data.confirmedRows);
 add('Уже «В работе»',data.alreadyRows);
 add('Изменятся',data.changeRows);
 add('Не подтверждены доступом Битрикс24',data.unconfirmedRows);
 add('Защищённые карточки (пропущены)',data.protectedRows);
 add('Карточек в корзине (не участвуют)',data.trashRows);
 add('Вне рабочей зоны (пропущены)',data.hiddenRows);
 add('Неоднозначные связи (пропущены)',data.ambiguousRows);
 old.replaceChildren();
 for(const [status,n] of Object.entries(data.changeByStatus||{})){
  const li=document.createElement('li');li.textContent=status+': '+n;old.append(li);
 }
 breakdown.hidden=!data.changeRows;review.hidden=false;
 confirm.checked=false;progress.textContent=data.changeRows?'Проверка завершена. Подтвердите обновление.':'Статусов для изменения нет.';
}
preview.onclick=async()=>{
 if(busy)return;
 reset();busy=true;buttons();const own=++epoch;
 progress.textContent='Проверяю подключение к Битрикс24…';
 try{
  let result=await request('/preview',{});
  if(own!==epoch)return;
  token=result.token;
  if(typeof token!=='string')throw Error('Не получен номер проверки.');
  while(!result.ready){
   progress.textContent='Проверено ID: '+result.checkedIds+' из '+result.totalIds+'…';
   await new Promise(resolve=>setTimeout(resolve,550));
   if(own!==epoch)return;
   result=await request('/step',{token});
   if(own!==epoch)return;
  }
  show(result.summary);
 }catch(e){if(own===epoch){token=null;summary=null;progress.textContent='Проверка не завершена.';problem(e)}}
 finally{if(own===epoch){busy=false;buttons()}}
};
confirm.onchange=buttons;
apply.onclick=async()=>{
 if(busy||!confirm.checked||!token||!summary?.changeRows)return;
 busy=true;buttons();const own=epoch;
 message.textContent='Обновляю статусы…';message.classList.remove('error');
 try{
  const result=await request('/apply',{token,confirm:true});
  if(own!==epoch)return;
  token=null;confirm.checked=false;summary=null;review.hidden=true;
  progress.textContent='';
  message.textContent='Обновлено: '+result.updated+' карточек. Уже были «В работе»: '+result.alreadyRows+'.';
  if(typeof result.snapshotUrl==='string'&&/^\/api\/admin\/bitrix-status\/snapshot\/[A-Za-z0-9_-]{32}$/.test(result.snapshotUrl)){
   snapshot.href=result.snapshotUrl;snapshot.hidden=false;
  }
 }catch(e){
  if(own===epoch){
   if(e.status===409||e.status===400||e.status===403||e.status===401){token=null;summary=null;confirm.checked=false;review.hidden=true;progress.textContent='Повторите проверку.'}
   else{confirm.checked=false;progress.textContent='При повторном подтверждении уже внесённые изменения не повторятся.'}
   problem(e);
  }
 }finally{if(own===epoch){busy=false;buttons()}}
};
function close(){
 // Leaving this section ends the local preview. The server token expires;
 // no further steps are started without a new user action.
 epoch++;busy=false;reset();
}
const panel=root.closest('[data-panel]');
if(panel)new MutationObserver(()=>{if(panel.hidden)close()}).observe(panel,{attributes:true,attributeFilter:['hidden']});
window.addEventListener('pagehide',close);
reset();
})();
