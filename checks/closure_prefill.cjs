const assert=require('node:assert/strict'),fs=require('node:fs');
const {ClosureAnalogues:A}=require('../app/references/closures/analogs.js');
const {ClosureFunctionalAnalogues:F}=require('../app/references/closures/functional-analogs.js');
const entries=JSON.parse(fs.readFileSync('app/references/closures/closures.json')).entries,links=JSON.parse(fs.readFileSync('app/references/closures/functional-analogs.json'));F.enrich(entries,links);
const source=entries.find(e=>e.name.includes('МТОК-В3/216'));
const req=A.requirementsFrom(source);assert.equal(req.capacity,216);assert.equal(req.kind,'dome');assert.equal(req.bodySeal,'mechanical');assert.equal(req.ip,'IP68');
const cross=entries.find(e=>e.name.includes('МКО-П1/С09-10SC'));assert.equal(A.requirementsFrom(cross).adapterType,cross.fields.adapterType||'');
const unknown={name:'Unknown',fields:{}};const missing=A.requirementsFrom(unknown);assert.equal(missing.capacity,null);assert.equal(missing.transit,undefined);assert.equal(missing.portSeal,'');
for(const entry of entries){const profile=A.profile(entry),defaults=A.requirementsFrom(entry);assert.equal(defaults.capacity,profile.capacity);assert.equal(defaults.ports,profile.ports);if(profile.transitKnown)assert.equal(defaults.transit,profile.transit);else assert.equal(defaults.transit,undefined);assert(!('supplier' in defaults));assert(!('brand' in defaults));}
const other=entries.find(e=>e.name.includes('МВОТ-3611-22-32'));assert.equal(A.requirementsFrom(other).capacity,32);assert.equal(A.requirementsFrom(source).capacity,216);
console.log('PASS source-model defaults across all catalogue entries; unknown values stay unknown; adapter case retained; vendors unrestricted; source model switching remains independent');
