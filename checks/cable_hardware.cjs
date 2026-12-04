const assert=require('node:assert/strict'),fit=require('../app/references/hardware/cable-fit.js'),c=require('../app/references/cables.json'),hw=require('../app/references/hardware/hardware.json').products;
const g=id=>c.groups.find(x=>x.id===id),profile=id=>fit.profile({mark:'Кабель',group:id},g(id));assert.equal(profile('aramid').mode,'round');assert.equal(profile('eight').mode,'eight');assert.equal(profile('eight').material,'steel');assert.equal(profile('eight-dielectric').material,'');assert.equal(profile('eight-variable').material,'');assert.equal(fit.profile({group:'eight-dielectric',mark:'X',attributes:{strength:'Выносной стеклопластиковый пруток'}},g('eight-dielectric')).material,'frp');assert.equal(profile('drop-flat-tube').mode,'flat');assert.equal(profile('drop-flat-tube').confirmPassport,true);assert.equal(profile('simplex'),null);assert.equal(profile('wire'),null);assert.equal(profile('tube'),null);assert.equal(profile('opgw-central').mode,'opgw');assert.equal(fit.profile({group:'special',mark:'X',attributes:{application:'Для подвеса'}},g('special')).mode,'');
const q={mode:'round',diameter:9,purpose:'Натяжное крепление',loadKind:'working',load:1.8};let found=hw.filter(p=>fit.matches(p,q));assert(found.length);assert(found.every(p=>p.cableType==='Круглый самонесущий'));assert(!found.some(p=>p.cableType==='Кабель типа «8»'));
const flat={...q,mode:'flat',height:4,width:7};found=hw.filter(p=>fit.matches(p,flat));assert(found.some(p=>p.name.includes('VS-26 Flat')));assert(!hw.filter(p=>fit.matches(p,{...flat,height:40})).length);assert(!hw.filter(p=>fit.matches(p,{...flat,width:70})).length);
const eight={...q,mode:'eight',material:'steel',diameter:5,load:3};found=hw.filter(p=>fit.matches(p,eight));const vs=hw.find(p=>p.name==='Зажим анкерный VS-3-8 для кабеля тип "8"');assert(found.includes(vs));assert.equal(fit.load(vs,'working'),3);assert.equal(fit.load(vs,'breaking'),3.5);assert(!fit.matches(vs,{...eight,material:'frp'}));assert(!fit.matches(vs,{...eight,load:3.2}));assert(fit.matches(vs,{...eight,loadKind:'breaking',load:3.2}));assert(hw.some(p=>fit.matches(p,{...eight,material:'frp',loadKind:'breaking',load:3})));assert(!hw.some(p=>fit.matches(p,{...eight,material:''})));assert(!hw.some(p=>fit.matches(p,{...q,mode:'opgw'})));assert(!hw.some(p=>fit.matches(p,{...q,diameter:0})));assert(!hw.some(p=>fit.matches(p,{...q,load:0})));assert(!fit.matches({...vs,sourceConflict:true},eight));assert.equal(fit.range('5×13'),null);assert.deepEqual(fit.range('3 … 7'),{min:3,max:7});
console.log('PASS cable hardware: eligibility, round/flat/messenger/OPGW separation, dimensions, steel/FRP, working versus breaking load, unknown/conflicting values excluded');

assert.equal(fit.profile({group:'aramid',mark:'X',attributes:{application:'Только помещение'}},g('aramid')),null);

// Factory-rated cable limits take precedence over clamp load labels.
const sarmat=hw.find(p=>p.name==='ЗПС-Д-14,0-14,9/15');
assert(sarmat);assert.equal(fit.load(sarmat,'cableMdrn'),70);assert.equal(fit.load(sarmat,'holding'),15);assert.equal(fit.load(sarmat,'working'),null);assert.equal(fit.load(sarmat,'breaking'),null);
assert(fit.matches(sarmat,{...q,purpose:'Поддерживающее крепление',diameter:14.5,loadKind:'cableMdrn',load:70}));
assert(!fit.matches(sarmat,{...q,purpose:'Поддерживающее крепление',diameter:14.5,loadKind:'cableMdrn',load:70.1}));
assert(!fit.matches(sarmat,{...q,purpose:'Поддерживающее крепление',diameter:14.5,loadKind:'holding',load:10})); // “up to” is not a guaranteed minimum
const limited={...sarmat,properties:[...sarmat.properties,['Рабочая нагрузка, кН','100']]};
assert(!fit.matches(limited,{...q,purpose:'Поддерживающее крепление',diameter:14.5,loadKind:'cableMdrn',load:71}));
const install=hw.find(p=>p.brand==='INSTALL'&&p.name.includes('НСО-1,5(3)-4,6/5,5'));
assert(install);assert.equal(fit.load(install,'working'),1.5);assert.equal(fit.load(install,'holding'),3);assert.equal(fit.load(install,'breaking'),null);
assert(fit.matches(install,{...q,diameter:4.8,loadKind:'working',load:1.5}));
assert(fit.matches(install,{...q,diameter:4.8,loadKind:'cableMdrn',load:1.5}));
assert(!fit.matches(install,{...q,diameter:4.8,loadKind:'cableMdrn',load:3}));
assert(!fit.matches(install,{...q,diameter:4.8,loadKind:'breaking',load:3}));
const explicit=hw.find(p=>p.name==='ЗНС-Д-12,0-12,9/8');
assert(explicit);assert(fit.matches(explicit,{...q,diameter:12.9,loadKind:'cableMdrn',load:4}));
assert(!fit.matches(explicit,{...q,diameter:12.91,loadKind:'cableMdrn',load:4}));
assert(!fit.matches(explicit,{...q,diameter:12.5,loadKind:'cableMdrn',load:8}));
assert(!fit.matches(explicit,{...q,diameter:12.5,loadKind:'cableMdrn',load:4,shell:'tracking'}));
assert(!fit.matches(explicit,{...q,diameter:12.5,loadKind:'cableMdrn',load:4,span:300}));
const essp=hw.find(p=>p.brand==='ЭССП / ТРИАС'&&p.name==='Зажим натяжной НСО-10,0/11,1-11 (10) с коушем К 25');
assert(essp);assert.equal(fit.load(essp,'holding'),10);assert.equal(fit.load(essp,'working'),null);
assert(fit.matches(essp,{...q,diameter:10.5,loadKind:'holding',load:10}));
assert(!fit.matches(essp,{...q,diameter:10.5,loadKind:'cableMdrn',load:10}));
const specs=require('../app/references/hardware/cable-specifications.json');
for(const [id,e] of Object.entries(specs.entries)){
 assert(c.entries.some(x=>x.id===id));
 for(const source of e.sourceIds)assert(specs.sources[source]?.url.startsWith('http'));
 for(const key of e.variantIds){const v=specs.variants[key];assert(v&&v.ratedTensionKN>0);assert(v.diameterMm>0||v.dimensionsMm?.length===2||v.diameterRangeMm?.length===2);assert(v.sourceProperties.length);}
}
const osk=specs.entries['direct-osk-0'].variantIds.map(id=>specs.variants[id]);
const execution=osk.find(v=>v.label.endsWith('8Е2-1,5'));assert(execution);assert.deepEqual(fit.executionValues(execution,'flat'),{loadKind:'cableMdrn',load:1.5,height:2.8,width:4.6});
assert.deepEqual(fit.executionValues({diameterMm:15,ratedTensionKN:7,diameterRole:'opticalBody'},'eight'),{loadKind:'cableMdrn',load:7});
assert(specs.entries.c060.variantIds.every(id=>!specs.variants[id].source.endsWith('/oksm/')&&!specs.variants[id].source.endsWith('/oksd/')));
assert(specs.entries.c061.variantIds.every(id=>!specs.variants[id].source.endsWith('/oklzh-01/')));
console.log('PASS factory execution selection, explicit cable MDRN, conservative working-load fallback, holding-strength semantics, manufacturer boundaries and data provenance');

const bounds={...q,diameter:12,diameterMin:11,diameterMax:13,loadKind:'cableMdrn',load:4};
assert(!fit.matches(explicit,bounds));
const rangeClamp={...explicit,properties:[['Диаметр кабеля, мм','11–13']]};
assert(fit.matches(rangeClamp,bounds));
assert(!fit.matches(rangeClamp,{...bounds,diameterMax:13.01}));
const koscab=specs.variants[specs.entries['direct-koscab-selfsupport-21'].variantIds[0]];
assert.deepEqual(fit.executionValues(koscab,'round'),{loadKind:'cableMdrn',load:7,diameter:10,diameterMin:9,diameterMax:11});
const messenger=specs.entries.c1078.variantIds.map(id=>specs.variants[id]).find(v=>v.diameterRole==='messenger'&&v.ratedTensionKN===2.6);
assert(messenger);assert.equal(fit.executionValues(messenger,'eight').diameter,3.8);
const met=hw.find(p=>p.brand==='МеталлПром'&&p.name==='ПСО-4-7,3/8,8');
assert(met);assert.equal(fit.load(met,'cableTension'),4);assert.equal(fit.load(met,'holding'),null);
assert(fit.matches(met,{...q,purpose:'Поддерживающее крепление',diameter:8,loadKind:'cableMdrn',load:4}));
assert(!fit.matches(met,{...q,purpose:'Поддерживающее крепление',diameter:8,loadKind:'cableMdrn',load:4.01}));
const mzva=hw.find(p=>p.brand==='МЗВА / ЧЭМЗ'&&p.cableFit?.workingTensionChoicesKN?.length);
assert(mzva);assert.deepEqual(fit.matchingLoad(mzva,'cableMdrn',28),{value:30,kind:'working'});
assert(fit.matches(mzva,{...q,diameter:13.2,loadKind:'cableMdrn',load:28}));
assert(!fit.matches(mzva,{...q,diameter:13.2,diameterMin:12.2,diameterMax:14.2,loadKind:'cableMdrn',load:28}));
console.log('PASS full diameter tolerance coverage, coated-messenger execution, factory cable-tension limits and configurable load selection');
