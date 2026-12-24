"use strict";
const q=id=>document.getElementById(id);
const editorOnly=document.body.classList.contains("bakery-simple-editor"), endpoint=editorOnly?"/baking/editor/api/items":"/baking/api/admin/items", csrf=document.querySelector("meta[name=bakery-csrf]")?.content;
if(editorOnly){q("status-filter").querySelector('option[value="trash"]').remove();document.querySelector("h1").textContent="Моя кондитерская";document.querySelector(".admin-heading .lede").textContent="Добавляй и редактируй рецепты, фотографии и советы. Черновики видны только тебе и владельцу.";}
const form=q("editor"), fields=q("fields"), list=q("admin-list"), rows=q("ingredient-rows"), feedback=q("admin-status");
const control=name=>form.elements.namedItem(name);
const make=(tag,cls,value)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(value!==undefined)e.textContent=value;return e};
const legacy=new Set(["cookies","brownie","muffins","vanilla-cupcakes","apple-crumble","cocoa-sponge","shortbread","meringue","cinnamon-rolls","berry-galette","vanilla-cheesecake","oatmeal-raisin","chocolate-truffles"]);
const special=new Map([["cookies","cookies-with-chocolate-chips"],["8effbfe0c849782443da2822","burger-buns"]]);
const specialTips=new Set(["secret-cold-dough","secret-tray","secret-ganache"]);
let items=[], trash=[], settings={}, current=null, kind="recipe", dirty=false, busy=false, inTrash=false, photoAction="keep", photoData="", photoSeq=0;
const status=t=>feedback.textContent=t;
const changed=()=>{dirty=true;status("Есть несохранённые изменения.")};
function legacyPhoto(item){
  const id=item?.legacyPhoto||item?.id,file=special.get(id)||(legacy.has(id)?id:"");
  return file?`/baking/photos/v1/${file}.webp`:"";
}
function photoPath(item){
  if(item?.photoHidden)return "";
  if(/^[a-f0-9]{64}$/.test(item?.photo||""))return `/baking/${editorOnly?"editor":"admin"}/photos/${item.photo}.jpg`;
  return legacyPhoto(item);
}
function displayPhoto(path){
  const img=q("recipe-photo"), canvas=q("photo-canvas");
  canvas.hidden=true;img.hidden=!path;q("photo-empty").hidden=!!path;
  if(path)img.src=path;else img.removeAttribute("src");
}
q("recipe-photo").onerror=()=>{q("recipe-photo").hidden=true;q("photo-empty").hidden=false};
function ingredient(values=["","г",""]){
  const row=make("div","ingredient-row");
  ["Количество","Единица","Название ингредиента"].forEach((label,i)=>{
    const el=make("input");el.setAttribute("aria-label",label);el.placeholder=["100","г","Мука"][i];el.value=values[i];
    if(i===0){el.type="number";el.min=".01";el.step="any"}else el.maxLength=i===1?24:130;
    row.append(el);
  });
  const button=make("button","pill","×");button.type="button";button.setAttribute("aria-label","Убрать ингредиент");
  button.onclick=()=>{row.remove();changed()};row.append(button);rows.append(row);
}
function allowLeave(){return !dirty||window.confirm("В форме есть несохранённые изменения. Продолжить без сохранения?")}
function pick(item,type="recipe",force=false,deleted=false){
  if(busy||(!force&&!allowLeave()))return false;
  photoSeq++;current=item;kind=item?.kind||type;inTrash=deleted;photoAction="keep";photoData="";form.reset();rows.replaceChildren();
  form.hidden=deleted;q("trash-panel").hidden=!deleted;q("existing-actions").hidden=editorOnly||!item||deleted;
  q("recipe-fields").hidden=kind!=="recipe";q("tip-fields").hidden=kind!=="tip";
  q("editor-title").textContent=deleted?item.title:item?"Редактирование":kind==="recipe"?"Новый рецепт":"Новый секрет";
  q("editor-badge").textContent=deleted?"Корзина":item?.status==="published"?"Опубликовано":item?"Черновик":"Новый";
  for(const name of ["title","cat","time","qty","unit","icon","desc","tip","body"]){if(item?.[name]!==undefined)control(name).value=item[name]}
  control("steps").value=item?.steps?.join("\n")||"";
  control("featuredTip").checked=typeof item?.featuredTip==="boolean"?item.featuredTip:specialTips.has(item?.id);
  if(kind==="recipe"){(item?.ing||[["","г",""]]).forEach(ingredient);displayPhoto(photoPath(item))}
  q("feature").hidden=kind!=="recipe";q("feature").disabled=item?.status!=="published";q("feature").textContent=settings.featuredId===item?.id?"На главной":"На главную";
  dirty=false;status(item?.status==="published"?"Запись опубликована. Черновик уберёт её с сайта.":item?"Черновик. На сайте не отображается.":"");
  paint();return true;
}
function paint(){
  const wanted=q("status-filter").value, type=q("type-filter").value, cat=q("category-filter").value, term=q("find-material").value.trim().toLocaleLowerCase("ru");
  let source=wanted==="trash"?trash:items;
  const shown=source.filter(x=>(!type||x.kind===type)&&(!cat||x.cat===cat)&&(!wanted||wanted==="trash"||x.status===wanted)&&(!term||[x.title,x.cat,x.desc].some(v=>typeof v==="string"&&v.toLocaleLowerCase("ru").includes(term))));
  list.replaceChildren();for(const item of shown){
    const row=make("li",current?.id===item.id?"selected":""), b=make("button","entry",item.title), s=make("span",null,(item.kind==="recipe"?"Рецепт":"Секрет")+" · "+(wanted==="trash"?"Корзина":item.status==="published"?"Опубликовано":"Черновик")+(item.cat?" · "+item.cat:""));
    b.type="button";b.onclick=()=>{if(pick(item,item.kind,false,wanted==="trash")&&!inTrash){control("title").focus();if(window.innerWidth<=850)q("editor-title").scrollIntoView({block:"start"})}};
    row.append(b,s);list.append(row);
  }
  q("list-status").textContent=shown.length?`${shown.length} из ${source.length}`:"Материалов не найдено.";
  q("stat-recipe").textContent=items.filter(x=>x.kind==="recipe").length;q("stat-tip").textContent=items.filter(x=>x.kind==="tip").length;
  q("stat-published").textContent=items.filter(x=>x.status==="published").length;q("stat-draft").textContent=items.filter(x=>x.status==="draft").length;q("stat-trash").textContent=trash.length;
}
function categories(){
  const chosen=q("category-filter").value, cats=[...new Set(items.concat(trash).map(x=>x.cat).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"ru"));
  q("category-filter").replaceChildren(new Option("Все",""),...cats.map(x=>new Option(x,x)));
  if(cats.includes(chosen))q("category-filter").value=chosen;
  q("category-suggestions").replaceChildren(...cats.map(x=>make("option",null,x)));
}
async function request(path, options){
  const response=await fetch(path,{cache:"no-store",...options,headers:{...(options?.headers||{}),...(editorOnly&&options?.method==="POST"?{"X-Bakery-CSRF":csrf}:{})}});
  if(editorOnly&&response.status===401){location.href="/baking/editor/login";throw new Error("Снова войди в редактор.")}
  let payload;try{payload=await response.json()}catch{throw new Error("Сайт не отвечает. Повтори попытку.")}
  if(!response.ok)throw new Error(payload.error||"Не удалось сохранить.");
  return payload;
}
async function refresh(){
  const data=await request(endpoint);
  items=data.items||[];trash=data.trash||[];settings=data.settings||{};categories();paint();
}
async function start(){
  fields.disabled=true;
  try{await refresh();pick(null,"recipe",true);fields.disabled=false}
  catch(e){q("list-status").textContent=e.message||"Не получилось загрузить материалы."}
}
function selectNew(type){
  if(!pick(null,type))return;
  q("status-filter").value="";q("type-filter").value=type;q("category-filter").value="";q("find-material").value="";paint();
  control("title").focus();
}
q("new-recipe").onclick=()=>selectNew("recipe");q("new-tip").onclick=()=>selectNew("tip");
for(const id of ["find-material","type-filter","status-filter","category-filter"])q(id).addEventListener(id==="find-material"?"input":"change",paint);
document.querySelectorAll("[data-stat]").forEach(b=>b.onclick=()=>{
  q("type-filter").value=["recipe","tip"].includes(b.dataset.stat)?b.dataset.stat:"";
  q("status-filter").value=["draft","trash","published"].includes(b.dataset.stat)?b.dataset.stat:"";q("category-filter").value="";q("find-material").value="";paint();
});
q("add-ingredient").onclick=()=>{if(rows.children.length>=40)return;ingredient();changed();rows.lastElementChild.querySelector("input").focus()};
form.addEventListener("input",e=>{if(e.target.id!=="photo-file")changed()});
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
q("photo-file").onchange=async e=>{
  const file=e.target.files?.[0];if(!file)return;
  if(!["image/jpeg","image/png","image/webp"].includes(file.type)||file.size>20*1024*1024){status("Выбери JPG, PNG или WebP до 20 МБ.");return}
  const seq=++photoSeq, canvas=q("photo-canvas");
  status("Подготавливаю фотографию…");fields.disabled=true;
  try{
    const img=await createImageBitmap(file);
    if(seq!==photoSeq){img.close();return}
    const scale=Math.min(1,1600/Math.max(img.width,img.height));canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));
    const ctx=canvas.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);img.close();
    let result="";for(const quality of [.84,.73,.60,.48]){result=canvas.toDataURL("image/jpeg",quality).split(",")[1];if(result.length<=1398100)break}
    if(!result||result.length>1398100)throw new Error("Фото не удалось уменьшить до 1 МБ.");
    photoData=result;photoAction="upload";canvas.hidden=false;q("recipe-photo").hidden=true;q("photo-empty").hidden=true;changed();
  }catch(err){status(err.message||"Не получилось обработать фото.")}finally{fields.disabled=false;e.target.value=""}
};
q("remove-photo").onclick=()=>{photoSeq++;photoData="";photoAction="remove";displayPhoto("");changed()};
q("default-photo").onclick=()=>{photoSeq++;photoData="";photoAction="default";displayPhoto(legacyPhoto(current));changed()};
function collect(value){
  const result={id:current?.id,rev:current?.rev,kind,status:value,title:control("title").value.trim()};
  if(kind==="recipe"){
    for(const n of ["cat","time","icon","desc","unit","tip"])result[n]=control(n).value;
    result.qty=Number(control("qty").value)||8;
    result.steps=control("steps").value.split("\n").map(x=>x.trim()).filter(Boolean);
    result.ing=[...rows.children].map(row=>[...row.querySelectorAll("input")].map(x=>x.value.trim())).filter(([a,,n])=>a||n).map(([a,u,n])=>[Number(a),u,n]);
    result.photoAction=photoAction;if(photoAction==="upload")result.photoData=photoData;
  }else{result.body=control("body").value;if(!editorOnly)result.featuredTip=control("featuredTip").checked}
  return result;
}
form.onsubmit=async e=>{
  e.preventDefault();if(busy)return;
  let result=collect(e.submitter?.value||"draft");
  busy=true;fields.disabled=true;status("Сохраняю…");
  try{
    const {item}=await request(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(result)});
    await refresh();busy=false;pick(items.find(x=>x.id===item.id)||item,item.kind,true);status(item.status==="published"?"Опубликовано на сайте.":"Черновик сохранён.");
  }catch(err){status(err.message||"Не удалось сохранить.")}finally{busy=false;fields.disabled=false}
};
async function action(name){
  if(editorOnly||!current||busy||!allowLeave())return;
  if(name==="trash"&&!window.confirm(`Переместить «${current.title}» в корзину? На сайте запись исчезнет, восстановить можно позже.`))return;
  const before=current;busy=true;fields.disabled=true;
  try{
    const answer=await request("/baking/api/admin/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id:before.id,rev:before.rev,action:name})});
    await refresh();busy=false;dirty=false;
    if(name==="trash"){q("status-filter").value="trash";pick(trash.find(x=>x.id===before.id),before.kind,true,true)}
    else {if(name==="restore"||name==="duplicate")q("status-filter").value="draft";pick(items.find(x=>x.id===answer.id)||null,before.kind,true);status(name==="feature"?"Рецепт выбран для главной.":name==="restore"?"Восстановлено в черновики.":name==="duplicate"?"Копия сохранена как черновик.":"Порядок обновлён.")}
  }catch(e){status(e.message||"Не удалось выполнить действие.")}
  finally{busy=false;fields.disabled=false}
}
for(const [id,name] of [["trash","trash"],["duplicate","duplicate"],["move-up","up"],["move-down","down"],["restore","restore"],["feature","feature"]])q(id).onclick=()=>action(name);
q("preview").onclick=()=>{
  const data=collect("draft");q("preview-title").textContent=data.title||"Без названия";const body=q("preview-body");body.replaceChildren();
  if(kind==="recipe"){
    if(photoAction==="upload"){const c=make("canvas");const src=q("photo-canvas");c.width=src.width;c.height=src.height;c.getContext("2d").drawImage(src,0,0);body.append(c)}
    else if(photoAction!=="remove"){const path=photoAction==="default"?legacyPhoto(current):photoPath(current);if(path){const img=make("img");img.src=path;img.alt="Фото рецепта";body.append(img)}}
    body.append(make("p","meta",[data.cat,data.time].filter(Boolean).join(" · ")),make("p",null,data.desc),make("h3",null,"Ингредиенты"));
    const ul=make("ul");for(const [a,u,n] of data.ing)ul.append(make("li",null,`${a} ${u} ${n}`));body.append(ul,make("h3",null,"Приготовление"));
    const ol=make("ol");for(const t of data.steps)ol.append(make("li",null,t));body.append(ol);if(data.tip)body.append(make("p","tip","Совет: "+data.tip));
  }else body.append(make("p",null,data.body));
  q("preview-dialog").showModal();
};
q("close-preview").onclick=()=>q("preview-dialog").close();
start();
