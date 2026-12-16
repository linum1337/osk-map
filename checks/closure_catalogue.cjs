const assert=require('node:assert/strict'),fs=require('node:fs');
const {ClosureCatalogue:C}=require('../app/references/closures/catalogue.js'),{ClosureFunctionalAnalogues:F}=require('../app/references/closures/functional-analogs.js'),{ClosureAnalogues:A}=require('../app/references/closures/analogs.js');
const read=p=>JSON.parse(fs.readFileSync('app/references/closures/'+p)),base=read('closures.json'),extra=read('table-catalogue.json'),groups=read('functional-analogs.json'),before=JSON.stringify(base),all=C.merge(base,extra).entries;
assert.equal(JSON.stringify(base),before);assert.equal(new Set(all.map(e=>e.id)).size,all.length);assert.equal(all.length,base.entries.length+extra.entries.length);
assert.throws(()=>C.merge(base,{entries:[base.entries[0]]}),/Duplicate/);
for(const e of extra.entries){assert(e.tableEvidence.models.length);assert(e.image.reviewed);assert(e.gallery.length);assert.equal(e.evidence.source,e.url);assert(e.url.startsWith('https://'));assert(e.supplier);if(e.manufacturer)assert(e.manufacturerSource);for(const im of e.gallery){assert(im.reviewed);assert(fs.existsSync('app'+im.src));assert(!/no.photo|logo/i.test(im.source));}if(e.sourceKind==='series'){assert.equal(e.priceRefresh,false);assert.equal(e.fields.capacity,undefined);assert.equal(e.equipment.length,0);assert(e.image.label.startsWith('Корпус '));assert(e.housingEvidence.url)}}
assert(F.matchesModel({name:'Муфта МКО-Г3/C09-8SC ССД'},'МКО-Г3/C09-8SC'));assert(!F.matchesModel({name:'GJS-7002R ССД'},'GJS-7002'));assert(!F.hasCandidates({name:'UNKNOWN-999'},groups));
const source=all.find(e=>e.name.includes('МОКС КТ-А4(48)'));assert(source&&F.hasCandidates(source,groups));assert(F.candidates(source,all,groups).entries.length);
const variant=extra.entries.find(e=>e.sourceKind==='series');assert(variant&&!A.matches(variant,{capacity:18}));
console.log('PASS additive catalogue, immutable base, unique identities, reviewed images, maker sources, documented housing variants without invented capacity/prices, brand suffix boundaries and conditional quick selection');

const okm88=extra.entries.filter(e=>e.url.includes('/abonentskie-korobki-okm-88/'));
assert.equal(okm88.length,6);
const kit=e=>Object.fromEntries(e.equipment.map(b=>b.cells));
assert.equal(kit(okm88.find(e=>e.url.endsWith('korpus-kryshka')))['фиксатор ftth кабеля (адаптер)'],'нет');
assert.equal(kit(okm88.find(e=>e.url.endsWith('polnaya-komplektatsiya')))['фиксатор ftth кабеля (адаптер)'],'1 шт');
assert(okm88.every(e=>F.matchesModel(e,'ОКМ-88-2SC')&&F.hasCandidates(e,groups)));
const h318=extra.entries.find(e=>e.url.endsWith('/HTSC-318-8SC.html'));
assert(F.matchesModel(h318,'HTSC-318-8-SC'));assert(!F.matchesModel(h318,'HTSC-318-16-SC'));
assert.equal(A.profile(h318).capacity,72);assert.equal(h318.fields.cassettesIncluded,undefined);
assert(!A.matches(h318,{portSeal:'heat'}));
const g320=extra.entries.find(e=>e.url.endsWith('/mufta-kross-mko-g3-a-18sc/'));
assert(F.matchesModel(g320,'МКО-Г3/C09-20SC'));assert.equal(g320.fields.adapters,'20');
assert.equal(g320.fields.cassettesIncluded,'3');assert.equal(g320.fields.cassettesMax,'4');
console.log('PASS exact OKM-88 kits, HTSC-318 SC variant boundary, optional versus included cassettes and SSD 20-port heading despite legacy URL');

const find=term=>{
  const matches=C.queryMatcher(term);
  return all.filter(e=>matches(C.index(e)));
};
const mogT3='57b74b7afd71db34';
for(const q of ['ССД МОГ-Т3','МОГ-Т-3 ССД','ССД МОГ Т3','МОГ‑Т3 ссд','SSD МОГ-T3','ССД ЛАНСЕТ МОГ-Т–3']){
  assert(find(q).some(e=>e.id===mogT3),q);
}
assert(!find('ССД МОГ-Т9').some(e=>e.id===mogT3));
assert(!find('фффффффффффф').length);
assert.equal(find('').length,all.length);
const example=[{name:'GJS-7002R',article:'130101-00088'}];
assert(C.queryMatcher('130101 00088')(C.index(example[0])));
assert(!C.queryMatcher('00089')(C.index(example[0])));
console.log('PASS search by model and brand in either order, dash variants, mixed lookalikes and article fragments');

const verified=read('verified-catalogue.json');
const merged=C.merge(base,extra,verified).entries;
assert.equal(merged.length,all.length+verified.entries.length);
const result=(term)=>merged.filter(e=>C.queryMatcher(term)(C.index(e)));
assert.equal(result('130101-00088').length,1);
assert(result('ВКМ10/13 МОГ-Т3 ССД').some(e=>e.article==='130101-00088'));
assert.equal(result('130101-00077')[0].id,'57b74b7afd71db34');
assert(result('10787').some(e=>e.article==='10787'));
const vkm=result('130101-00088')[0];
assert(A.matches(vkm,{portSeal:'mechanical',ports:4,capacity:96}));
assert(!A.matches(vkm,{portSeal:'heat'}));
console.log('PASS verified products combine with old rows, exact article search and separate mechanical variant');
