(async()=>{
'use strict';
const $=id=>document.getElementById(id),node=(tag,text,cls)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(cls)el.className=cls;return el};
let course,starter,state={completed:[]},storageKey='',current='';
const content=$('lesson-content');
const pricePolicy=node('aside',undefined,'beginner-click');
pricePolicy.setAttribute('aria-label','Правило согласования ОСК');
pricePolicy.append(node('strong','До одобрения руководителя цену клиенту не называем и ценовое КП не отправляем. '),
  document.createTextNode('Цену и условия поставки согласуй в чате компании Битрикс24. '),
  link('/training/#bitrix-work','Правило и примеры'));
content.parentElement.before(pricePolicy);
const sidebar=document.querySelector('.course-sidebar');
const coursePage=sidebar.closest('.course-page');
coursePage.classList.add('training-course-menu');
if(!sidebar.querySelector('h2'))sidebar.prepend(node('h2','Содержание курса'));
const back=coursePage.querySelector('.course-heading a.back');
if(back){
  const breadcrumb=node('nav',undefined,'training-breadcrumbs');
  breadcrumb.setAttribute('aria-label','Путь по обучению');
  breadcrumb.append(link('/training/','← Обучение ОСК'),link('/training/#product-course-title','Все курсы'));
  back.replaceWith(breadcrumb);
}
const outline=node('details',undefined,'course-outline');
outline.append(node('summary','Содержание курса и прогресс'),...sidebar.childNodes);
sidebar.append(outline);
const groupPreferences=new Map();
const narrow=window.matchMedia('(max-width:760px)');
const updateOutline=()=>{outline.open=!narrow.matches;};
updateOutline();
narrow.addEventListener?.('change',updateOutline);

function save(){try{localStorage.setItem(storageKey,JSON.stringify(state))}catch{}}
function link(href,text,cls){const el=node('a',text,cls);el.href=href;return el}
function table(data){const wrap=node('div',undefined,'table-wrap'),t=node('table'),thead=node('thead'),row=node('tr');data.heads.forEach(x=>row.append(node('th',x)));thead.append(row);const body=node('tbody');data.rows.forEach(values=>{const r=node('tr');values.forEach((x,i)=>{const cell=node('td',x);cell.dataset.label=data.heads[i];r.append(cell)});body.append(r)});t.append(thead,body);wrap.append(t);return wrap}
function flow(parts){const figure=node('figure',undefined,'course-diagram'),chain=node('div',undefined,'link-diagram');parts.forEach(([title,text])=>{const part=node('div');part.append(node('strong',title),node('span',text));chain.append(part)});figure.append(chain);return figure}
function blocks(values,parent=content){values.forEach(b=>{const section=node('section');section.append(node('h3',b.title));b.paragraphs.forEach(p=>section.append(node('p',p)));if(b.diagram)section.append(diagram(b.diagram));if(b.flow)section.append(flow(b.flow));if(b.image)section.append(illustration(b.image));if(b.items){const list=node('ul');b.items.forEach(x=>list.append(node('li',x)));section.append(list)}if(b.table)section.append(table(b.table));if(b.note)section.append(node('p',b.note,'note'));parent.append(section)})}
function illustration(data){const figure=node('figure',undefined,'lesson-photo'+(data.src.endsWith('.svg')?' lesson-schematic':'')),img=node('img'),caption=node('figcaption');img.src=data.src;img.alt=data.alt;img.loading='lazy';img.decoding='async';caption.append(node('p',data.caption));if(data.src.endsWith('.svg')){const larger=link(data.src,'Открыть схему крупнее');larger.target='_blank';larger.rel='noopener';larger.className='diagram-full-size';caption.append(larger)}const credit=node('p',undefined,'photo-credit');if(data.credit)credit.textContent=data.credit;else{credit.append(document.createTextNode('Фото: '+data.author+' · '),link(data.sourceUrl,'Источник'),document.createTextNode(' · '),link(data.licenseUrl,data.license),document.createTextNode('. '+data.changes));credit.querySelectorAll('a').forEach(a=>{a.target='_blank';a.rel='noopener noreferrer'})}caption.append(credit);figure.append(img,caption);return figure}
function diagram(kind){const figure=node('figure',undefined,'course-diagram');if(kind==='link'){const chain=node('div',undefined,'link-diagram');for(const [label,text] of [['Передатчик','Электрический сигнал в оптический'],['Кабельная линия','Кабель, сварки и соединения'],['Приёмник','Оптический сигнал в электрический']]){const part=node('div');part.append(node('strong',label),node('span',text));chain.append(part)}figure.append(chain,node('figcaption','Каждый элемент влияет на результат. Скорость передачи зависит от оборудования и параметров линии.'));return figure}const wrap=node('div',undefined,'cross-diagram'),ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 300 300');svg.setAttribute('role','img');svg.setAttribute('aria-label','Условное сечение многомодульного кабеля: оболочка, защитные слои, модули с волокнами и центральный силовой элемент');function circle(cx,cy,r,fill){const c=document.createElementNS(ns,'circle');for(const [k,v] of Object.entries({cx,cy,r,fill}))c.setAttribute(k,v);svg.append(c)}circle(150,150,142,'#21394e');circle(150,150,121,'#aebcca');circle(150,150,103,'#eaf1f6');circle(150,150,24,'#648db4');for(let i=0;i<6;i++){let a=i*Math.PI/3,x=150+65*Math.cos(a),y=150+65*Math.sin(a);circle(x,y,25,['#5482bd','#58a694','#d6a351','#b382aa','#7499ab','#c87d69'][i]);circle(x,y,18,'#fff');for(let j=0;j<4;j++){let t=j*Math.PI/2;circle(x+8*Math.cos(t),y+8*Math.sin(t),3.5,['#2066ba','#da8b36','#4b9378','#a16ca9'][j])}}for(const [n,x,y,color] of [[1,150,23,'#fff'],[2,150,47,'#21394e'],[3,215,155,'#21394e'],[4,150,155,'#fff']]){const text=document.createElementNS(ns,'text');text.setAttribute('x',x);text.setAttribute('y',y);text.setAttribute('fill',color);text.setAttribute('font-size','15');text.setAttribute('font-weight','700');text.setAttribute('text-anchor','middle');text.textContent=n;svg.append(text)}const list=node('ol');for(const text of ['Наружная оболочка','Защитные слои: зависят от конструкции','Оптические модули с волокнами','Центральный силовой элемент'])list.append(node('li',text));wrap.append(svg,list);figure.append(wrap,node('figcaption','Учебная схема без масштаба и привязки к конкретной марке. Состав слоёв проверяют по спецификации.'));return figure}
function practice(value,parent=content,title='Попробуйте самостоятельно'){const section=node('section',undefined,'practice');section.append(node('h3',title),node('p',value.task));const details=node('details'),summary=node('summary','Сравнить с разбором');details.append(summary,node('p',value.answer),node('h4','Что должно быть в вашем ответе'));const list=node('ul');value.criteria.forEach(x=>list.append(node('li',x)));details.append(list);section.append(details);parent.append(section)}
function beginner(){
  content.append(node('div','КОРОТКИЙ СТАРТ','lesson-kicker'),node('h2','Что важно продавцу'),
    node('p',starter.purpose,'lesson-goal'));
  const kit=node('section',undefined,'beginner-kit');
  kit.append(node('h3','Уточни у клиента до расчёта'));
  const questions=node('ul');
  starter.questions.forEach(q=>questions.append(node('li',q)));
  const stop=node('p',undefined,'beginner-click');
  stop.append(node('strong','Стоп: '),document.createTextNode(starter.stop));
  kit.append(questions,stop);
  const worked=node('details',undefined,'practice');
  worked.append(node('summary','Попробовать на примере'),node('p',starter.example.task));
  const answer=node('details');
  answer.append(node('summary','Посмотреть разбор'),node('p',starter.example.answer));
  worked.append(answer);
  kit.append(worked);
  content.append(kit,node('h3','Первые уроки для работы с заявкой'));
  const steps=node('ol',undefined,'beginner-priority');
  for(const [id,title] of starter.priority){
    const row=node('li');
    row.append(link('#'+id,title));
    steps.append(row);
  }
  content.append(steps,link('#cases','Открыть практикум','onboarding-primary'),
    node('p','Полная программа и проверка знаний доступны в меню курса.','lesson-kicker'));
}
function cases(){content.append(node('div','ИТОГОВАЯ ПРАКТИКА','lesson-kicker'),node('h2','Практикум: '+course.cases.length+' рабочие ситуации'),node('p','Подготовьте ответ до открытия разбора. Для каждой ситуации сформулируйте решение, его обоснование, сообщение клиенту и следующую запись в карточке. Затем сравните ответ с критериями.','lesson-goal'));course.cases.forEach(c=>{practice(c,content,c.title);const refs=node('p',undefined,'case-links');refs.append(node('span','Повторить: '));c.lessons.forEach(id=>{const l=course.lessons.find(x=>x.id===id);refs.append(link('#'+id,l.title))});content.append(refs)})}
function navigation(){
  const nav=$('lesson-nav');
  const query=PortalSearch.value($('lesson-search')).trim().toLocaleLowerCase('ru');
  for(const group of nav.querySelectorAll('details[data-module]')){
    if(group.dataset.filtered==='no')groupPreferences.set(group.dataset.module,group.open);
  }
  nav.replaceChildren();
  const activeModule=course.lessons.find(l=>l.id===current)?.module;
  let count=0,lastModule='',parent=nav;
  function group(label,openByDefault){
    const disclosure=node('details',undefined,'cable-nav-group');
    disclosure.dataset.module=label;
    disclosure.dataset.filtered=query?'yes':'no';
    disclosure.open=Boolean(query)||openByDefault||(groupPreferences.get(label)??false);
    const list=node('div');
    disclosure.append(node('summary',label),list);
    nav.append(disclosure);
    return list;
  }
  if(starter){const start=link('#start','Короткий старт','lesson-link');if(current==='start')start.setAttribute('aria-current','page');nav.append(start)}
  course.lessons.forEach((l,i)=>{
    if(query&&!JSON.stringify(l).toLocaleLowerCase('ru').includes(query))return;
    count++;
    if(l.module!==lastModule){parent=group(l.module,l.module===activeModule||(!activeModule&&i===0&&current==='start'));lastModule=l.module}
    const a=link('#'+l.id,'','lesson-link'+(state.completed.includes(l.id)?' completed':''));
    a.append(node('span',String(i+1).padStart(2,'0'),'lesson-number'),node('span',l.title));
    if(current===l.id)a.setAttribute('aria-current','page');
    parent.append(a);
  });
  $('search-empty').hidden=count>0;
  const resources=[['cases','Практикум: '+course.cases.length+' ситуации'],['memos','Рабочие памятки'],['glossary','Словарь терминов'],['quiz','Проверка знаний'],['sources','Источники']];
  const resourceList=group('Практика и справочник',resources.some(([id])=>id===current));
  for(const [id,title] of resources){const a=link('#'+id,title,'lesson-link');if(current===id)a.setAttribute('aria-current','page');resourceList.append(a)}
  $('progress-label').textContent=state.completed.length+' из '+course.lessons.length+' уроков';
  $('course-progress').max=course.lessons.length;
  $('course-progress').value=state.completed.length;
}
function sources(keys,parent=content){const area=node('section',undefined,'sources');area.append(node('h3','Материалы для углубления'));const list=node('ul');keys.forEach(key=>{const [label,url]=course.sources[key],li=node('li'),a=link(url,label);a.target='_blank';a.rel='noopener noreferrer';li.append(a);list.append(li)});area.append(list);parent.append(area)}
function lesson(l){const i=course.lessons.indexOf(l);content.append(node('div','Урок '+(i+1)+' из '+course.lessons.length+' · '+l.minutes+' минут','lesson-kicker'),node('h2',l.title),node('p',l.goal,'lesson-goal'));
if(starter?.lessons?.[l.id]){const result=node('aside',undefined,'beginner-click');result.append(node('p','ЧТО СДЕЛАТЬ В ЗАЯВКЕ','eyebrow'),node('p',starter.lessons[l.id]));content.append(result)}
blocks(l.blocks);practice(l.practice);if(l.sources.length)sources(l.sources);const footer=node('footer',undefined,'lesson-footer'),label=node('label',undefined,'completion'),check=node('input');check.type='checkbox';check.checked=state.completed.includes(l.id);check.addEventListener('change',()=>{state.completed=state.completed.filter(x=>x!==l.id);if(check.checked)state.completed.push(l.id);save();navigation()});label.append(check,node('span','Я изучил(а) урок и могу применить его в разговоре с клиентом'));footer.append(label);const pager=node('nav',undefined,'lesson-pager');pager.setAttribute('aria-label','Переход между уроками');pager.append(i?link('#'+course.lessons[i-1].id,'Предыдущий урок'):link('/training/','Все обучение'),link('#'+(course.lessons[i+1]?.id||'quiz'),i===course.lessons.length-1?'Проверить знания':'Следующий урок'));footer.append(pager);content.append(footer)}
function quiz(){content.append(node('h2','Проверка знаний'),node('p',course.quiz.length+' вопросов: технические решения, расчёты и ситуации продажи. Сначала пройдите уроки и практикум. После проверки у каждого ответа будет объяснение и ссылка на нужный урок.','lesson-goal'));const result=node('div',undefined,'quiz-result');result.hidden=true;result.tabIndex=-1;result.setAttribute('role','status');content.append(result);if(state.lastScore)content.append(node('p','Последняя попытка в этом браузере: '+state.lastScore+' правильных ответов.','lesson-kicker'));const form=node('form'),feedback=[];course.quiz.forEach((q,i)=>{const field=node('fieldset',undefined,'quiz-question');field.append(node('legend',(i+1)+'. '+q.question));q.options.forEach((option,j)=>{const label=node('label',undefined,'quiz-option'),input=node('input');input.type='radio';input.name='q'+i;input.value=j;input.required=true;label.append(input,node('span',option));field.append(label)});const f=node('div',undefined,'quiz-feedback');f.hidden=true;feedback.push(f);field.append(f);form.append(field)});const actions=node('div',undefined,'quiz-actions'),submit=node('button','Проверить ответы','primary'),again=node('button','Пройти заново');submit.type='submit';again.type='button';again.hidden=true;again.addEventListener('click',()=>{quizReset();content.scrollIntoView({block:'start'})});actions.append(submit,again);form.append(actions);form.addEventListener('submit',e=>{e.preventDefault();let score=0;const data=new FormData(form);course.quiz.forEach((q,i)=>{const correct=Number(data.get('q'+i))===q.answer;if(correct)score++;const f=feedback[i];f.hidden=false;f.className='quiz-feedback '+(correct?'correct':'wrong');f.textContent=(correct?'Верно. ':'Нужно повторить. Правильный ответ: '+q.options[q.answer]+'. ')+q.explanation;const lesson=course.lessons.find(x=>x.id===q.lesson);f.append(document.createTextNode(' '),link('#'+lesson.id,'Повторить: '+lesson.title))});form.querySelectorAll('input').forEach(x=>x.disabled=true);submit.hidden=true;again.hidden=false;result.hidden=false;result.replaceChildren(node('h3',score+' из '+course.quiz.length+' правильных ответов'),node('p',score===course.quiz.length?'Все ответы верны. Проверьте себя на ситуациях практикума: там нужно самостоятельно составить решение и ответ клиенту.':'Разберите ошибки по ссылкам под вопросами, затем пройдите попытку заново. Результат самопроверки не заменяет разбор реальной заявки.'));state.lastScore=score+' из '+course.quiz.length;save();result.focus();result.scrollIntoView({block:'start'})});content.append(form)}
function quizReset(){content.replaceChildren();quiz()}
function render(scroll=false){let id=location.hash.slice(1);const lessonItem=course.lessons.find(l=>l.id===id);if(!lessonItem&&!['quiz','glossary','sources','cases','memos'].includes(id))id=starter?'start':course.lessons[0].id;current=id;content.replaceChildren();if(id==='start')beginner();else if(id==='quiz')quiz();else if(id==='cases')cases();else if(id==='memos'){content.append(node('h2','Рабочие памятки'),node('p','Используйте как основу запроса, сравнения и проверки КП. Неизвестные поля оставляйте для уточнения, не подставляйте примерные данные.','lesson-goal'));blocks(course.memos)}else if(id==='glossary'){content.append(node('h2','Словарь терминов'));const dl=node('dl',undefined,'glossary');course.glossary.forEach(([term,text])=>dl.append(node('dt',term),node('dd',text)));content.append(dl)}else if(id==='sources'){content.append(node('h2','Источники и применение материалов'),node('p',course.sourceNote),node('p','Каталоги и спецификации по ссылкам могут обновляться. Учебные примеры не заменяют документацию отгружаемого товара. Для реальной замены берут документы на обе конкретные позиции.'),node('p','Материалы проверены: '+course.updated+'. Наличие и коммерческие цены смотрите в текущем складе и прайсе.'));sources(Object.keys(course.sources));}else lesson(course.lessons.find(l=>l.id===id));navigation();document.title=(course.lessons.find(l=>l.id===id)?.title||{start:'Короткий старт',quiz:'Проверка знаний',glossary:'Словарь терминов',sources:'Источники',cases:'Практикум',memos:'Рабочие памятки'}[id])+' · Обучение ОСК';if(scroll){
  if(narrow.matches){
    outline.open=false;
    const heading=content.querySelector('h2');
    if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true})}
  }
  content.scrollIntoView({block:'start'});
}}
PortalSearch.bind($('lesson-search'),()=>course&&navigation());$('reset-progress').addEventListener('click',()=>{if(!confirm('Сбросить отметки изученных уроков и результат самопроверки в этом браузере?'))return;state={completed:[]};save();render()});
try{const coursePath=document.querySelector('.course-page').dataset.course||'/training/optical-cable/course.json';
const beginnerData=fetch('/training/beginner.json',{cache:'no-store'}).then(r=>r.ok?r.json():null).catch(()=>null);
const response=await fetch(coursePath,{cache:'no-store'});if(!response.ok)throw Error(response.status===403?'Раздел доступен только администратору.':'Не удалось загрузить материалы. Обновите страницу.');course=await response.json();starter=(await beginnerData)?.[coursePath.split('/')[2]];storageKey='osk-training:'+course.version+':'+window.CURRENT_USER.login;try{const saved=JSON.parse(localStorage.getItem(storageKey));if(saved&&Array.isArray(saved.completed))state={completed:[...new Set(saved.completed.filter(id=>course.lessons.some(l=>l.id===id)))],lastScore:typeof saved.lastScore==='string'?saved.lastScore:undefined}}catch{}render();window.addEventListener('hashchange',()=>render(true))}catch(e){content.replaceChildren(node('h2','Материалы недоступны'),node('p',e.message,'error'),link('/training/','Вернуться в обучение'))}
})();
