(()=>{
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let rows=[],revision=0;const completing=new Set();
const selected=()=>{const q=PortalSearch.value($('hq-search')).toLowerCase();return rows.filter(r=>JSON.stringify(r).toLowerCase().includes(q))};
function render(){
 const rs=selected();$('hq-status').textContent=`Запросов: ${rs.length} из ${rows.length}`;
 $('hq-body').innerHTML=rs.map(r=>{const c=r.client,matches=c.crmMatches||[],done=r.requestHistory?.at(-1);return `<tr><td><b>№${r.id} · ${esc(r.status)}</b><br>${esc(r.createdAt)} UTC<br>${esc(r.createdBy)}${done?`<p>${esc(done.status)}: ${esc(done.actor)}<br>${esc(done.changedAt)} UTC</p>`:''}</td><td><b>${esc(c.name)}</b><br>${esc(c.city)} · ${esc(c.region)}<br>${esc(c.address)}</td><td>${esc(c.manager)}</td><td>${esc([c.website,c.officePhone,c.generalPhone,c.email,...matches.flatMap(x=>[x.phone,x.email])].filter(Boolean).join('\n'))}</td><td>${esc(c.status)}<br>${esc(c.notes)}</td><td>${esc(r.comment)}</td><td><button data-detail="${r.id}">Данные клиента и история</button>${r.canComplete&&r.status!=='Отработано'?`<button data-complete="${r.id}" ${completing.has(r.id)?'disabled':''}>Отработано</button>`:''}</td></tr>`}).join('');
 document.querySelectorAll('[data-detail]').forEach(b=>b.onclick=()=>detail(Number(b.dataset.detail)));
 document.querySelectorAll('[data-complete]').forEach(b=>b.onclick=()=>complete(Number(b.dataset.complete)));
}
function detail(id){
 const r=rows.find(x=>x.id===id);
 $('hq-detail-body').innerHTML=`<h2>${esc(r.client.name)} · запрос №${r.id}</h2><p>${esc(r.comment)}</p><h3>История запроса</h3>${(r.requestHistory||[]).map(h=>`<p>${esc(h.changedAt)} UTC · ${esc(h.actor)} · ${esc(h.before)} → ${esc(h.status)}</p>`).join('')||'<p>—</p>'}<h3>Все данные клиента</h3><dl>${Object.entries(r.client).map(([key,value])=>`<dt>${esc(key)}</dt><dd>${esc(typeof value==='object'?JSON.stringify(value,null,2):value)}</dd>`).join('')}</dl><h3>История правок клиента</h3><pre>${esc(JSON.stringify(r.history,null,2))}</pre>`;$('hq-detail').showModal();
}
async function complete(id){
 if(completing.has(id))return;completing.add(id);revision++;render();
 try{
  const res=await fetch('/api/head-office-requests/'+id+'/complete',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:'{}'}),data=await res.json();
  if(!res.ok)throw Error(data.error||'Не удалось изменить запрос');
  revision++;rows=rows.map(r=>r.id===id?data:r);render();
 }catch(error){$('hq-status').textContent=error.message}
 finally{completing.delete(id);document.querySelector(`[data-complete="${id}"]`)?.removeAttribute('disabled')}
}
$('hq-detail-close').onclick=()=>$('hq-detail').close();PortalSearch.bind($('hq-search'),render);
async function load(){
 const turn=revision;
 try{const res=await fetch('/api/head-office-requests',{cache:'no-store'});if(!res.ok)throw Error();const fresh=await res.json();if(turn!==revision||completing.size)return;rows=fresh;render()}
 catch{$('hq-status').textContent='Не удалось загрузить запросы. Повторяем подключение…'}
}
$('hq-export').onclick=async()=>{const b=$('hq-export');b.disabled=true;try{const res=await fetch('/api/export/requests/xlsx',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:JSON.stringify({ids:selected().map(r=>r.id)})});if(!res.ok)throw Error((await res.json()).error||'Выгрузка недоступна');const url=URL.createObjectURL(await res.blob()),a=document.createElement('a');a.href=url;a.download='Запрос-в-головной-офис.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(err){$('hq-status').textContent=err.message}finally{b.disabled=false}};
load();setInterval(load,15000);
})();
