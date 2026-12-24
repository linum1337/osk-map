(()=>{
'use strict';
const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const managers=['Логинов Андрей','Скрынник Анна','Квашина Светлана','Коровина Любовь'];
const owner=window.CURRENT_USER?.role==='admin';
let rows=[],trash=[],view='active',revision=0,busy=false,loadError='',activeDecision=null;
const search=()=>PortalSearch.value($('hq-search')).toLowerCase();
const active=r=>r.active!==false;
const selected=()=>{const q=search();return (view==='trash'?trash:rows.filter(r=>view==='active'?active(r):!active(r))).filter(r=>!q||JSON.stringify(r).toLowerCase().includes(q))};
const tableHead=labels=>'<tr>'+labels.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr>';
function resolutionText(r){
 const d=r.resolution;if(!d)return '';
 const label=d.decision==='assign'?'Ответственный: '+(d.manager||'—'):'Работает другой филиал · в корзине';
 return '<div class="hq-resolution"><b>'+esc(label)+'</b><br>'+esc(d.actor)+' · '+esc(d.createdAt)+' UTC'+(d.restoredAt?'<br>Восстановлено: '+esc(d.restoredAt)+' UTC':'')+'</div>';
}
function render(){
 const rs=selected(),all=view==='trash'?trash:rows.filter(r=>view==='active'?active(r):!active(r));
 document.querySelectorAll('[data-hqview]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.hqview===view)));
 $('hq-trash').hidden=!owner;
 $('hq-export').hidden=view==='trash'||!window.CURRENT_USER?.canExport;
 const n=rows.filter(active).length;
 $('hq-active').textContent='На рассмотрении · '+n;$('hq-history').textContent='История решений · '+(rows.length-n);
 $('hq-status').textContent=loadError||((view==='trash'?'В корзине: ':'Запросов: ')+rs.length+' из '+all.length);
 if(view==='trash'){
  $('hq-head').innerHTML=tableHead(['Компания','Ответственный до переноса','Причина','Кто и когда','Действия']);
  $('hq-body').innerHTML=rs.map(r=>'<tr><td><b>'+esc(r.name)+'</b></td><td>'+esc(r.manager)+'</td><td>'+esc(r.reason)+'</td><td>'+esc(r.deletedBy)+'<br>'+esc(r.deletedAt)+' UTC</td><td><button type="button" data-restore="'+esc(r.id)+'">Восстановить на проверку</button></td></tr>').join('')||'<tr><td colspan="5">Корзина пуста.</td></tr>';
  $('hq-body').querySelectorAll('[data-restore]').forEach(b=>b.onclick=()=>openRestore(b.dataset.restore));return;
 }
 $('hq-head').innerHTML=tableHead(['Запрос','Клиент / адрес','Менеджер','Контакты','Статус / заметки клиента','Комментарий головному офису','Действия']);
 $('hq-body').innerHTML=rs.map(r=>{
  const c=r.client||{},matches=c.crmMatches||[],done=r.requestHistory?.at(-1),cur=r.currentRecord;
  const status=active(r)?'На рассмотрении':r.resolution?.decision==='other_branch'?'Другой филиал':'Решение принято';
  return '<tr><td><b>№'+esc(r.id)+' · '+esc(status)+'</b><br>'+esc(r.createdAt)+' UTC<br>'+esc(r.createdBy)+(done?'<p>'+esc(done.status)+': '+esc(done.actor)+'<br>'+esc(done.changedAt)+' UTC</p>':'')+resolutionText(r)+'</td><td><b>'+esc(c.name)+'</b><br>'+esc(c.city)+' · '+esc(c.region)+'<br>'+esc(c.address)+'</td><td>'+esc(cur?.manager||c.manager)+(cur?.manager&&cur.manager!==c.manager?'<br><small>На момент запроса: '+esc(c.manager)+'</small>':'')+'</td><td>'+esc([c.website,c.officePhone,c.generalPhone,c.email,...matches.flatMap(x=>[x.phone,x.email])].filter(Boolean).join('\n'))+'</td><td>'+esc(cur?.status||c.status)+'<br>'+esc(c.notes)+'</td><td>'+esc(r.comment)+'</td><td><button type="button" data-detail="'+esc(r.id)+'">Данные клиента и история</button>'+(owner&&r.canLookup&&active(r)&&cur?'<button type="button" class="hq-lookup-button" data-lookup="'+esc(r.id)+'" '+(lookupBusy?'disabled':'')+'>Найти в Битрикс24</button>':'')+(owner&&r.canResolve&&active(r)&&cur?'<button type="button" class="hq-primary" data-resolve="'+esc(r.id)+'">Принять решение</button>':owner&&active(r)&&cur?.latestRequestId&&cur.latestRequestId!==r.id?'<small>Решение по запросу №'+esc(cur.latestRequestId)+'</small>':'')+'</td></tr>';
 }).join('')||'<tr><td colspan="7">Нет запросов в этом списке.</td></tr>';
 $('hq-body').querySelectorAll('[data-detail]').forEach(b=>b.onclick=()=>detail(Number(b.dataset.detail)));
 $('hq-body').querySelectorAll('[data-lookup]').forEach(b=>b.onclick=()=>openLookup(Number(b.dataset.lookup)));
 $('hq-body').querySelectorAll('[data-resolve]').forEach(b=>b.onclick=()=>openResolve(Number(b.dataset.resolve)));
}

let lookupBusy=false,lookupGeneration=0;
const lookupLabels={crm_id:'Прямая ссылка на карточку',inn:'Совпадение ИНН',phone:'Совпадение телефона',email:'Совпадение почты',index_phone:'Поиск по индексу телефона (значение не подтверждено)',index_email:'Поиск по индексу почты (значение не подтверждено)',previous_id:'Карточка из прежнего отчёта',historical_inn:'ИНН из прежнего отчёта',historical_phone:'Телефон из прежнего отчёта',historical_email:'Почта из прежнего отчёта',historical_contact_name:'Имя контакта из прежнего отчёта',name:'Совпадение по названию',contact_name:'Совпадение имени контакта',related:'Связанная карточка'};
const issueText={credential_missing:'Поиск ещё не подключён к Битрикс24. Нужен отдельный ключ с правами чтения CRM.',credential_configuration:'Нужно проверить настройки подключения к Битрикс24 на сервере.',access_or_scope:'Недостаточно прав для части данных.',crm_scope_missing:'Нет доступа к CRM по ключу.',method_or_access:'Способ поиска недоступен или нет прав.',network_or_timeout:'Битрикс24 не ответил вовремя.',rate_limit:'Битрикс24 временно ограничил запросы.',api_error:'Часть запросов завершилась ошибкой.',result_limit:'Не все результаты помещаются в лимит.',duplicate_limit:'Найдено слишком много совпадений по контакту; часть результатов может отсутствовать.',search_limit:'Достигнут лимит времени или числа запросов.',criteria_limit:'Часть исходных данных не проверена из-за лимита.',relation_limit:'Проверены не все связанные карточки.',owner_limit:'ФИО части ответственных не запрошены из-за лимита.',hidden_or_unavailable:'Некоторые карточки не возвращены Битрикс24.',filter_not_verified:'Ответ не удалось подтвердить по заданному критерию.',duplicate_field_not_verified:'Совпадение по индексу не подтверждено доступным полем карточки.',response_limit:'Ответ слишком большой.',invalid_response:'Битрикс24 вернул неполные данные.',no_criteria:'В запросе недостаточно исходных данных.',name_too_short:'Название слишком короткое для уверенного поиска.'};
const issueSource={scope:'Доступ', 'crm.company.list':'Компании','crm.contact.list':'Контакты','crm.lead.list':'Лиды','crm.requisite.list':'ИНН','crm.duplicate.findbycomm':'Телефон и почта','crm.company.contact.items.get':'Связанные контакты','crm.contact.company.items.get':'Связанные компании','user.get':'Ответственные',names:'Названия',people:'Имена контактов',phones:'Телефон',emails:'Почта',inns:'ИНН',history_phones:'Телефон из отчёта',history_emails:'Почта из отчёта',history_people:'Имя из отчёта',history_inns:'ИНН из отчёта'};
function nativeLink(m){
 try{const u=new URL(String(m.url||''));const type=String(m.type),id=String(m.id);if(!['company','contact','lead'].includes(type)||!(/^[1-9][0-9]{0,11}$/).test(id)||u.protocol!=='https:'||u.host!=='optik-sk.bitrix24.ru'||u.username||u.password||u.search||u.hash||u.pathname!=='/crm/'+type+'/details/'+id+'/')return '';return u.href}catch{return ''}
}
function renderLookup(data){
 const ms=Array.isArray(data.matches)?data.matches:[],unavailable=Array.isArray(data.unavailable)?data.unavailable:[],issues=Array.isArray(data.issues)?data.issues:[];
 const title=data.status==='unavailable'?'Поиск недоступен':ms.length?'Доступные карточки: '+ms.length:'Доступных совпадений не найдено';
 const summary='<section class="hq-lookup-summary"><strong>'+esc(title)+'</strong>'+(ms.length?'<p>По названию — возможное совпадение.</p>':'')+(data.partial?'<p><b>Проверка неполная.</b></p>':'')+'</section>';
 const cards=ms.map(m=>{const link=nativeLink(m),exact=m.match==='exact';const ev=[...new Set((Array.isArray(m.evidence)?m.evidence:[]).map(x=>lookupLabels[x.kind]||'Доступный критерий'))];const responsible=m.owner||((m.ownerId&&/^[1-9][0-9]*$/.test(String(m.ownerId)))?'ID сотрудника '+m.ownerId+' (ФИО недоступно)':'Не указан или недоступен');
 return '<article class="hq-lookup-result"><div class="hq-lookup-meta"><b>'+esc(m.typeLabel||'Карточка')+'</b><span class="hq-lookup-match'+(exact?' exact':'')+'">'+(exact?'Точное совпадение критерия':'Кандидат • требуется проверка')+'</span></div><h3>'+esc(m.name)+'</h3><p><b>Ответственный:</b> '+esc(responsible)+'</p><small>'+esc(ev.join(' · ')||'Основание недоступно')+'</small>'+(link?'<a href="'+esc(link)+'" target="_blank" rel="noopener noreferrer">Открыть в Битрикс24 ↗</a>':'<small>Ссылка не подтверждена</small>')+'</article>'}).join('');
 const limits=unavailable.map(x=>'<li>'+esc(x.typeLabel||'Карточка')+': '+esc(x.count)+' — '+esc(x.reason||'Карточка недоступна')+'</li>').join('')+issues.map(x=>'<li>'+esc(issueText[x.code]||'Часть данных недоступна.')+(issueSource[x.method]?' ('+esc(issueSource[x.method])+')':'')+'</li>').join('');
 $('hq-lookup-body').innerHTML=summary+(cards?'<div class="hq-lookup-list">'+cards+'</div>':'')+'<details class="hq-lookup-limits"'+(data.status==='unavailable'?' open':'')+'><summary>Ограничения поиска</summary><p>'+esc(data.message||'Источник проверен в пределах доступных прав. Ничего не изменено.')+'</p>'+(limits?'<ul>'+limits+'</ul>':'')+'</details>'+'<p class="hq-lookup-note">Только сведения об ответственных. Запрос, карточка клиента и сведения Битрикс24 не изменяются.</p>';
}
async function openLookup(id){
 if(!owner||lookupBusy||busy)return;const r=rows.find(x=>x.id===id);if(!r?.canLookup||!active(r)||!r.currentRecord)return;
 lookupBusy=true;const turn=++lookupGeneration;render();
 $('hq-lookup-client').textContent=(r.client?.name||'Компания')+' · запрос №'+id;
 $('hq-lookup-body').textContent='Ищу доступные совпадения в Битрикс24…';$('hq-lookup-body').classList.add('hq-lookup-loading');$('hq-lookup').showModal();
 try{
  const res=await fetch('/api/head-office-requests/'+id+'/lookup',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:'{}'});
  const data=await res.json();
  if(turn!==lookupGeneration||!$('hq-lookup').open)return;
  $('hq-lookup-body').classList.remove('hq-lookup-loading');
  if(!res.ok){$('hq-lookup-body').textContent=String(data.error||'Не удалось выполнить поиск. Попробуйте позже.');return}
  renderLookup(data);
 }catch{if(turn===lookupGeneration&&$('hq-lookup').open){$('hq-lookup-body').classList.remove('hq-lookup-loading');$('hq-lookup-body').textContent='Не удалось выполнить поиск. Попробуйте позже.'}}
 finally{lookupBusy=false;render()}
}
function clearLookup(){lookupGeneration++;$('hq-lookup-client').textContent='';$('hq-lookup-body').replaceChildren();$('hq-lookup-body').classList.remove('hq-lookup-loading')}
$('hq-lookup-close').onclick=()=>{clearLookup();$('hq-lookup').close()};
$('hq-lookup').addEventListener('close',()=>{if(!$('hq-lookup').open)clearLookup()});

function detail(id){
 const r=rows.find(x=>x.id===id);if(!r)return;const c=r.client||{};
 $('hq-detail-body').innerHTML='<h2>'+esc(c.name)+' · запрос №'+esc(r.id)+'</h2><p>'+esc(r.comment)+'</p>'+resolutionText(r)+'<h3>История запроса</h3>'+((r.requestHistory||[]).map(h=>'<p>'+esc(h.changedAt)+' UTC · '+esc(h.actor)+' · '+esc(h.before)+' → '+esc(h.status)+'</p>').join('')||'<p>—</p>')+'<h3>Все данные клиента при отправке</h3><dl>'+Object.entries(c).map(([k,v])=>'<dt>'+esc(k)+'</dt><dd>'+esc(typeof v==='object'?JSON.stringify(v,null,2):v)+'</dd>').join('')+'</dl><h3>История правок клиента</h3><pre>'+esc(JSON.stringify(r.history,null,2))+'</pre>';
 $('hq-detail').showModal();
}
function openResolve(id){
 if(!owner||busy)return;const r=rows.find(x=>x.id===id);if(!r?.canResolve||!active(r)||!r.currentRecord)return;
 const cur=r.currentRecord;activeDecision={type:'resolve',id,version:cur.version,decisionKey:crypto.randomUUID()};
 $('hq-decision-body').innerHTML='<h2>Решение по компании</h2><p><b>'+esc(r.client?.name)+'</b> · запрос №'+esc(id)+'</p><p>Решение закроет все активные запросы именно этой записи. История сохранится.</p><form id="hq-assign-form" class="hq-card"><h3>Оставить в работе нашего филиала</h3><label for="hq-manager">Ответственный</label><select required id="hq-manager" name="manager"><option value="">Выберите ответственного</option>'+managers.map(m=>'<option'+(m===cur.manager?' selected':'')+'>'+esc(m)+'</option>').join('')+'</select><button type="submit" class="hq-primary" id="hq-assign-submit">'+(managers.includes(cur.manager)?'Подтвердить ответственного':'Назначить ответственного')+'</button><small>После решения компания вернётся в рабочую выгрузку.</small></form><form id="hq-other-form" class="hq-card hq-danger-card"><h3>Работает другой филиал</h3><p>Компания исчезнет из активной базы, карты и обеих выгрузок. Её данные и история останутся в корзине, доступной только руководителю.</p><label class="hq-confirm"><input type="checkbox" required name="confirmed"> Подтверждаю, что с компанией работает другой филиал</label><button type="submit" class="hq-danger">Переместить в корзину</button></form>';
 $('hq-decision-msg').textContent='';
 $('hq-manager').onchange=()=>{$('hq-assign-submit').textContent=$('hq-manager').value===cur.manager?'Подтвердить ответственного':'Назначить ответственного'};
 $('hq-assign-form').onsubmit=e=>{e.preventDefault();const manager=$('hq-manager').value;if(managers.includes(manager))resolve('assign',manager)};
 $('hq-other-form').onsubmit=e=>{e.preventDefault();if(e.target.elements.confirmed.checked)resolve('other_branch')};
 $('hq-decision').showModal();
}
function openRestore(id){
 if(!owner||busy)return;const r=trash.find(x=>String(x.id)===id);if(!r)return;activeDecision={type:'restore',id,version:r.version};
 $('hq-decision-body').innerHTML='<h2>Восстановить компанию?</h2><p><b>'+esc(r.name)+'</b></p><p>Компания вернётся в базу и в очередь на рассмотрение. В рабочую выгрузку она попадёт только после подтверждения или назначения ответственного.</p><form id="hq-restore-form" class="hq-card"><label class="hq-confirm"><input type="checkbox" required name="confirmed"> Восстановить на ручную проверку</label><button class="hq-primary" type="submit">Восстановить</button></form>';
 $('hq-decision-msg').textContent='';$('hq-restore-form').onsubmit=e=>{e.preventDefault();if(e.target.elements.confirmed.checked)submit('/api/admin/client-trash/'+encodeURIComponent(id)+'/restore',{confirm:true,version:r.version})};$('hq-decision').showModal();
}
function resolve(decision,manager){
 const c=activeDecision;if(c?.type!=='resolve')return;submit('/api/head-office-requests/'+c.id+'/resolve',{decision,...(decision==='assign'?{manager}:{}),version:c.version,decisionKey:c.decisionKey,confirm:true});
}
async function submit(path,body){
 if(busy||!owner)return;busy=true;revision++;const dlg=$('hq-decision'),buttons=[...dlg.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
 $('hq-decision-msg').textContent='Сохраняю решение…';
 try{
  const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:JSON.stringify(body)}),data=await res.json();
  if(!res.ok||!data.ok)throw Error(data.error||'Не удалось сохранить решение');
  activeDecision=null;dlg.close();busy=false;await load();
 }catch(e){$('hq-decision-msg').textContent=e.message||'Нет связи. Проверьте результат после обновления.'}
 finally{busy=false;buttons.forEach(b=>b.disabled=false)}
}
$('hq-detail-close').onclick=()=>$('hq-detail').close();$('hq-decision-close').onclick=()=>{if(!busy)$('hq-decision').close()};
$('hq-decision').addEventListener('cancel',e=>{if(busy)e.preventDefault()});$('hq-decision').addEventListener('close',()=>{activeDecision=null});
PortalSearch.bind($('hq-search'),render);
document.querySelectorAll('[data-hqview]').forEach(b=>b.onclick=()=>{const next=b.dataset.hqview;if(next==='trash'&&!owner)return;view=next;revision++;render();load()});
async function load(){
 const turn=revision;if(busy)return;
 try{
  const r=await fetch('/api/head-office-requests',{cache:'no-store'});if(!r.ok)throw Error();const fresh=await r.json();let archived=trash;
  if(owner&&view==='trash'){const t=await fetch('/api/admin/client-trash',{cache:'no-store'});if(!t.ok)throw Error();archived=(await t.json()).items||[]}
  if(turn!==revision||busy)return;rows=fresh;trash=archived;loadError='';render();
 }catch{if(turn===revision){loadError='Не удалось загрузить список. Повторяем подключение…';render()}}
}
$('hq-export').onclick=async()=>{if(view==='trash')return;const b=$('hq-export');b.disabled=true;try{const res=await fetch('/api/export/requests/xlsx',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:JSON.stringify({ids:selected().map(r=>r.id)})});if(!res.ok)throw Error((await res.json()).error||'Выгрузка недоступна');const url=URL.createObjectURL(await res.blob()),a=document.createElement('a');a.href=url;a.download='Запрос-в-головной-офис.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){$('hq-status').textContent=e.message}finally{b.disabled=false}};
load();setInterval(load,15000);
})();
