((root)=>{'use strict';
function ready(p){return ['Натяжное крепление','Поддерживающее крепление'].includes(p.purpose)&&p.mechanism&&p.cableType&&p.grip&&p.loadKind&&Number.isFinite(p.load)&&p.load>0&&Array.isArray(p.diameter)&&p.diameter.length===2&&p.diameter.every(Number.isFinite)&&!p.sourceConflict&&!(p.properties||[]).some(([k,v])=>/диаметр/i.test(k)&&/\d\s*[×хx]\s*\d/i.test(v))}
function candidates(source,products){if(!ready(source))return [];return products.filter(p=>p.id!==source.id&&ready(p)&&['purpose','mechanism','cableType','grip','loadKind'].every(k=>p[k]===source[k])&&p.diameter[0]<=source.diameter[0]&&p.diameter[1]>=source.diameter[1]&&p.load>=source.load).sort((a,b)=>a.load-b.load||a.name.localeCompare(b.name,'ru'))}
const api={ready,candidates};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.hardwareAnalogs=api;
})(typeof window==='undefined'?globalThis:window);
