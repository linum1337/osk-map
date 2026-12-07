((root)=>{'use strict';
const fit=typeof module!=='undefined'&&module.exports?require('./cable-fit.js'):root.cableHardware;
const positive=v=>Number.isFinite(v)&&v>0;
const choices=[['brand','Бренд'],['purpose','Назначение'],['cableType','Тип кабеля'],['mechanism','Устройство'],['grip','Место захвата']];
const loads=[['working','Рабочая нагрузка'],['cableMdrn','МДРН кабеля'],['cableTension','Допустимое тяжение кабеля'],['holding','Прочность заделки'],['breaking','Разрушающая нагрузка'],['maximum','Максимально допустимая нагрузка']];
function matches(p,q){
 if(choices.some(([key])=>q[key]&&p[key]!==q[key]))return false;
 const measured=['diameter','height','width','load','span','angle'].some(k=>q[k]!==null&&q[k]!==undefined&&q[k]!=='');
 if(measured&&p.sourceConflict)return false;
 if(positive(q.diameter)){
  if(p.cableType==='Плоский'||p.flatDimensions)return false;
  let range=Array.isArray(p.diameter)&&p.diameter.length===2?{min:p.diameter[0],max:p.diameter[1]}:null;
  if(!range)for(const [key,value] of p.properties||[])if(/диаметр.*(?:кабел|зажимаемого|трос)|емкость зажима/i.test(key)){range=fit.range(value);if(range)break;}
  if(!range||!Number.isFinite(range.max)||(range.min!==null&&(!Number.isFinite(range.min)||q.diameter<range.min))||q.diameter>range.max)return false;
 }
 if(positive(q.height)||positive(q.width)){
  const dimensions=fit.flat(p);if(!dimensions)return false;
  if(positive(q.height)&&(q.height>dimensions.h||(dimensions.hMin!==null&&q.height<dimensions.hMin)))return false;
  if(positive(q.width)&&q.width>dimensions.w)return false;
 }
 if(positive(q.load)){
  // Compare only the requested published load type. Do not substitute working, breaking or cable ratings.
  const value=q.loadKind==='working'?fit.matchingLoad(p,'working',q.load).value:fit.load(p,q.loadKind);
  if(value===null||value<q.load||q.loadKind==='holding'&&p.cableFit?.holdingStrengthQualifier==='до')return false;
 }
 if(positive(q.span)&&(!positive(p.cableFit?.spanMaxM)||q.span>p.cableFit.spanMaxM))return false;
 if(Number.isFinite(q.angle)&&(!Number.isFinite(p.cableFit?.angleMaxDeg)||q.angle>p.cableFit.angleMaxDeg))return false;
 if(q.shell==='tracking'&&!p.cableFit?.shells?.includes('tracking'))return false;
 return (q.properties||[]).every(({key,value})=>(p.properties||[]).some(([k,v])=>k===key&&v===value));
}
function describe(q){const values=choices.filter(([key])=>q[key]).map(([key,label])=>label+': '+q[key]);for(const [key,label,unit] of [['diameter','Диаметр','мм'],['height','Толщина','мм'],['width','Ширина','мм'],['span','Пролёт','м'],['angle','Угол','°']])if(q[key]!==null&&q[key]!==undefined&&q[key]!=='')values.push(label+': '+q[key]+' '+unit);if(positive(q.load))values.push((loads.find(([key])=>key===q.loadKind)?.[1]||'Нагрузка')+': ≥ '+q.load+' кН');if(q.shell==='tracking')values.push('Трекингостойкая оболочка');for(const {key,value} of q.properties||[])values.push(key+': '+value);return values.join(' · ')}
const api={matches,describe};if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}
root.hardwareParameterPicker=api;
api.open=(products,current,apply)=>{
 const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;},help=root.hardwareParameterHelp;
 const dialog=el('dialog'),title=el('h2','Подбор арматуры по характеристикам'),form=el('form'),fields=el('div'),controls={},hints={};
 dialog.className='hardware-dialog cable-hardware-dialog';dialog.setAttribute('aria-labelledby','hardware-picker-title');title.id='hardware-picker-title';fields.className='hardware-filters';form.append(fields);
 function field(key,label,options,helpKey){const wrap=el('label',label),control=el(options?'select':'input');control.name=key;
  if(options){for(const [value,text] of options)control.append(new Option(text,value));control.value=current[key]||'';}
  else{control.type='number';control.min=key==='angle'?'0':'0.001';if(key==='angle')control.max='180';control.step='any';control.value=current[key]??'';}
  if(options)for(const option of control.options)option.title=help?.field(helpKey,option.value,{strictLoad:true})||label+': '+option.textContent;wrap.append(control);fields.append(wrap);controls[key]=control;
  if(helpKey)hints[key]=help.attach(wrap,control,helpKey,()=>({loadKind:controls.loadKind?.value,strictLoad:true}));
  else{control.title=label;control.setAttribute('aria-label',label);}
  return control;
 }
 for(const [key,label] of choices){const values=[...new Set(products.map(p=>p[key]).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ru'));field(key,label,[['','Любое значение'],...values.map(v=>[v,v])],key);}
 field('diameter','Диаметр кабеля / несущего элемента, мм',null,'diameter');
 field('height','Толщина плоского кабеля, мм',null,'height');field('width','Ширина плоского кабеля, мм',null,'width');
 field('loadKind','Вид нагрузки',[['','Не учитывать'],...loads],'loadKind');field('load','Нагрузка не менее, кН',null,'load');
 controls.loadKind.onchange=()=>{controls.load.required=!!controls.loadKind.value;controls.load.disabled=!controls.loadKind.value;if(!controls.loadKind.value)controls.load.value='';hints.load.update();};controls.loadKind.onchange();
 field('span','Длина пролёта, м',null,'span');field('angle','Угол поворота, °',null,'angle');field('shell','Оболочка',[['','Без требования'],['tracking','Трекингостойкая']],'shell');
 const extra=el('section'),extraTitle=el('h3','Другие характеристики'),propertyRows=[];
 const keys=[...new Set(products.flatMap(p=>(p.properties||[]).map(([k])=>k)))].sort((a,b)=>a.localeCompare(b,'ru'));
 function propertyRow(initial={}){const row=el('div'),key=el('select'),value=el('select'),remove=el('button','Убрать');row.className='hardware-picker-property';key.setAttribute('aria-label','Характеристика');value.setAttribute('aria-label','Значение характеристики');key.append(new Option('Выберите характеристику',''));keys.forEach(k=>key.append(new Option(k,k)));key.value=initial.key||'';
  function values(){value.replaceChildren(new Option('Выберите значение',''));const all=[...new Set(products.flatMap(p=>(p.properties||[]).filter(([k])=>k===key.value).map(([,v])=>v)))].sort((a,b)=>a.localeCompare(b,'ru'));all.forEach(v=>value.append(new Option(v,v)));value.disabled=!key.value;key.required=true;value.required=true;value.title=help.property(key.value)||key.value;}
  key.onchange=values;values();value.value=initial.value||'';remove.type='button';remove.onclick=()=>{row.remove();propertyRows.splice(propertyRows.indexOf(item),1);};const item={row,key,value};propertyRows.push(item);row.append(key,value,remove);extra.append(row);
 }
 const add=el('button','Добавить характеристику');add.type='button';add.onclick=()=>propertyRow();extra.append(extraTitle,add);for(const property of current.properties||[])propertyRow(property);form.append(extra);
 const note=el('p','Диаметр относится к месту захвата: оболочке кабеля, несущему элементу или грозотросу. Для плоского кабеля укажите толщину и ширину.');note.className='cable-fit-hint';form.append(note);
 const actions=el('div'),reset=el('button','Очистить параметры'),cancel=el('button','Отмена'),submit=el('button','Подобрать');actions.className='hardware-actions';reset.type=cancel.type='button';submit.type='submit';cancel.onclick=()=>dialog.close();reset.onclick=()=>{for(const control of Object.values(controls))control.value='';controls.loadKind.onchange();for(const item of [...propertyRows])item.row.remove();propertyRows.length=0;};actions.append(reset,cancel,submit);form.append(actions);
 form.onsubmit=event=>{event.preventDefault();if(!form.reportValidity())return;const query={properties:propertyRows.map(({key,value})=>({key:key.value,value:value.value}))};for(const [key,c] of Object.entries(controls))query[key]=c.type==='number'?(c.value===''?null:Number(c.value)):c.value;if(query.diameter&&(query.height||query.width)){controls.diameter.setCustomValidity('Выберите круглый диаметр или размеры плоского кабеля.');controls.diameter.reportValidity();controls.diameter.setCustomValidity('');return;}apply(query);dialog.close();};
 dialog.append(title,form);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();controls.brand.focus();
};
})(typeof window==='undefined'?globalThis:window);
