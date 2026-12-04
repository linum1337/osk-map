((root)=>{'use strict';
const n=v=>String(v||'').toLowerCase().replace(/ё/g,'е');
function profile(e,g){
 const s={...g,...(e.attributes||{})},app=n(s.application),text=n(e.constructionDescription);
 if(/помещен/.test(app)&&!/подвес|самонесущ|воздушн/.test(app))return null;
 if(/не (?:предназначен\w*|допуска\w*)[^.]{0,40}подвес|только.*помещен/.test(app+' '+text))return null;
 let mode='';if(/^opgw|^groundwire/.test(e.group))mode='opgw';else if(/^eight|^drop-eight/.test(e.group))mode='eight';else if(['aramid','glass','aramid-central','aerial-dielectric-unspecified','drop-round','drop-buffer-aramid','drop-tube-aramid'].includes(e.group))mode='round';else if(['drop','drop-bare','drop-flat-tube'].includes(e.group))mode='flat';
 const aerial=/подвес|самонесущ|воздушн/.test(app+' '+text);if(!mode&&!aerial)return null;
 const strength=n(s.strength),material=mode==='eight'&&!/или|уточн|по исполн/.test(strength)?/стальн/.test(strength)?'steel':/стеклопласт|стеклопрут/.test(strength)?'frp':'':'';
 return {id:e.id,mode,material,confirmPassport:!aerial&&mode!=='opgw',mark:e.mark};
}
const numbers=v=>(String(v).match(/\d+(?:[.,]\d+)?/g)||[]).map(x=>Number(x.replace(',','.')));
const positive=v=>Number.isFinite(v)&&v>0;
function range(v){if(/\d\s*[×хx]\s*\d/i.test(v))return null;const a=numbers(v);if(a.length===2&&a[0]<=a[1])return {min:a[0],max:a[1]};if(a.length===1&&/до|≤|не более/i.test(v))return {min:null,max:a[0]};return null;}
function load(p,kind){
 const f=p.cableFit||{};
 if(kind==='cableMdrn')return positive(f.maxCableMdrnKN)?f.maxCableMdrnKN:null;
 if(kind==='cableTension')return positive(f.maxCableTensionKN)?f.maxCableTensionKN:null;
 if(kind==='holding')return positive(f.holdingStrengthKN)?f.holdingStrengthKN:null;
 const pattern=kind==='breaking'?/разрушающая нагрузка/i:kind==='working'?/рабочая нагрузка|рабочее тяжение/i:kind==='maximum'?/максимально допустимая нагрузка/i:null;
 if(!pattern)return null;
 const values=(p.properties||[]).filter(([k])=>pattern.test(k)).map(([,v])=>numbers(v)).filter(a=>a.length===1).map(a=>a[0]);
 if(kind==='working')for(const v of [f.workingLoadKN,f.maxCableWorkingTensionKN])if(positive(v))values.push(v);
 return values.length&&new Set(values).size===1?values[0]:null;
}
function flat(p){for(const [k,v] of p.properties||[]){if(!/размер.*(?:плоского кабеля|кабеля)|диаметр кабеля \(волс\)/i.test(k))continue;const a=numbers(v);if(/высота.*ширина/i.test(v)){if(a.length===2)return {hMin:null,h:a[0],w:a[1]};if(a.length===3&&/высота.*от.*до.*ширина/i.test(v))return {hMin:a[0],h:a[1],w:a[2]};}if(a.length===2&&/\d\s*[×хx]\s*\d/i.test(v))return {hMin:null,h:a[0],w:a[1]};}return null;}
function diameter(p){for(const [k,v] of p.properties||[])if(/диаметр.*(?:кабел|зажимаемого|трос)|емкость зажима/i.test(k)){const r=range(v);if(r)return r;}return null;}
function geometry(p,q){
 const fit=p.cableFit||{},modes=fit.modes||[];
 if(q.mode==='opgw'){if(!modes.includes('opgw')&&(!/окгт|грозотрос/i.test(p.cableType||'')||p.grip!=='Грозотрос'))return false;}
 else if(q.mode==='eight'){if(p.cableType!=='Кабель типа «8»'||p.grip!=='Несущий элемент'||!fit.messengerMaterials?.includes(q.material))return false;}
 else if(q.mode==='round'){if(!modes.includes('round')&&(p.cableType!=='Круглый самонесущий'||p.grip!=='Оболочка кабеля'))return false;}
 else if(q.mode==='flat'){
  if(p.cableType!=='Плоский'&&!/плоск/i.test(p.name+' '+(p.properties||[]).filter(([k])=>/тип кабеля/i.test(k)).map(([,v])=>v).join(' ')))return false;
  const f=flat(p);return !!f&&[q.height,q.width].every(positive)&&q.height<=f.h&&(f.hMin===null||q.height>=f.hMin)&&q.width<=f.w;
 }else return false;
 const r=diameter(p),lo=positive(q.diameterMin)?q.diameterMin:q.diameter,hi=positive(q.diameterMax)?q.diameterMax:q.diameter;
 return !!r&&positive(lo)&&positive(hi)&&lo<=hi&&(r.min===null||lo>=r.min)&&hi<=r.max;
}
function matchingLoad(p,kind,required){
 if(kind==='cableMdrn'){
  const rated=load(p,'cableMdrn');
  if(rated!==null)return {value:rated,kind:'cableMdrn'};
  const cableTension=load(p,'cableTension');
  if(cableTension!==null)return {value:cableTension,kind:'cableTension'};
  kind='working';
 }
 if(kind==='working'&&p.cableFit?.workingTensionChoicesKN?.length&&positive(required)){
  const choices=p.cableFit.workingTensionChoicesKN.filter(value=>value>=required).sort((a,b)=>a-b);
  return {value:choices[0]??null,kind};
 }
 return {value:load(p,kind),kind};
}
function matches(p,q){
 if(p.sourceConflict||p.purpose!==q.purpose||!positive(q.load)||!geometry(p,q))return false;
 const l=matchingLoad(p,q.loadKind,q.load).value;if(l===null||l<q.load)return false;
 if(q.loadKind==='holding'&&p.cableFit?.holdingStrengthQualifier==='до')return false;
 const f=p.cableFit||{};
 if(f.configurationRequired&&positive(q.diameterMin)&&positive(q.diameterMax)&&q.diameterMax!==q.diameterMin)return false;
 // A specified site constraint requires a published limit of the same kind.
 if(positive(q.span)&&(!positive(f.spanMaxM)||q.span>f.spanMaxM))return false;
 if(Number.isFinite(q.angle)&&q.angle>=0&&(!Number.isFinite(f.angleMaxDeg)||q.angle>f.angleMaxDeg))return false;
 if(q.shell==='tracking'&&!f.shells?.includes('tracking'))return false;
 return true;
}
function executionValues(v,mode){
 // The optical body's diameter is never a messenger's diameter.
 const q={loadKind:'cableMdrn',load:v.ratedTensionKN};
 if(mode==='eight'&&v.diameterRole!=='messenger'||v.diameterRole==='opticalBody')return q;
 if(mode==='flat'&&Array.isArray(v.dimensionsMm)&&v.dimensionsMm.length===2){q.height=Math.min(...v.dimensionsMm);q.width=Math.max(...v.dimensionsMm);}
 else if(mode!=='flat'&&positive(v.diameterMm))q.diameter=v.diameterMm;
 if(mode!=='flat'&&Array.isArray(v.diameterRangeMm)&&v.diameterRangeMm.length===2){q.diameterMin=v.diameterRangeMm[0];q.diameterMax=v.diameterRangeMm[1];}
 if(mode!=='flat'&&positive(v.diameterMm)&&positive(v.diameterToleranceMm)){q.diameterMin=v.diameterMm-v.diameterToleranceMm;q.diameterMax=v.diameterMm+v.diameterToleranceMm;}
 return q;
}
const api={profile,range,load,flat,matches,geometry,executionValues,matchingLoad};
if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}root.cableHardware=api;
if(typeof document==='undefined')return;let catalogue,specifications;
const el=(tag,text)=>{const a=document.createElement(tag);if(text!==undefined)a.textContent=text;return a;};
const link=(text,url)=>{const a=el('a',text);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;};
const fmt=v=>positive(v)?v.toLocaleString('ru-RU'):'—';
const loadNames={cableMdrn:'МДРН кабеля',cableTension:'Допустимое тяжение кабеля',working:'Рабочая нагрузка',holding:'Прочность заделки',breaking:'Разрушающая нагрузка',maximum:'Максимально допустимая нагрузка'};
function getData(){
 if(!catalogue)catalogue=fetch('/references/hardware/hardware.json',{cache:'no-store'}).then(async r=>{if(!r.ok)throw Error();return (await r.json()).products;}).catch(e=>{catalogue=null;throw e;});
 return catalogue;
}
function getSpecifications(){
 if(!specifications)specifications=fetch('/references/hardware/cable-specifications.json',{cache:'no-store'}).then(async r=>{
  if(!r.ok)throw Error();const data=await r.json(),entries={};
  for(const [id,e] of Object.entries(data.entries))entries[id]={sources:e.sourceIds.map(key=>data.sources[key]),variants:e.variantIds.map(key=>data.variants[key])};
  return entries;
 }).catch(e=>{specifications=null;throw e;});
 return specifications;
}
root.cableHardwareButton=(entry,group,maker)=>{if(!root.CURRENT_USER?.permissions?.referenceHardware)return null;const p=profile(entry,group);if(!p)return null;const b=el('button','Подобрать арматуру');b.type='button';b.className='find-analog';b.onclick=()=>open(p,maker);return b;};
function open(p,maker){
 const d=el('dialog'),form=el('form'),fields=el('div'),results=el('div'),status=el('p'),specs=el('section');
 d.className='hardware-dialog cable-hardware-dialog';fields.className='hardware-filters';status.setAttribute('role','status');
 const close=el('button','Закрыть');close.type='button';close.onclick=()=>d.close();
 d.append(close,el('h2','Арматура для '+p.mark),el('p',maker||''),specs,form,status,results);form.append(fields);
 const controls={},fieldHelp={};const help=root.hardwareParameterHelp,context=()=>({mode:controls.mode?.value,loadKind:controls.loadKind?.value});
 function label(key,text){if(fieldHelp[key])fieldHelp[key].setLabel(text);else controls[key].parentElement.firstChild.textContent=text;}
 let diameterBounds=null,diameterNote=null;
 function select(key,label,options,value){const wrap=el('label',label),s=el('select');s.required=true;s.name=key;for(const [v,t] of options){const option=new Option(t,v);option.title=help?.field(key,v,context())||'';s.append(option);}s.value=value||'';wrap.append(s);fields.append(wrap);controls[key]=s;fieldHelp[key]=help?.attach(wrap,s,key,context);return s;}
 function number(key,label,required=true){const wrap=el('label',label),a=el('input');a.type='number';a.min='0.001';a.step='any';a.name=key;a.required=required;wrap.append(a);fields.append(wrap);controls[key]=a;fieldHelp[key]=help?.attach(wrap,a,key,context);return wrap;}
 const mode=select('mode','Тип подвесного кабеля',[['','Выберите тип'],['round','Круглый самонесущий'],['flat','Плоский'],['eight','С выносным несущим элементом'],['opgw','ОКГТ / грозотрос']],p.mode);if(p.mode)mode.disabled=true;
 select('purpose','Назначение',[['Натяжное крепление','Натяжное крепление'],['Поддерживающее крепление','Поддерживающее крепление']],'Натяжное крепление');
 const material=select('material','Материал выносного элемента',[['','Выберите материал'],['steel','Стальная проволока / трос'],['frp','Стеклопластик']],p.material);if(p.material)material.disabled=true;
 const diameterField=number('diameter','Диаметр кабеля, мм'),heightField=number('height','Высота плоского кабеля, мм'),widthField=number('width','Ширина плоского кабеля, мм');
 const criterion=select('loadKind','Подбор по нагрузке',Object.entries(loadNames),'cableMdrn');
 const loadField=number('load','МДРН кабеля, кН');
 const shell=select('shell','Оболочка',[['ordinary','Обычная'],['tracking','Трекингостойкая']],'ordinary');
 number('span','Длина пролёта, м (при необходимости)',false);
 number('angle','Угол поворота, ° (при необходимости)',false);controls.angle.min='0';
 const hint=el('p');hint.className='cable-fit-hint';form.append(hint);
 if(p.confirmPassport){const wrap=el('label'),check=el('input');check.type='checkbox';check.required=true;wrap.append(document.createTextNode('Подвес допускается паспортом кабеля'),check);help?.attach(wrap,check,'passport');form.append(wrap);}
 const submit=el('button','Подобрать');submit.type='submit';form.append(submit);
 function reset(){results.replaceChildren();status.textContent='';}
 function describeCriterion(){
  label('load',loadNames[criterion.value]+', кН');
  hint.textContent=criterion.value==='cableMdrn'?'Диаметр — по конкретному исполнению кабеля. Используется допустимая МДРН, указанная изготовителем зажима; если она не указана, рабочая нагрузка зажима должна быть не меньше МДРН кабеля. Прочность заделки не заменяет рабочую нагрузку.':'Нагрузка — по проекту линии или требованиям к зажиму. Прочность заделки, рабочее усилие и разрушающая нагрузка — разные параметры.';
 }
 criterion.onchange=()=>{controls.load.value='';describeCriterion();reset();};describeCriterion();
 function visibility(){const m=mode.value;diameterField.hidden=m==='flat';controls.diameter.required=!diameterField.hidden;heightField.hidden=widthField.hidden=m!=='flat';controls.height.required=controls.width.required=m==='flat';material.parentElement.hidden=m!=='eight';material.required=m==='eight';shell.parentElement.hidden=m==='eight';label('diameter',m==='eight'?'Диаметр несущего элемента с оболочкой, мм':m==='opgw'?'Диаметр ОКГТ / грозотроса, мм':'Диаметр кабеля, мм');reset();}
 mode.onchange=visibility;visibility();for(const control of Object.values(controls))control.addEventListener('input',reset);
 controls.diameter.addEventListener('input',()=>{diameterBounds=null;controls.diameter.required=mode.value!=='flat';if(diameterNote)diameterNote.textContent='Подбор по введённому диаметру: '+(controls.diameter.value||'—')+' мм';});
 const specStatus=el('p','Загружаю характеристики кабеля…');specStatus.setAttribute('role','status');specs.append(specStatus);
 getSpecifications().then(all=>{if(!d.open)return;const data=all[p.id];specs.replaceChildren();if(!data)return;
  const variants=data.variants||[];
  if(variants.length){
   const title=el('label','Исполнение кабеля'),search=el('input'),choice=el('select');search.type='search';search.placeholder='Марка, число волокон, диаметр';search.setAttribute('aria-label','Поиск исполнения кабеля');choice.setAttribute('aria-label','Исполнение кабеля');
   const details=el('div');details.className='cable-execution-details';
   const caption=v=>[v.label||p.mark,v.fibres?'ОВ: '+v.fibres:'',v.dimensionsMm?v.dimensionsMm.map(fmt).join(' × ')+' мм':v.diameterRangeMm?v.diameterRangeMm.map(fmt).join('–')+' мм':fmt(v.diameterMm)+(v.diameterToleranceMm?'±'+fmt(v.diameterToleranceMm):'')+' мм',fmt(v.ratedTensionKN)+' кН'].filter(Boolean).join(' · ');
   function fill(){const previous=choice.value;choice.replaceChildren(new Option('Выберите исполнение или введите параметры ниже',''));for(const v of variants)if(n(caption(v)).includes(n(search.value))){const option=new Option(caption(v),v.id);option.title=(help?.field('execution')||'')+' '+caption(v);choice.append(option);}if([...choice.options].some(o=>o.value===previous))choice.value=previous;else if(previous&&choice.onchange)choice.onchange();}
   fill();search.oninput=fill;search.title=help?.field('executionSearch')||'';
   choice.onchange=()=>{const v=variants.find(x=>x.id===choice.value);details.replaceChildren();reset();diameterBounds=null;diameterNote=null;if(!v){for(const key of ['diameter','height','width','load'])controls[key].value='';controls.diameter.required=mode.value!=='flat';return;}const values=executionValues(v,mode.value);for(const key of ['diameter','height','width','load'])controls[key].value=values[key]??'';criterion.value='cableMdrn';describeCriterion();for(const item of Object.values(fieldHelp))item?.update();
    if(positive(values.diameterMin)&&positive(values.diameterMax)){diameterBounds={diameterMin:values.diameterMin,diameterMax:values.diameterMax};controls.diameter.required=false;diameterNote=el('p','Диапазон диаметра для подбора: '+fmt(values.diameterMin)+'–'+fmt(values.diameterMax)+' мм. Для конкретной партии можно ввести диаметр из паспорта.');diameterNote.title=help?.field('diameterBounds')||'';details.append(diameterNote);}else controls.diameter.required=mode.value!=='flat';
    const table=el('table');table.className='hardware-product-specs';const body=el('tbody');for(const [k,x] of v.sourceProperties){const row=el('tr');const name=el('th',k),value=el('td',x);help?.decorate(name,k,x);help?.decorate(value,k,x);row.append(name,value);body.append(row);}table.append(body);const disclosure=el('details');disclosure.append(el('summary','Характеристики исполнения'),table);details.append(disclosure,link('Страница производителя',v.source));
   };
   title.append(search,choice);help?.attach(title,choice,'execution');specs.append(title,details);
  }
  if(data.sources?.length){const disclosure=el('details');disclosure.className='cable-source-tables';disclosure.append(el('summary','Технические характеристики производителя'));for(const source of data.sources){disclosure.append(link(source.title||'Производитель',source.url));if(source.properties?.length){const dl=el('dl');for(const [k,v] of source.properties)dl.append(el('dt',k),el('dd',v));disclosure.append(dl);}for(const rows of source.tables||[]){const wrap=el('div'),table=el('table'),body=el('tbody');wrap.className='hardware-scroll';table.className='hardware-product-specs';for(const cells of rows){const row=el('tr');for(const cell of cells)row.append(el('td',cell||'—'));body.append(row);}table.append(body);wrap.append(table);disclosure.append(wrap);}}specs.append(disclosure);}
 }).catch(()=>{if(d.open)specStatus.textContent='Не удалось загрузить характеристики кабеля. Повторите открытие карточки.';});
 form.onsubmit=async event=>{
  event.preventDefault();if(!form.reportValidity())return;submit.disabled=true;status.textContent='Подбираю арматуру…';results.replaceChildren();
  try{const products=await getData();if(!d.open)return;const q={};for(const [key,c] of Object.entries(controls))q[key]=c.type==='number'?(c.value===''?null:Number(c.value)):c.value;if(diameterBounds)Object.assign(q,diameterBounds);
   const found=products.filter(product=>matches(product,q)).sort((a,b)=>matchingLoad(a,q.loadKind,q.load).value-matchingLoad(b,q.loadKind,q.load).value||a.brand.localeCompare(b.brand,'ru'));
   status.textContent=found.length?'':'Арматура с указанными параметрами не найдена.';
   if(found.length){const wrap=el('div'),table=el('table'),head=el('thead'),body=el('tbody'),h=el('tr');wrap.className='hardware-scroll';table.className='cable-hardware-results';for(const text of ['Изделие','Размер кабеля / несущего элемента','Нагрузки и условия','Предложения'])h.append(el('th',text));head.append(h);table.append(head,body);
    for(const product of found){const row=el('tr'),name=el('td'),dim=el('td'),effort=el('td'),actions=el('td'),img=el('img');img.src=product.image;img.alt=product.name;img.loading='lazy';const photo=link('',product.image);photo.append(img);name.append(photo,el('strong',product.name),el('p',product.brand));if(product.imageCaption)name.append(el('small',product.imageCaption));if(product.cableFit?.configurationRequired)name.append(el('p','Исполнение по диаметру '+fmt(q.diameter)+' мм и рабочему усилию '+fmt(matchingLoad(product,q.loadKind,q.load).value)+' кН'));
     for(const [k,v] of (product.properties||[]).filter(([k])=>/диаметр.*(?:кабел|зажимаемого|трос)|емкость зажима|размер.*(?:плоского кабеля|кабеля)/i.test(k))){const item=el('p',k+': '+v);help?.decorate(item,k,v);dim.append(item);}
     for(const kind of ['cableMdrn','cableTension','working','holding','breaking','maximum']){const value=kind==='working'&&product.cableFit?.configurationRequired?matchingLoad(product,kind,q.load).value:load(product,kind);if(value!==null){const item=el('p',loadNames[kind]+': '+fmt(value)+' кН'+(kind==='holding'&&product.cableFit?.holdingStrengthQualifier?' ('+product.cableFit.holdingStrengthQualifier+')':''));item.title=help?.field('loadKind',kind)||'';effort.append(item);}}
     for(const [k,v] of product.properties||[])if(/прол[её]т|угол|протектор|коуш/i.test(k)){const item=el('p',k+': '+v);help?.decorate(item,k,v);effort.append(item);}
     actions.append(root.hardwareDescriptionButton(product));const price=root.referencePriceLink?.(product.name,'hardware');if(price)actions.append(price);
     const details=el('details');details.append(el('summary','Все характеристики'));for(const [k,v] of product.properties||[]){const item=el('p',k+': '+v);help?.decorate(item,k,v);details.append(item);}name.append(details);row.append(name,dim,effort,actions);body.append(row);
    }wrap.append(table);results.append(wrap);
   }
  }catch{if(d.open)status.textContent='Не удалось загрузить арматуру. Повторите подбор.';}finally{submit.disabled=false;}
 };
 document.body.append(d);d.addEventListener('close',()=>d.remove(),{once:true});d.showModal();
}
})(typeof window==='undefined'?globalThis:window);
