(()=>{
const permissions=window.CURRENT_USER?.permissions||{};const permissionKeys={cable:'referenceCable',closures:'referenceClosures',hardware:'referenceHardware'};const categories=Object.keys(permissionKeys).filter(key=>permissions[permissionKeys[key]]);for(const key of Object.keys(permissionKeys)){document.getElementById('product-'+key).hidden=!categories.includes(key);document.getElementById('reference-'+key).hidden=true}if(!categories.length)return;function script(src){return new Promise((resolve,reject)=>{const s=document.createElement('script');s.src=src;s.onload=resolve;s.onerror=reject;document.body.append(s)})}
const hardwareReady=categories.includes('hardware')?script('/references/hardware/parameter-help.js').then(()=>script('/references/hardware/product-details.js')).then(()=>script('/references/hardware/cable-fit.js')):Promise.resolve();
if(categories.includes('cable'))hardwareReady.catch(()=>{}).then(()=>script('/references/references.js'));
if(categories.includes('closures')){const css=document.createElement('link');css.rel='stylesheet';css.href='/references/closures/closures.css';document.head.append(css);const helpers=document.createElement('script');helpers.src='/references/closures/analogs.js';helpers.onload=()=>{const functional=document.createElement('script');functional.src='/references/closures/functional-analogs.js';functional.onload=()=>{const catalogue=document.createElement('script');catalogue.src='/references/closures/catalogue.js';catalogue.onload=()=>{const script=document.createElement('script');script.src='/references/closures/closures.js';document.body.append(script)};document.body.append(catalogue)};document.body.append(functional)};document.body.append(helpers)}
if(categories.includes('hardware')){const css=document.createElement('link');css.rel='stylesheet';css.href='/references/hardware/hardware.css';document.head.append(css);hardwareReady.then(()=>script('/references/hardware/analogs.js')).then(()=>script('/references/hardware/hardware.js')).catch(()=>{const p=document.createElement('p');p.textContent='Не удалось загрузить арматуру. Обновите страницу.';document.getElementById('reference-hardware').append(p)})}
function selectCategory(id){
  if(!categories.includes(id))id=categories[0];
  for(const key of categories){
    const selected=key===id;
    const button=document.getElementById('product-'+key);
    button.setAttribute('aria-selected',String(selected));
    button.tabIndex=selected?0:-1;
    document.getElementById('reference-'+key).hidden=!selected;
  }
}
for(const [index,id] of categories.entries()){
  const button=document.getElementById('product-'+id);
  button.addEventListener('click',()=>{location.hash=id;selectCategory(id)});
  button.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
    event.preventDefault();
    const next=event.key==='Home'?0:event.key==='End'?categories.length-1:(index+(event.key==='ArrowRight'?1:-1)+categories.length)%categories.length;
    document.getElementById('product-'+categories[next]).focus();
    location.hash=categories[next];selectCategory(categories[next]);
  });
}
window.addEventListener('hashchange',()=>selectCategory(location.hash.slice(1)));
selectCategory(location.hash.slice(1));
})();
