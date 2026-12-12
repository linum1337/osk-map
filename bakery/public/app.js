"use strict";
const q=(id)=>document.getElementById(id);
const make=(tag, cls, value)=>{const n=document.createElement(tag); if(cls)n.className=cls; if(value!==undefined)n.textContent=value; return n};
const dialog=q("recipe"), cards=q("cards"), filters=q("filters"), qty=q("qty");
let active, selected="Все", recipes=[];

function paint(){
  filters.replaceChildren();
  const cats=["Все", ...new Set(recipes.map(r=>r.cat))];
  cats.forEach(cat=>{const b=make("button","pill",cat);b.type="button";b.setAttribute("aria-pressed",String(cat===selected));b.onclick=()=>{selected=cat;paint();[...filters.children].find(n=>n.textContent===cat)?.focus()};filters.append(b)});
  cards.replaceChildren();
  recipes.filter(r=>selected==="Все"||r.cat===selected).forEach(r=>{
    const article=make("article","card"), pic=make("div","tile",r.icon), body=make("div","card-body");
    pic.setAttribute("aria-hidden","true");const b=make("button",null,"Открыть рецепт");b.type="button";b.setAttribute("aria-label","Открыть рецепт: "+r.title);b.onclick=()=>open(r);
    body.append(make("p","meta",r.cat+" · "+r.time),make("h3",null,r.title),make("p",null,r.desc),b);article.append(pic,body);cards.append(article);
  })
}
function portions(){const n=Number(qty.value), f=n/active.qty, fmt=new Intl.NumberFormat("ru",{maximumFractionDigits:2});q("ingredients").replaceChildren(...active.ing.map(([amount,unit,name])=>{const li=make("li"),label=make("label"),check=make("input");check.type="checkbox";label.append(check,make("span",null,fmt.format(amount*f)+" "+unit+" "+name));li.append(label);return li}));}
function open(r){active=r;q("modal-cat").textContent=r.cat;q("modal-title").textContent=r.title;q("modal-time").textContent=r.time;qty.replaceChildren(...[...new Set([.5,1,1.5,2].map(mult=>Math.max(1,Math.round(r.qty*mult))))].map(n=>{const op=make("option",null,n+(r.unit==="порций"?" порц.":" шт."));op.value=n;return op}));qty.value=r.qty;portions();q("steps").replaceChildren(...r.steps.map(s=>make("li",null,s)));q("recipe-tip").hidden=!r.tip;q("recipe-tip").textContent=r.tip?"Совет: "+r.tip:"";dialog.showModal();dialog.scrollTop=0;}
qty.onchange=portions;
const note=q("note"),feedback=q("feedback"),key="muka-magiya.notes.v1";
try{note.value=localStorage.getItem(key)||""}catch{feedback.textContent="Хранилище браузера недоступно."}
note.addEventListener("input",()=>feedback.textContent="Есть несохранённые изменения.");
q("notes").onsubmit=e=>{e.preventDefault();try{localStorage.setItem(key,note.value);feedback.textContent="Заметки сохранены в этом браузере."}catch{feedback.textContent="Не удалось сохранить заметки."}};
fetch("/baking/api/catalog").then(async response=>{if(!response.ok)throw new Error();return response.json()}).then(({items})=>{
  recipes=items.filter(x=>x.kind==="recipe");
  if(!recipes.length)q("catalog-status").textContent="Рецептов пока нет.";
  paint();
  q("tips").replaceChildren(...items.filter(x=>x.kind==="tip").map(x=>{const d=make("details");d.append(make("summary",null,x.title),make("p",null,x.body));return d}));
}).catch(()=>{q("catalog-status").textContent="Не получилось открыть материалы. Обнови страницу или войди заново.";});
