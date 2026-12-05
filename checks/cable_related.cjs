const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/references/references.js','utf8');
const context={};vm.createContext(context);vm.runInContext(source.match(/function relatedConstruction\([^\n]+/)[0],context);
const data=JSON.parse(fs.readFileSync('app/references/cables.json','utf8'));
const related=id=>{const selected=data.entries.find(e=>e.id===id);assert(selected);return data.entries.filter(e=>context.relatedConstruction(e,selected));};
for(const id of ['c1423','c1424','direct-sl-hybrid-П','direct-sl-hybrid-У','direct-sl-hybrid-НУ']){
 const rows=related(id);for(const candidate of ['direct-osk-6','direct-osk-7','direct-osk-8','direct-osk-9','d586'])assert(rows.some(e=>e.id===candidate),id+' / '+candidate);
 assert(rows.every(e=>e.group.startsWith('hybrid')));
}
const pc=related('direct-sl-hybrid-ПЦ');assert.deepEqual(pc.map(e=>e.id).sort(),['d586','direct-osk-9','direct-sl-hybrid-ПЦ'].sort());assert(pc.every(e=>e.attributes.frpCount==='2'));
const other=data.entries.find(e=>!e.group.startsWith('hybrid'));assert(related(other.id).every(e=>e.group===other.group));
assert(source.includes("$('group').value=activeAnalog?.group==='hybrid'?'':id"));
console.log('PASS OEK similar constructions, OEK-PC two peripheral rods, other construction boundaries');
