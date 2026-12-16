(function(root){
  'use strict';
  function merge(base,...catalogues) {
    const entries=base.entries.map(entry=>({...entry}));
    const known=new Set(entries.map(entry=>entry.id));
    for (const catalogue of catalogues) {
      for (const entry of catalogue?.entries||[]) {
        if (known.has(entry.id)) throw Error('Duplicate closure catalogue id');
        known.add(entry.id);
        entries.push({...entry});
      }
    }
    for (const entry of entries) {
      for (const catalogue of catalogues) {
        if (catalogue?.identities?.[entry.id]) Object.assign(entry,catalogue.identities[entry.id]);
      }
    }
    return {...base,entries};
  }

  // Vendor markings commonly contain visually identical Cyrillic and Latin letters.
  // Limit folding to lookalikes; do not make similar model numbers equal.
  const lookalikes={а:'a',в:'b',е:'e',к:'k',м:'m',н:'h',о:'o',р:'p',с:'c',т:'t',у:'y',х:'x'};
  function fold(value) {
    return String(value??'').normalize('NFKC').toLocaleLowerCase('ru').replace(/ё/g,'е')
      .replace(/(^|[^\p{L}\p{N}])ssd(?=[^\p{L}\p{N}]|$)/gu,'$1ссд')
      .replace(/[авекмнорстух]/g,c=>lookalikes[c])
      .replace(/[^\p{L}\p{N}]+/gu,'');
  }

  function index(entry) {
    const {name,brand,manufacturer,supplier,article,sku}=entry;
    return [name,brand,manufacturer,supplier,article,sku,...(entry.modelAliases||[]),...(entry.searchAliases||[])].map(fold).filter(Boolean);
  }

  function queryMatcher(query) {
    const words=String(query??'').split(/\s+/u).map(fold).filter(Boolean);
    return index=>words.every(word=>index.some(value=>value.includes(word)));
  }

  root.ClosureCatalogue={merge,index,queryMatcher};
})(typeof module==='object'&&module.exports?module.exports:window);
