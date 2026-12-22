(function(root){'use strict';
function canonical(path){let p=new URL(path,'https://portal.invalid').pathname;if(p.startsWith('/companies/')&&/^(admin|training|references|warehouse|suppliers|transport|requests|competitors)(\/|$)/.test(p.slice(11)))p=p.slice(10);return p}
function required(path){const p=canonical(path),at=key=>p==='/'+key||p.startsWith('/'+key+'/');
 if(p==='/api/industry-news')return ['news'];
 if(at('settings')||p.startsWith('/vendor/qrcode-generator-'))return ['contactCard'];
 if(at('admin')||p.startsWith('/api/admin/'))return ['administration'];
 if(at('warehouse'))return p.startsWith('/warehouse/api/admin/')?['warehouse','administration']:p.startsWith('/warehouse/api/prices')?['warehouse','prices']:['warehouse'];
 if(at('references'))return p.startsWith('/references/hardware/')?['references','referenceHardware']:p.startsWith('/references/closures/')?['references','referenceClosures']:p.startsWith('/references/images/')||p.endsWith('/cables.json')||p.endsWith('/references.js')?['references','referenceCable']:['references'];
 if(at('training')){
  if(p==='/training/network-builder.html')return ['training:simulator'];
  if(/^\/training\/(index\.html|chat-guide\.css)$/.test(p))return ['trainingIntro'];
  const slug=p.split('/')[2];
  if(['optical-cable','optical-closures','optical-crosses','twisted-pair','suspension-hardware'].includes(slug))return ['training:'+slug];
  return ['training'];
 }
 for(const key of ['transport','suppliers','requests','competitors'])if(at(key))return [key];
 if(p.startsWith('/api/head-office-requests')||p.startsWith('/api/export/requests/'))return ['requests'];
 if(p.startsWith('/api/bitrix/')||p.startsWith('/api/contacts/'))return ['companies','administration'];
 if(p.startsWith('/api/records')||p.startsWith('/api/export/table/')||['/data.js','/city-centres.js','/scope-data.js','/scope.js'].includes(p)||at('companies'))return ['companies'];return []}
function canVisit(user,path){const p=canonical(path),can=k=>!!user?.permissions?.[k];if(!required(p).every(can))return false;if(p==='/warehouse/api/prices.xlsx'&&can('prices'))return true;return !(/\.(csv|xlsx|xls|zip)$/i.test(p)&&!can('exports'))}
const ids={'portal-rights':['exports'],'crm-bitrix-import':['administration'],'prices-tab':['warehouse','prices'],'prices-view':['warehouse','prices'],'download-prices':['warehouse','prices'],'download-stock':['warehouse','administration','exports'],'product-cable':['references','referenceCable'],'reference-cable':['references','referenceCable'],'product-hardware':['references','referenceHardware'],'reference-hardware':['references','referenceHardware'],'product-closures':['references','referenceClosures'],'reference-closures':['references','referenceClosures']};
root.PortalVisibility={required,canVisit};if(!root.document)return;
const selector='a[href],[data-permission],[data-hq],[data-export],[download],.export,.price-column,#crm-export,#crm-excel,#hq-export,'+Object.keys(ids).map(id=>'#'+id).join(',');
function filter(el){const user=root.CURRENT_USER;if(!user)return;const keys=[...(ids[el.id]||[]),...(el.getAttribute('data-permission')||'').split(/\s+/).filter(Boolean)];if(el.hasAttribute('data-hq'))keys.push('requests');if(el.classList.contains('price-column'))keys.push('prices');if(el.id!=='download-prices'&&(el.hasAttribute('data-export')||el.hasAttribute('download')||el.classList.contains('export')||['crm-export','crm-excel','hq-export'].includes(el.id)))keys.push('exports');let denied=keys.some(k=>!user.permissions?.[k]);
 if(el.matches('a[href]')){try{const url=new URL(el.getAttribute('href'),location.href);if(url.origin===location.origin&&!canVisit(user,url.pathname))denied=true}catch{}}
 if(denied){el.setAttribute('data-access-denied','true');if(!el.hidden)el.hidden=true}}
function scan(node){if(node.nodeType!==1&&node.nodeType!==9)return;if(node.matches?.(selector))filter(node);node.querySelectorAll(selector).forEach(filter)}
scan(document);new MutationObserver(records=>{for(const r of records){if(r.type==='attributes')filter(r.target);else r.addedNodes.forEach(scan)}}).observe(document.documentElement,{subtree:true,childList:true,attributes:true,attributeFilter:['href','data-permission']});
})(typeof module==='object'&&module.exports?module.exports:window);
