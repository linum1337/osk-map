(()=>{'use strict';window.openBitrixImport=()=>{
 if(window.CURRENT_USER?.role!=='admin')return;
 const d=document.createElement('dialog');d.className='crm-edit';
 d.innerHTML='<h2>Обновление по Битрикс24</h2><p>Выберите, какие данные обновить по ID компании. Заметки, статусы и введённые в портале контакты сохраняются. Перед записью создаётся резервная копия.</p><label>Выгрузка Битрикс24<input type="file" accept=".xlsx,.json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/json" aria-label="Выгрузка Битрикс24"></label><label data-mode>Обновить<select aria-label="Что обновить"><option value="responsibles-and-contacts">Ответственных и контакты</option><option value="responsibles-only">Только ответственных</option><option value="linked-contacts-only">Только телефоны и почту контактов</option></select></label><label data-date>Дата выгрузки<input type="date" aria-label="Дата выгрузки"></label><details data-options><summary>Выбор листа Excel</summary><label>Название листа<input type="text" placeholder="Автоматически" aria-label="Название листа Excel"></label></details><p role="status" style="white-space:pre-line"></p><div data-review></div><div class="crm-actions"><button type="button" data-preview>Проверить файл</button><button type="button" data-apply disabled>Обновить компании</button><button type="button" data-download hidden>Скачать файл обновления</button><button type="button" data-close>Закрыть</button></div>';
 document.body.append(d);d.addEventListener('close',()=>d.remove());
 const fileInput=d.querySelector('[type=file]'),dateInput=d.querySelector('[type=date]'),sheetInput=d.querySelector('[type=text]'),modeInput=d.querySelector('select'),preview=d.querySelector('[data-preview]'),apply=d.querySelector('[data-apply]'),download=d.querySelector('[data-download]'),status=d.querySelector('[role=status]'),review=d.querySelector('[data-review]');
 let payload=null,busy=false;
 function lock(value){busy=value;for(const input of [fileInput,dateInput,sheetInput,modeInput,preview])input.disabled=value}
 function clear(){payload=null;apply.disabled=true;download.hidden=true;status.textContent='';review.replaceChildren()}
 function summary(s){
  if(s.alreadyImported)return 'Этот файл уже импортирован.';
  if(payload?.mode==='client-details-only')return `Компаний в файле: ${s.reportCompanies}. Найдены по ID: ${s.matchedById}. Однозначная новая связь: ${s.matchedByEvidence}. Будут обновлены существующие записи: ${s.updatedRecords}. Ссылки Битрикс24: ${s.updatedLinks}. Новых по подтверждённому списку: ${s.addedRecords}. Кандидаты на добавление: ${s.eligibleNewCompaniesCount}. Требуют ручной сверки: ${s.reviewCount}. Исключено: ${s.excludedCount}. Ответственные, статусы и комментарии не изменяются.`;
  if(['responsibles-only','linked-contacts-only','responsibles-and-contacts'].includes(payload?.mode))return `Компаний в файле: ${s.reportCompanies}. Найдены по ID: ${s.matchedById}. Смена менеджера: ${s.managerChangesCount}. Не найдены по ID: ${s.unmatchedCompaniesCount||0}. Разные ответственные: ${s.reviewCount}. Более свежие назначения: ${(s.unchangedNewerRecords||[]).length}. Компаний с контактами: ${s.contactCompaniesCount||0}.`;
  return `Новых компаний: ${s.addedCompanies}. Обновляемых записей: ${s.updatedRecords}. Смена ответственного: ${s.managerChangesCount}. Исключённых карточек: ${s.excludedCount}. Требуют сверки: ${s.reviewCount}.`;
 }
 function showChanges(s){
  review.replaceChildren();
  if(payload?.mode==='client-details-only'){
   for(const [heading,rows] of [['Возможные новые клиенты: не добавляются без списка ID',s.eligibleNewCompanies],['Требуют ручной сверки',s.review],['Исключены',s.excluded]]){
    if(!rows?.length)continue;
    const details=document.createElement('details'),label=document.createElement('summary'),list=document.createElement('ul');
    label.textContent=heading+' ('+rows.length+')';details.append(label,list);
    for(const row of rows){const item=document.createElement('li');item.textContent='№'+row.id+' '+row.name+(row.reason?' · '+row.reason:'');list.append(item)}
    review.append(details);
   }
  }
  if(!s.managerChanges?.length)return;
  const details=document.createElement('details'),heading=document.createElement('summary');heading.textContent='Смены назначенного менеджера ('+s.managerChanges.length+')';details.append(heading);details.open=true;
  const list=document.createElement('ul');for(const change of s.managerChanges){const item=document.createElement('li');item.textContent=change.name+': '+(change.before||'Не назначен')+' → '+change.after;list.append(item)}details.append(list);review.append(details);
 }
 async function send(path,body){
  const form=body instanceof FormData,r=await fetch('/api/bitrix/'+path,{method:'POST',headers:{'X-Requested-With':'OSK-Map',...(form?{}:{'Content-Type':'application/json'})},body:form?body:JSON.stringify(body)});
  let data;try{data=await r.json()}catch{throw Error(r.status===413?'Файл слишком большой':'Не удалось получить ответ от сервера')}
  if(!r.ok)throw Error(data.error||'Ошибка импорта');return data;
 }
 fileInput.onchange=()=>{clear();const file=fileInput.files[0],json=/\.json$/i.test(file?.name||'');d.querySelector('[data-date]').hidden=json;d.querySelector('[data-options]').hidden=json;d.querySelector('[data-mode]').hidden=json;sheetInput.value='';dateInput.value=file?.name.match(/\d{4}-\d{2}-\d{2}/)?.[0]||''};
 dateInput.onchange=clear;sheetInput.oninput=clear;modeInput.onchange=clear;
 d.querySelector('[data-close]').onclick=()=>{if(!busy)d.close()};d.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
 preview.onclick=async()=>{
  if(busy)return;clear();lock(true);
  try{
   const file=fileInput.files[0];if(!file)throw Error('Выберите Excel-файл Битрикс24');status.textContent='Сверяем компании…';let result;
   if(/\.xlsx$/i.test(file.name)){
    if(file.size>10000000)throw Error('Выберите Excel-файл размером до 10 МБ');
    const form=new FormData();form.append('file',file);form.append('date',dateInput.value);form.append('sheet',sheetInput.value.trim());form.append('mode',modeInput.value);
    const data=await send('preview-xlsx',form);payload=data.payload;result=data.summary;dateInput.value=payload.date;
   }else if(/\.json$/i.test(file.name)){
    if(file.size>12000000)throw Error('Файл слишком большой');payload=JSON.parse(await file.text());result=await send('preview',payload);
   }else throw Error('Выберите файл .xlsx или .json');
   status.textContent=summary(result);showChanges(result);apply.disabled=!!result.alreadyImported;download.hidden=false;
  }catch(error){payload=null;status.textContent=error.message}
  finally{lock(false)}
 };
 apply.onclick=async()=>{
  if(!payload||busy)return;lock(true);apply.disabled=true;download.disabled=true;
  try{
   status.textContent='Сохраняем резервную копию и обновляем базу…';const result=await send('import',payload);status.textContent='Готово. '+summary(result);showChanges(result);
   const refresh=document.createElement('button');refresh.type='button';refresh.textContent='Обновить карту и таблицу';refresh.onclick=()=>location.reload();d.querySelector('.crm-actions').prepend(refresh);
  }catch(error){status.textContent=error.message;apply.disabled=false}
  finally{lock(false);download.disabled=false}
 };
 download.onclick=()=>{if(!payload)return;const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:'application/json;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='Обновление_Битрикс24_'+payload.date+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
 d.showModal();
};})();
