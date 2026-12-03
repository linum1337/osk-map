"""Direct XLSX preview/apply, source fidelity and rejection of unsafe inputs."""
import base64,copy,io,json,os,sys,tempfile,zipfile
from pathlib import Path
from xml.sax.saxutils import escape
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bitrix_excel as x
def fixture(rows,formula=False,sheet='Компании без дублей',extra=None):
 data=io.BytesIO()
 with zipfile.ZipFile(data,'w',zipfile.ZIP_DEFLATED) as z:
  z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
  z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
  z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="'+escape(sheet)+'" sheetId="1" r:id="rId1"/></sheets></workbook>')
  z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
  body=[]
  for i,row in enumerate(rows,1):
   cells=[]
   for j,value in enumerate(row):
    if value is None:continue
    ref=chr(65+j)+str(i)
    if formula and i==3 and j==2:cells.append(f'<c r="{ref}"><f>1+1</f><v>2</v></c>')
    elif isinstance(value,int):cells.append(f'<c r="{ref}" t="n"><v>{value}</v></c>')
    else:cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>')
   body.append(f'<row r="{i}">'+''.join(cells)+'</row>')
  z.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:'+chr(64+max(map(len,rows)))+str(len(rows))+'"/><sheetData>'+''.join(body)+'</sheetData></worksheet>')
  if extra:z.writestr(*extra)
 return data.getvalue()
rows=[['Отчёт компаний'],x.HEADERS,[42,'Тест <клиент>','Анна Скрынник'],[None,None,None],['43','Другая компания','Логинов Андрей']]
content=fixture(rows);name='Компании_Битрикс24_2026-12-03.xlsx';payload=x.prepare(content,name)
assert payload['mode']=='responsibles-only' and payload['date']=='2026-12-03' and payload['sheet']=='Компании без дублей'
assert payload['companies']==[{'crmId':'42','name':'Тест <клиент>','owner':'Скрынник Анна','row':3},{'crmId':'43','name':'Другая компания','owner':'Логинов Андрей','row':5}]
assert x.prepare(content,'отчёт.xlsx','2026-12-01')['date']=='2026-12-01'
for data,filename,date in [(b'not excel',name,''),(content,'отчёт.xlsx',''),(content,name,'2026-02-30'),(fixture(rows,formula=True),name,''),(fixture(rows+[[42,'Дубль','Логинов Андрей']]),name,''),(fixture([x.HEADERS,[42,'Клиент','Неизвестный']]),name,''),(fixture([['Неверный заголовок']]),name,''),(fixture(rows,extra=('xl/vbaProject.bin','macro')),name,'')]:
 try:x.prepare(data,filename,date)
 except ValueError:pass
 else:raise AssertionError((filename,'Invalid export accepted'))
with tempfile.TemporaryDirectory() as tmp:
 os.environ.update(DATA_DIR=tmp,APP_USER='admin',APP_PASSWORD='excel-api-fixture-password')
 import server,crm_store,manage_users
 with crm_store.connect() as c:
  c.execute('DELETE FROM records');c.execute('DELETE FROM history');c.execute('DELETE FROM accounts')
  r={'officeId':'office-1','name':'Сохранённое название','manager':'Логинов Андрей','notes':'Заметка менеджера','status':'В работе','website':'https://example.invalid','crmMatches':[{'id':'42','owner':'Логинов Андрей','phone':'00123'}]}
  c.execute('INSERT INTO records VALUES(?,?,7)',('office-1',json.dumps(r)))
 manage_users.import_users([{'login':'Тест Менеджер','manager':'Логинов Андрей','password':'manager-excel-password'}])
 client=server.app.test_client();auth=lambda login,password:{'Authorization':'Basic '+base64.b64encode((login+':'+password).encode()).decode(),'X-Requested-With':'OSK-Map'}
 admin=auth('admin',os.environ['APP_PASSWORD']);manager=auth('Тест Менеджер','manager-excel-password')
 def upload(headers=admin,data=content,mode=None):return client.post('/api/bitrix/preview-xlsx',headers=headers,data={'file':(io.BytesIO(data),name),**({'mode':mode} if mode else {})})
 assert upload({}).status_code==401 and upload(manager).status_code==403
 assert upload({k:v for k,v in admin.items() if k!='X-Requested-With'}).status_code==403
 assert upload({**admin,'Origin':'https://evil.invalid'}).status_code==403
 before=crm_store.rows();res=upload();assert res.status_code==200,res.data
 assert crm_store.rows()==before and res.json['summary']['managerChangesCount']==1 and res.json['summary']['unmatchedCompaniesCount']==1
 assert res.json['payload']==payload
 result=client.post('/api/bitrix/import',headers=admin,json=res.json['payload']);assert result.status_code==200,result.data
 after=crm_store.rows()[0];assert after['manager']=='Скрынник Анна' and after['crmMatches'][0]['owner']=='Скрынник Анна'
 for key in ('name','notes','status','website'):assert after[key]==r[key]
 assert after['crmMatches'][0]['phone']=='00123' and after['version']==8
 assert upload().json['summary']['alreadyImported']
 assert client.post('/api/bitrix/preview-xlsx',headers=admin,data={}).status_code==400
 assert upload(data=b'bad workbook').status_code==400
 assert len(list((Path(tmp)/'backups').glob('before-bitrix-*.sqlite3')))==1
 contact_values=['Первый человек','79991112233','person@example.invalid','Первый человек\nБез телефона\nТретий человек','79991112233\n79994445566','person@example.invalid\nthird@example.invalid']
 contact_book=fixture([x.HEADERS+list(x.contacts.FIELDS),[42,'Клиент','Логинов Андрей',*contact_values]])
 check=upload(data=contact_book,mode='linked-contacts-only');assert check.status_code==200,check.data
 assert check.json['summary']['contactCompaniesCount']==1 and check.json['summary']['managerChangesCount']==0
 assert check.json['payload']['companies'][0]['contactFields']['Все контакты']==contact_values[3]
 applied=client.post('/api/bitrix/import',headers=admin,json=check.json['payload']);assert applied.status_code==200
 r=crm_store.rows()[0];assert r['manager']=='Скрынник Анна' and 'third@example.invalid' in r['crmMatches'][0]['email']
 both=upload(data=contact_book,mode='responsibles-and-contacts');assert both.status_code==200 and both.json['summary']['managerChangesCount']==1
 assert client.post('/api/bitrix/import',headers=admin,json=both.json['payload']).status_code==200
 assert crm_store.rows()[0]['manager']=='Логинов Андрей'
 assert upload(mode='linked-contacts-only').status_code==400 and upload(mode='invalid').status_code==400
 print('PASS direct Excel contact columns, multiline source fidelity and contact-only/combined preview/application')
 print('PASS XLSX date/header/row/ID/owner fidelity, aliases, formula/duplicate/macro rejection, admin/CSRF gates, read-only preview, transactional import/backup, unrelated fields and repeated imports')
