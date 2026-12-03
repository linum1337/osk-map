(function(root){'use strict';
const visual={'A':'А','B':'В','C':'С','E':'Е','H':'Н','K':'К','M':'М','O':'О','P':'Р','T':'Т','X':'Х','Y':'У'};
const spaced=s=>String(s||'').normalize('NFKC').toUpperCase().replace(/[ABCEHKMOPTXY]/g,c=>visual[c]).replace(/[–—−]/g,'-').replace(/\/СО9/g,'/С09');
const norm=s=>spaced(s).replace(/\s+/g,'');
function matchesModel(entry,model){
 if(entry.modelAliases?.some(name=>matchesModel({name},model)))return true;
 let name=norm(entry.name),wanted=norm(model).replace(/\(\*\)/g,'');
 // The catalogue specifies MVOT housing/head/capacity independently of cassette quantity.
 const core=s=>s.match(/МВОТ-(\d{4})(?:\(Г\))?-(\d{2})-(\d+)(?!\d)/);
 const a=core(name),b=core(wanted);
 if(a&&b){if(a.slice(1).join('-')!==b.slice(1).join('-'))return false;const mechanical=s=>/\/\d+М\d*/.test(s);return mechanical(name)===mechanical(wanted)}
 // Optional mounting insert in the OKM designation is explicitly a variant in the table.
 name=spaced(entry.name).replace(/М\([ПН]\)/g,'М').replace(/SС\(МП\)/g,'SС');
 // Catalogue page 30 omits the 164 input descriptor in the same 3223 16SC configuration.
 if(wanted==='ОКМ-3223-16SС-М-36К')name=name.replace('ОКМ-3223-16SС-164-М-36К','ОКМ-3223-16SС-М-36К');
 const escaped=[...wanted].map(c=>c.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('\\s*');
 return new RegExp(escaped+'(?![А-ЯA-Z0-9])').test(name);
}
const terminal=e=>e.analogueKind?e.analogueKind==='terminal':/кросс|мко-|окм-|ftth|fdb-|ftb-|корс|gjs-x/i.test(e.name);
function hasCandidates(source,data){return (data?.groups||[]).some(g=>(g.kind==='terminal')===terminal(source)&&g.models.some(m=>matchesModel(source,m))&&g.models.some(m=>!matchesModel(source,m)))}
function candidates(source,entries,data){
 const groups=(data?.groups||[]).filter(g=>(g.kind==='terminal')===terminal(source)&&g.models.some(m=>matchesModel(source,m)));
 const models=[...new Set(groups.flatMap(g=>g.models))];
 const found=entries.filter(e=>e.id!==source.id&&terminal(e)===terminal(source)&&groups.some(g=>g.models.some(m=>matchesModel(e,m))));
 return {entries:found,models:models.filter(m=>!matchesModel(source,m)),groups};
}
function enrich(entries,data){for(const e of entries){const change=data?.technicalOverrides?.[e.id];if(change){e.fields={...e.fields,...change.fields};e.documentEvidence={...e.documentEvidence,portSeal:change.evidence}}}return entries}
root.ClosureFunctionalAnalogues={norm,matchesModel,candidates,hasCandidates,enrich};
})(typeof module==='object'&&module.exports?module.exports:window);
