"""Closure reference matching is exact, evidence-backed, and metadata-only."""
import os,sys,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import competitor_manufacturers as m
from competitor_closure_match import models

def closure(name,**extra):return m.enrich(dict(name=name,category='Муфты',provider='nk',url='https://nk-groupltd.ru/test',prices=[],properties={})|extra)
for name,key in [('Муфта МВОТ-3520-41-84-1К12/3Т','volsip'),('Муфта MВOT-3520-41-84-1К12/3Т','volsip'),('Муфта МТОК-В3/216-1КТ3645-К','ssd'),('Муфта HTSC-102','huatel'),('Муфта SNR-FT-E','snr')]:
 p=closure(name);assert p['manufacturerKey']==key,(name,p);assert p['closureReferenceUrl'];assert m.enrich(p)==p
p=closure('Муфта МВОТ-3520-41-84-1К12/3Т-999');assert p['manufacturerKey']=='volsip' and not p['brandProductUrl'] and p['closureFamily']=='МВОТ-3520','Brand family is known; unverified kit has no exact product link'
p=closure('Муфта МВОТ-3520-41-84-1К12/3Т.2');assert p['manufacturerKey']=='volsip' and not p['brandProductUrl'],'Unverified suffix has no exact product link'
assert models('Муфта МВОТ-350-К6/3645(1)-1О/4К-6К')!=models('Муфта МВОТ-350-К6/3645(2)-1О/4К-6К')
assert closure('Муфта LIGHT PON Т8.2 KSC')['brand']=='KSC'
assert closure('Муфта LIGHT PON Т8.2 KSC')['manufacturer']==''
assert closure('Муфта GJS-5002')['manufacturerKey']=='unknown','Generic OEM model does not identify a factory'
assert closure('Комплект ввода для муфты МТОК-В3/216-1КТ3645-К')['manufacturerKey']=='unknown','Accessory is not the referenced closure'
assert closure('Муфта МВОТ-3520-41-84-1К12/3Т',manufacturerDeclaration='Другой завод')['manufacturer']=='Другой завод'
assert closure('Муфта HTSC-102',brandDeclaration='Другой бренд')['manufacturerKey']=='brand:другойбренд'
p=closure('Соединительная муфта на 1 порт',provider='nag',url='https://shop.nag.ru/product/25696.snr-ftb-01');assert p['brand']=='SNR' and p['brandProductUrl']==p['url']
p=closure('Муфта HTSC-102');assert p['brand']=='Huatel' and not p['manufacturer'] and not p['manufacturerProductUrl'] and p['closureReferenceUrl'].startswith('https://fibertool.ru/'),'Supplier evidence is not a factory website'
p=closure('Муфта МВОТ-144-4-Т-3-72');assert p['manufacturerKey']=='volsip' and p['brandLinkKind']=='catalogue' and '#page=5' in p['brandProductUrl']
p=closure('Муфта МВОТ-216-6-Т-1-36');assert p['manufacturerKey']=='volsip' and not p['brandProductUrl'] and p['closureFamily']=='МВОТ-216','Different ports must not use the exact documented variant link'
p=closure('Муфта МВОТ-3520-41-84-1К12/3Т');assert p['brandProductUrl'].startswith('https://volsip.ru/')
# Secondary models and compatibility claims are not product identity.
for name in ['FB-GJS-5002 Муфта оптическая (HTSC-502)','FB-GJS-6006 Муфта (GPJ-M, HTSC-101)','Муфта GJS-5002 (аналог Huatel HTSC-102)','Муфта GJS-5002, совместима с Huatel HTSC-102']:
 p=closure(name);assert p['manufacturerKey']=='unknown',(name,p)
assert closure('Муфта Huatel HTSC-102')['manufacturerKey']=='huatel'
assert closure('Муфта МВОТ-3520-41-84-1К12/3Т (аналог HTSC-502)')['manufacturerKey']=='volsip'
p=closure('Муфта Huatel HTSC-102',manufacturerDeclaration='Другой завод',brandDeclaration='Huatel')
assert p['manufacturer']=='Другой завод' and p['brand']=='Huatel' and not p.get('manufacturerProductUrl')
p=closure('Муфта Huatel HTSC-102',brandDeclaration='Другой бренд');assert p['manufacturerKey']=='brand:другойбренд'
article=next(iter(m.DATA['ssdArticles']))
p=closure('Муфта '+article,manufacturerDeclaration='Другой завод',brandDeclaration='Huatel')
assert p['manufacturer']=='Другой завод' and not p.get('manufacturerProductUrl')
p=closure('FB-GJS-5002 Муфта (HTSC-502)',manufacturerVersion='manufacturer-v5-closure-brands',manufacturerKey='huatel',brand='Huatel',manufacturerEvidence='reference-closure-model')
assert p['manufacturerKey']=='unknown' and not p['brand'] and m.enrich(p)==p
p=closure('Муфта Huatel HTSC-102',brandDeclaration='Huatel');assert p['manufacturerKey']=='huatel' and m.enrich(p)==p
p=closure('Муфта МОКС КТ-А4(48)-4xКА12/3/1/КЗ/ПК');assert p['manufacturerKey']=='install' and not p['manufacturer'] and p['brandLinkKind']=='product' and '/21815/' in p['brandProductUrl']
for name in ['Муфта МОКС РМ-А2(4)мини','Муфта МОКС ДМ-X4(16)']:
 p=closure(name);assert p['manufacturerKey']=='install' and not p['manufacturer'] and p['brandLinkKind']=='catalogue',(name,p)
 assert m.enrich(p)==p
p=closure('Муфта МОКС КТ-А4(48)-4xКА12/3/1/ДРУГОЕ');assert p['manufacturerKey']=='install' and not p['brandProductUrl']
for name in ['Муфта МВОТ-К-64-4-Т-2-64-SC-8','Муфта МВОТ-5544-33-96','Муфта МВОТ-216-4-Т-1-36']:
 p=closure(name);assert p['manufacturerKey']=='volsip' and p['brandLinkKind']=='catalogue'
for name,key in [('Муфта МВОТ-5120-44-216-6Л36/4М18','volsip'),('Муфта МТОК-Л7/48-1КС1645-К','ssd'),('Муфта-кросс МКО-Г3/С09-2/8SC-2PLC8-SC/APC','ssd'),('Муфта МОКС ДМ-Б6(96)-2xДА24','install'),('Муфта ОМТ-В3-216-1Т4-4П-1КТ3645 КСС','kss'),('Муфта NL-FTTH-08','netlink')]:
 p=closure(name);assert p['manufacturerKey']==key,(name,p);assert m.enrich(p)==p
assert closure('Муфта МВОТ-9999-44-108')['manufacturerKey']=='unknown'
assert closure('Муфта GJS-5002, аналог МВОТ-3520-41-84')['manufacturerKey']=='unknown'
p=closure('Муфта МВОТ-5120-44-216-6Л36/4М18',manufacturerDeclaration='Другой завод');assert p['manufacturer']=='Другой завод'
p=closure('Муфта ОМТ-В3-216-1Т4-4П-1КТ3645 КСС',sku='130103-00050',manufacturerDeclaration=m.MAKERS['ssd']['name'],manufacturerEvidence='official-article',manufacturerVersion='manufacturer-v5-closure-brands')
assert p['manufacturerKey']=='kss' and not p['manufacturer'] and m.enrich(p)==p
p=closure('Муфта ОМТ-В3-216-1Т4-4П-1КТ3645',properties={'Производитель':'ССД'});assert p['manufacturerKey']=='ssd','Explicit source claim is preserved'
p=closure('Муфта безымянная',sku=next(iter(m.DATA['ssdArticles'])));assert p['manufacturerKey']=='unknown','Supplier article alone is not a factory claim'
assert closure('Муфта МОКС РМ-В6(96)к-2xРВ24')['manufacturerKey']=='install'
assert closure('Муфта МВОТ-5120-44-288-8Л36/4М18')['manufacturerKey']=='volsip'
assert closure('Изолента для муфт МТОК-Г3')['manufacturerKey']=='unknown'
assert closure('Муфта GJS-5002 (МВОТ-5120-44-216)')['manufacturerKey']=='unknown'
assert closure('Муфта МВОТ-350-К6/3645(1)-ПРПЛ20SC-1О/4К-4К')['manufacturerKey']=='volsip'
assert closure('Муфта МКО-Л6/А-8SC-ФТ8х3')['manufacturerKey']=='ssd'
for name in ['Кросс-муфта МВОТ-К-64-2-Т-1-32-SC-8','Кросс-муфта МВОТ-К-24','Муфта МВОТ-К-64']:
 p=closure(name);assert p['manufacturerKey']=='volsip' and p.get('closureFamily') in ('МВОТ-К-64','МВОТ-К-24'),(name,p)
assert closure('Оптическая муфта GJS-F01 (Huatel HTSC-F01)')['manufacturerKey']=='huatel','An explicitly named brand is a declaration, unlike a bare alternate model code'
assert closure('Муфта МВОТ-108-3-Т-1-36')['manufacturerKey']=='volsip'
with tempfile.TemporaryDirectory() as tmp:
 os.environ['DATA_DIR']=tmp
 import competitor_catalog as c
 c.init();p=c.make(c.BY_SOURCE['nk'],'https://nk-groupltd.ru/reference-closure-fixture','Муфта HTSC-102');p.update(manufacturerVersion='manufacturer-v2',manufacturerKey='unknown',manufacturerLabel='Не указан',prices=[c.price('Цена','500',currency='RUB')])
 with c.crm_store.connect() as db:
  db.execute('insert or replace into competitor_products values(?,?,?,?,?,?,?,?)',(p['id'],p['provider'],p['category'],p['name'],'',json.dumps(p),1,p['checkedAt']));db.execute('insert or replace into competitor_makers values(?,?,?)',(p['id'],'unknown','Не указан'));db.execute("delete from competitor_migrations where id='manufacturer-v9-multipart-closures'")
  wrong=c.make(c.BY_SOURCE['nk'],'https://nk-groupltd.ru/alternate-model-fixture','FB-GJS-5002 Муфта (HTSC-502)')
  wrong.update(manufacturerVersion='manufacturer-v5-closure-brands',manufacturerKey='huatel',brand='Huatel',manufacturerEvidence='reference-closure-model',prices=p['prices'])
  db.execute('insert or replace into competitor_products values(?,?,?,?,?,?,?,?)',(wrong['id'],wrong['provider'],wrong['category'],wrong['name'],'',json.dumps(wrong),1,wrong['checkedAt']))
  db.execute('insert or replace into competitor_makers values(?,?,?)',(wrong['id'],'huatel','Huatel (бренд)'))
  history=db.execute('select count(*) from competitor_price_history').fetchone()[0]
 c.init()
 with c.crm_store.connect() as db:
  actual=json.loads(db.execute('select payload from competitor_products where id=?',(p['id'],)).fetchone()[0]);assert actual['manufacturerKey']=='huatel' and actual['prices']==p['prices'] and actual['checkedAt']==p['checkedAt'];assert db.execute('select count(*) from competitor_price_history').fetchone()[0]==history
  corrected=json.loads(db.execute('select payload from competitor_products where id=?',(wrong['id'],)).fetchone()[0]);assert corrected['manufacturerKey']=='unknown' and corrected['prices']==wrong['prices']
 print('PASS closure makers: exact whole variants, mixed alphabets, generic OEM ambiguity, accessories, declaration priority, supplier-vs-factory links, idempotence and metadata-only backfill')
