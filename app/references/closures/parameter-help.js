((root)=>{'use strict';
const fields={
 mode:'Быстрый подбор использует функциональные соответствия моделей. Подбор по параметрам сравнивает выбранные технические характеристики.',
 applyParameters:'Дополнительно ограничивает быстрый подбор выбранными техническими параметрами. Пустое поле не задаёт ограничения.',
 supplier:'Компания, на сайте которой опубликовано предложение муфты. Поставщик и изготовитель изделия могут быть разными компаниями.',
 brand:'Торговая марка изделия. Может отличаться от названия поставщика и юридического наименования изготовителя.',
 purpose:'Задача и место применения муфты: соединение, ответвление или подключение абонентов в предусмотренных изготовителем условиях.',
 kind:'Общий тип конструкции: тупиковая, проходная или муфта-кросс. От него зависят расположение вводов и способ работы с кабелями.',
 capacity:'Требуемое число соединяемых оптических волокон (ОВ). Выбираются муфты с ёмкостью не меньше указанной. Для максимальной ёмкости могут потребоваться дополнительные кассеты.',
 declaredConnections:'Число соединяемых волокон, заявленное изготовителем для конкретного исполнения. Проверьте, для какой комплектации оно указано.',
 ports:'Минимальное число кабельных вводов. Один ввод со специальной вставкой может вмещать несколько кабелей, поэтому число вводов и число кабелей могут различаться.',
 cablesMax:'Требуемая возможность ввода указанного числа кабелей. Сравнивается с максимальным числом кабелей для данного исполнения и набора уплотнений.',
 cassettesIncluded:'Сколько кассет должно входить в поставляемый комплект. Это отличается от максимального числа кассет, которое вмещает корпус.',
 cassettesMax:'Сколько кассет должен вмещать корпус муфты. Дополнительные кассеты могут приобретаться отдельно.',
 cassetteCapacity:'Требуемая ёмкость одной кассеты в оптических волокнах. Общая ёмкость муфты и ёмкость одной кассеты — разные характеристики.',
 cassetteType:'Марка или тип совместимой сплайс-кассеты. Учитываются её крепление, размеры и держатели защитных гильз сварных соединений.',
 cassetteConfiguration:'Указанное изготовителем соотношение: сколько кассет можно установить и сколько входит в комплект. Порядок значений указан в характеристике.',
 cableDiameter:'Допустимые диаметры кабелей для конкретных вводов и уплотнений. Для разных вводов одной муфты диапазоны могут различаться.',
 cableDiameterMax:'Диаметр кабеля, который должен допускать соответствующий ввод. Поле сравнивает опубликованный максимальный диаметр; полный диапазон каждого ввода смотрите в характеристиках.',
 portSeal:'Способ герметизации места ввода кабеля в муфту. Он может отличаться от способа герметизации самого корпуса.',
 bodySeal:'Способ герметизации соединения частей корпуса. Это отдельная характеристика, не равная герметизации кабельных вводов.',
 ip:'Степень защиты оболочки: первая цифра описывает защиту от твёрдых частиц и пыли, вторая — от воды. Глубину и длительность погружения для IP68 определяет изготовитель.',
 transit:'Возможность сохранить неразрезанные проходящие волокна при организации ответвления. Для этого нужны предусмотренные изготовителем вводы и укладка запаса волокон.',
 temperatureLow:'Самая низкая требуемая температура эксплуатации. Муфта должна допускать работу при ней. Это не температура монтажа или хранения.',
 temperatureHigh:'Самая высокая требуемая температура эксплуатации. Муфта должна допускать работу при ней. Это не температура монтажа или хранения.',
 adapterType:'Тип оптического адаптера для разъёмного подключения: например SC или LC. Важны также исполнение и полировка сопрягаемых коннекторов.',
 adapters:'Число адаптеров, заявленное для данного исполнения. Это число разъёмных подключений, а не количество сварок или кассет.',
 dimensions:'Габариты корпуса в указанном изготовителем порядке. Учитывайте единицы измерения и наличие выступающих креплений.',
 length:'Длина корпуса муфты. Нужна для размещения в колодце, шкафу, на опоре или в другом месте установки.',
 diameter:'Наружный диаметр корпуса муфты. Это не допустимый диаметр вводимого кабеля.',
 material:'Материал корпуса муфты. Свойства и допустимые условия эксплуатации определяются конкретным исполнением изделия.',
 weight:'Масса изделия или комплекта в указанной единице измерения. Состав комплекта влияет на итоговую массу.',
 layout:'Исполнение конструкции, указанное изготовителем. Варианты одного семейства могут различаться вводами, кассетами и разъёмными подключениями.',
 criterionKey:'Дополнительная характеристика из опубликованных данных поставщиков. Выбор задаёт ещё одно условие подбора.',
 criterionValue:'Точное опубликованное значение дополнительной характеристики. В результат попадут муфты с таким значением.',
 search:'Поиск по названию муфты, бренду и поставщику. Начните вводить обозначение модели.',
 equipment:'Состав поставляемого комплекта. Дополнительные и приобретаемые отдельно элементы не означают, что они входят в поставку.'
};
const seals={heat:'Термоусаживаемые элементы обжимают и герметизируют соответствующее соединение при нагреве. Комплект и способ монтажа задаёт изготовитель.',mechanical:'Герметизация механическим обжатием уплотнителей или предусмотренных конструкцией уплотняющих элементов.',mixed:'В конструкции применяются оба способа: механическая герметизация и термоусадка. Такая комбинация выделяется отдельно.'};
const options={mode:{functional:'Функциональные соответствия моделей из таблицы аналогов. При необходимости можно дополнительно учесть параметры.',parameters:'Подбор по выбранным техническим условиям: конструкции, ёмкости, вводам, герметизации и другим характеристикам.'},kind:{dome:'Тупиковая или купольная муфта: кабели вводятся со стороны основания корпуса.',inline:'Проходная муфта: кабели вводятся с противоположных сторон корпуса.',terminal:'Муфта-кросс или абонентская муфта предусматривает разъёмные оптические подключения через адаптеры.'},portSeal:seals,bodySeal:seals,transit:{'Нужен':'Останутся муфты с опубликованной возможностью неразрезного транзита.','Не нужен':'Останутся муфты с опубликованным отсутствием неразрезного транзита.'}};
function field(key,value,context={}){if(key==='criterionValue'&&context.specification)return property(context.specification,value)||fields.criterionValue;return options[key]?.[value]||fields[key]||'';}
function property(label,value=''){
 const s=String(label||'').toLowerCase().replace(/ё/g,'е');
 if(/кассет.*комплект/.test(s))return fields.cassettesIncluded;
 if(/максим.*кассет|кол.*кассет/.test(s))return fields.cassettesMax;
 if(/емкост.*кассет/.test(s))return fields.cassetteCapacity;
 if(/тип.*кассет|марка.*кассет/.test(s))return fields.cassetteType;
 if(/кассет/.test(s))return fields.cassetteConfiguration;
 if(/диаметр.*кабел|кабел.*диаметр/.test(s))return fields.cableDiameter;
 if(/диаметр/.test(s))return fields.diameter;
 if(/ввод|порт/.test(s))return /гермет/.test(s)?fields.portSeal:fields.ports;
 if(/гермет.*корпус|корпус.*гермет/.test(s))return fields.bodySeal;
 if(/транзит/.test(s))return fields.transit;
 if(/степень защиты|\bip\b/.test(s))return fields.ip;
 if(/емкост|соедин.*волокон|число.*волокон/.test(s))return fields.capacity;
 if(/температур/.test(s))return 'Допустимая температура для указанного режима: эксплуатации, монтажа или хранения. Диапазоны для разных режимов могут отличаться.';
 if(/адаптер/.test(s))return /тип/.test(s)?fields.adapterType:fields.adapters;
 if(/габарит|размер/.test(s))return fields.dimensions;
 if(/длина/.test(s))return fields.length;
 if(/вес|масса/.test(s))return fields.weight;
 if(/материал/.test(s))return fields.material;
 if(/конструкц|исполнен/.test(s))return fields.layout;
 if(/назначен/.test(s))return fields.purpose;
 if(/комплектац/.test(s))return fields.equipment;
 return '';
}
const api={field,property,fields,options};
if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}
let nextId=0;
api.attach=(wrap,control,key,getContext=()=>({}))=>{
 const first=wrap.firstChild,caption=document.createElement('span'),text=document.createElement('span'),help=document.createElement('span'),button=document.createElement('button'),tip=document.createElement('span');
 caption.className='parameter-label';text.className='parameter-label-text';text.textContent=first?.textContent||control.getAttribute('aria-label')||'';
 help.className='parameter-help';button.className='parameter-help-button';button.type='button';button.textContent='?';tip.className='parameter-help-tip';tip.id='closure-help-'+(++nextId);tip.setAttribute('role','tooltip');
 button.setAttribute('aria-describedby',tip.id);control.setAttribute('aria-describedby',tip.id);button.onclick=event=>{event.preventDefault();event.stopPropagation();};help.append(button,tip);caption.append(text,help);if(first?.nodeType===3)first.replaceWith(caption);else wrap.prepend(caption);
 function position(){
  tip.style.top='calc(100% + 6px)';tip.style.bottom='auto';tip.style.transform='none';
  const dialog=wrap.closest('dialog'),bounds=dialog?.getBoundingClientRect(),box=tip.getBoundingClientRect(),left=Math.max(12,(bounds?.left||0)+12),right=Math.min(innerWidth-12,(bounds?.right||innerWidth)-12),bottom=Math.min(innerHeight-12,(bounds?.bottom||innerHeight)-12);
  if(box.bottom>bottom){tip.style.top='auto';tip.style.bottom='calc(100% + 6px)';}
  const offset=box.left<left?left-box.left:box.right>right?right-box.right:0;
  if(offset)tip.style.transform='translateX('+offset+'px)';
 }
 function update(){const explanation=field(key,control.value,getContext());tip.textContent=explanation;text.title=explanation;control.title=explanation;control.setAttribute('aria-label',text.textContent);button.setAttribute('aria-label','Справка: '+text.textContent);}
 help.addEventListener('mouseenter',position);button.addEventListener('focus',position);
 button.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();event.stopPropagation();button.blur();}});
 control.addEventListener('change',update);control.addEventListener('input',update);update();
 return {update,setLabel(label){text.textContent=label;update();}};
};
api.decorate=(node,label,value)=>{const description=property(label,value);node.title=description||label+(value?' — '+value:'');};
root.closureParameterHelp=api;
})(typeof window==='undefined'?globalThis:window);
