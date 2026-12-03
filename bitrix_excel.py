"""Read responsible managers from a bounded, ordinary Bitrix XLSX export."""
from io import BytesIO
from pathlib import PurePosixPath
import datetime,hashlib,math,re,unicodedata,zipfile
import openpyxl
from bitrix_import import MANAGERS
import bitrix_contacts as contacts

def text(value):return ' '.join(unicodedata.normalize('NFKC',str(value or '')).split())
def key(value):return text(value).casefold().replace('ё','е')
HEADERS=['ID компании','Название','Ответственный менеджер']

def header(sheet):
 if sheet.max_column>64 or sheet.max_row>20020:raise ValueError('В листе слишком много строк или столбцов')
 for row in sheet.iter_rows(min_row=1,max_row=min(20,sheet.max_row)):
  found=[[cell for cell in row if key(cell.value)==key(name)] for name in HEADERS]
  if all(len(cells)==1 for cells in found):return row[0].row,[cells[0].column for cells in found]
 return None

def prepare(content,filename,date='',sheet_name='',mode='responsibles-only'):
 if mode not in ('responsibles-only','linked-contacts-only','responsibles-and-contacts'):raise ValueError('Выберите, какие данные обновлять')
 if not isinstance(content,bytes) or not content or len(content)>10_000_000:raise ValueError('Выберите Excel-файл размером до 10 МБ')
 source=PurePosixPath(str(filename).replace('\\','/')).name
 if not source.lower().endswith('.xlsx') or len(source)>200 or any(ord(c)<32 for c in source):raise ValueError('Нужен обычный файл .xlsx')
 if not date:
  found=re.search(r'(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)',source);date=found[1] if found else ''
 try:
  if datetime.date.fromisoformat(date).isoformat()!=date:raise ValueError()
 except (ValueError,TypeError):raise ValueError('Укажите дату выгрузки')
 try:
  with zipfile.ZipFile(BytesIO(content)) as archive:
   files=archive.infolist()
   if len(files)>3000 or sum(f.file_size for f in files)>40_000_000 or len({f.filename for f in files})!=len(files):raise ValueError('Excel-файл слишком большой или повреждён')
   if any(f.flag_bits&1 or 'vbaproject' in f.filename.casefold() for f in files):raise ValueError('Нужен Excel-файл без пароля и макросов')
  book=openpyxl.load_workbook(BytesIO(content),read_only=True,data_only=False,keep_links=False)
 except ValueError:raise
 except Exception:raise ValueError('Не удалось прочитать Excel. Выберите обычный файл .xlsx без пароля')
 try:
  if sheet_name:
   if sheet_name not in book.sheetnames:raise ValueError('В файле нет указанного листа Excel')
   sheet=book[sheet_name];heads=header(sheet)
  else:
   preferred=next((s for s in book if key(s.title)=='компании без дублей'),None)
   if preferred is not None:sheet=preferred;heads=header(sheet)
   else:
    candidates=[]
    for candidate in book:
     heads=header(candidate)
     if heads:candidates.append((candidate,heads))
    if len(candidates)>1:raise ValueError('В файле несколько таблиц компаний. Укажите название листа Excel')
    sheet,heads=candidates[0] if candidates else (book.active,None)
  if not heads:raise ValueError('Нужны колонки: ID компании, Название, Ответственный менеджер')
  start,cols=heads;managers={key(alias):name for name in MANAGERS for alias in (name,' '.join(reversed(name.split())))}
  contact_cols={}
  if mode!='responsibles-only':
   header_cells=next(sheet.iter_rows(min_row=start,max_row=start))
   for field in contacts.FIELDS:
    matches=[c.column for c in header_cells if key(c.value)==key(field)]
    if len(matches)>1:raise ValueError('Повторяется колонка «'+field+'»')
    if matches:contact_cols[field]=matches[0]
   if mode=='linked-contacts-only' and not any(k in contact_cols for k in (contacts.FIELDS[1],contacts.FIELDS[2],contacts.FIELDS[4],contacts.FIELDS[5])):raise ValueError('В файле нет колонок с телефонами или почтой связанных контактов')
  companies=[];seen={};problems=[]
  for row in sheet.iter_rows(min_row=start+1):
   cells=[row[col-1] for col in cols];values=[text(c.value) for c in cells]
   if not any(values):continue
   number=next(c.row for c in cells if c.value is not None)
   if any(c.data_type in ('f','e') for c in cells):problems.append(f'Строка {number}: замените формулы и ошибки в обязательных колонках обычными значениями');continue
   raw=cells[0].value;crm_id=values[0]
   if isinstance(raw,(int,float)) and not isinstance(raw,bool):
    if raw<=0 or raw>2**53 or not math.isfinite(raw) or raw!=int(raw):problems.append(f'Строка {number}: некорректный ID компании');continue
    crm_id=str(int(raw))
   if not re.fullmatch(r'[1-9]\d{0,19}',crm_id):problems.append(f'Строка {number}: некорректный ID компании');continue
   name,raw_owner=values[1:];owner=managers.get(key(raw_owner))
   if not name or len(name)>10000:problems.append(f'Строка {number}: укажите название компании');continue
   if not owner:problems.append(f'Строка {number}: неизвестный ответственный «{raw_owner}»');continue
   if crm_id in seen:problems.append(f'Строки {seen[crm_id]} и {number}: повторяется ID {crm_id}');continue
   contact_fields={}
   for field,col in contact_cols.items():
    cell=row[col-1]
    if cell.data_type in ('f','e'):problems.append(f'Строка {number}: замените формулу или ошибку в колонке «{field}» значением');continue
    value=cell.value
    if isinstance(value,float) and math.isfinite(value) and value==int(value):value=int(value)
    contact_fields[field]=contacts.clean(value)
   seen[crm_id]=number;company={'crmId':crm_id,'name':name,'owner':owner,'row':number}
   if mode!='responsibles-only':company['contactFields']=contact_fields
   companies.append(company)
  if problems:raise ValueError('\n'.join(problems[:30])+('\nДругих ошибок: '+str(len(problems)-30) if len(problems)>30 else ''))
  if not companies or len(companies)>20000:raise ValueError('В таблице должно быть от 1 до 20 000 компаний')
  return {'format':'osk-bitrix-company-import-v1','mode':mode,'date':date,'sourceFile':source,'sourceSha256':hashlib.sha256(content).hexdigest(),'sheet':sheet.title,'companies':companies}
 finally:book.close()
