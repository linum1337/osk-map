"use strict";
const form=document.querySelector("#editor"), fields=document.querySelector("#fields"), list=document.querySelector("#admin-list"), rows=document.querySelector("#ingredient-rows"), feedback=document.querySelector("#admin-status");
const control=(name)=>form.elements.namedItem(name);
let items=[], current=null, kind="recipe", dirty=false;
function status(text){feedback.textContent=text;}
function ingredient(values=["","г",""]){
  const row=document.createElement("div");row.className="ingredient-row";
  ["Количество","Единица","Название ингредиента"].forEach((label,i)=>{
    const el=document.createElement("input");el.setAttribute("aria-label",label);el.placeholder=["100","г","Мука"][i];el.value=values[i];
    if(i===0){el.type="number";el.min=".01";el.step="any"}else{el.maxLength=i===1?24:130}
    row.append(el);
  });
  const button=document.createElement("button");button.className="pill";button.type="button";button.textContent="×";button.setAttribute("aria-label","Убрать ингредиент");button.onclick=()=>{row.remove();dirty=true};row.append(button);rows.append(row);
}
function pick(item,type="recipe",force=false){
  if(!force&&dirty&&!window.confirm("В форме есть несохранённые изменения. Открыть другую запись?"))return;
  current=item;kind=item?.kind||type;form.reset();rows.replaceChildren();
  document.querySelector("#recipe-fields").hidden=kind!=="recipe";
  document.querySelector("#tip-fields").hidden=kind!=="tip";
  document.querySelector("#editor-title").textContent=item?"Редактирование":kind==="recipe"?"Новый рецепт":"Новый приём";
  for(const name of ["title","cat","time","qty","unit","icon","desc","tip","body"]){if(item?.[name]!==undefined)control(name).value=item[name]}
  control("steps").value=item?.steps?.join("\n")||"";
  if(kind==="recipe"){(item?.ing||[["","г",""]]).forEach(ingredient)}
  dirty=false;status(item?.status==="published"?"Опубликовано. Кнопка «Сохранить черновик» уберёт запись с сайта.":item?"Черновик. На сайте не отображается.":"");
}
function paint(){
  list.replaceChildren();for(const item of items){
    const row=document.createElement("li"), b=document.createElement("button"), s=document.createElement("span");
    b.type="button";b.className="entry";b.textContent=item.title;b.onclick=()=>{pick(item);if(current?.id===item.id)control("title").focus()};
    s.textContent=(item.kind==="recipe"?"Рецепт":"Приём")+" · "+(item.status==="published"?"Опубликовано":"Черновик");
    row.append(b,s);list.append(row);
  }
  document.querySelector("#list-status").textContent=items.length?"":"Материалов пока нет.";
}
async function request(path, options){
  const response=await fetch(path,options);
  const payload=await response.json();
  if(!response.ok)throw new Error(payload.error||"Не удалось сохранить.");
  return payload;
}
async function start(){
  fields.disabled=true;
  try{const data=await request("/baking/api/admin/items");items=data.items;paint();pick(null,"recipe",true);fields.disabled=false}
  catch(e){document.querySelector("#list-status").textContent=e.message||"Не получилось загрузить материалы."}
}
document.querySelector("#new-recipe").onclick=()=>pick(null,"recipe");
document.querySelector("#new-tip").onclick=()=>pick(null,"tip");
document.querySelector("#add-ingredient").onclick=()=>{ingredient();dirty=true;rows.lastElementChild.querySelector("input").focus()};
form.addEventListener("input",()=>{dirty=true;status("Есть несохранённые изменения.")});
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
form.onsubmit=async e=>{
  e.preventDefault();
  const result={id:current?.id,rev:current?.rev,kind,status:e.submitter?.value||"draft",title:control("title").value};
  if(kind==="recipe"){
    for(const n of ["cat","time","icon","desc","unit","tip"])result[n]=control(n).value;
    result.qty=Number(control("qty").value);
    result.steps=control("steps").value.split("\n").map(x=>x.trim()).filter(Boolean);
    result.ing=[...rows.children].map(row=>[...row.querySelectorAll("input")].map(x=>x.value.trim())).filter(([a,,n])=>a||n).map(([a,u,n])=>[Number(a),u,n]);
  }else result.body=control("body").value;
  fields.disabled=true;status("Сохраняю…");
  try{
    const {item}=await request("/baking/api/admin/items",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(result)});
    const i=items.findIndex(x=>x.id===item.id);if(i<0)items.push(item);else items[i]=item;
    paint();pick(item,item.kind,true);status(item.status==="published"?"Опубликовано на сайте.":"Черновик сохранён.");
  }catch(e){status(e.message||"Не удалось сохранить.")}finally{fields.disabled=false}
};
start();
