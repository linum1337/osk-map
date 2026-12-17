const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const base = require('../app/references/hardware/hardware.json').products;
const {products} = require('../app/references/hardware/volsip-additions.json');
const analogs = require('../app/references/hardware/analogs.js');
const picker = require('../app/references/hardware/parameter-picker.js');
const ids = [...base,...products].map(p=>p.id);
assert.equal(new Set(ids).size,ids.length);
const seenSourceIds = new Set();
for (const p of products) {
  assert.equal(p.brand, 'Volsip');
  assert.match(p.id,/^volsip-catalog-\d+$/);
  assert.match(p.url,/^https:\/\/volsip\.ru\/(katalog|catalog)\//);
  assert.match(p.image,/^https:\/\/volsip\.ru\/components\/com_jshopping\/files\/img_products\//);
  assert.equal(p.image,p.imageSource);
  assert.ok(p.catalogueOnly && p.properties[0][0] === 'Раздел каталога');
  assert.equal(p.load, null);
  assert.deepEqual(analogs.candidates(p,base),[]);
  assert.equal(picker.matches(p,{load:Number.MAX_SAFE_INTEGER,loadKind:'working'}),false,p.name);
  for(const id of p.sourceIds){assert.ok(!seenSourceIds.has(id));seenSourceIds.add(id);}
}
assert.ok(products.length>500);
for(const id of ['10806','9930','9749']) assert.ok(seenSourceIds.has(id));
const hardware=fs.readFileSync('app/references/hardware/hardware.js','utf8');
const code=hardware.slice(hardware.indexOf('const searchKey='),hardware.indexOf('const productImage='));
const matches=vm.runInNewContext(code+'\nmatchesSearch');
const ref=[...base,...products].find(p=>p.name.includes('УК-П-01-Г'));
assert.ok(matches(ref,'волсип ук-п-01-г'));
assert.ok(matches(ref,'ук п 01 г volSiP'));
assert.ok(!matches(ref,'волсип МВОТ-5120-10-99'));
console.log('PASS Volsip coverage: source records, no duplicate IDs, search aliases, incomplete references cannot qualify as verified analogs');
