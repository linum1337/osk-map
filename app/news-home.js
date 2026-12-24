(()=>{'use strict';
const sidebar=document.getElementById('portal-news');if(!sidebar)return;
if(!window.CURRENT_USER?.permissions?.news){sidebar.hidden=true;return}
const seen=new Set();
function trackOpen(id){
 if(window.CURRENT_USER?.role!=='manager')return;
 fetch('/api/activity/sales-news-open',{method:'POST',headers:{'Content-Type':'application/json','X-Requested-With':'OSK-Map'},body:JSON.stringify({id}),keepalive:true}).catch(()=>{});
}
for(const section of sidebar.querySelectorAll('[data-news-category]')){
 const category=section.dataset.newsCategory,list=section.querySelector('[data-news-list]'),status=section.querySelector('[data-news-status]'),more=section.querySelector('[data-news-more]');
 let page=0,loading=false;
 async function load(){
  if(loading)return;loading=true;more.disabled=true;status.textContent='Загрузка новостей…';
  try{
   const r=await fetch('/api/industry-news?category='+category+'&page='+(page+1),{cache:'no-store'});
   if(r.status===401){location.href='/login';return}
   if(!r.ok)throw Error();
   const d=await r.json();if(d.category!==category)throw Error();
   for(const a of d.articles){if(seen.has(a.id))continue;seen.add(a.id);list.append(window.newsCard(a,category==='sales'?()=>trackOpen(a.id):undefined))}
   page=d.page;more.hidden=!d.hasNext;more.textContent='Показать ещё';
   status.textContent=list.childElementCount?'':'Новости пока не опубликованы.';
  }catch{status.textContent='Не удалось загрузить новости.';more.hidden=false;more.textContent='Повторить'}
  finally{loading=false;more.disabled=false}
 }
 more.onclick=load;load();
}
})();
