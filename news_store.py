"""Structured news imported from a private HTML digest, never executed as HTML."""
import hashlib,json,logging,secrets,stat,threading,time,zipfile,io
from contextlib import closing
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
from bs4 import BeautifulSoup,NavigableString
import crm_store,admin_store
from news_images_20261204 import refresh_images
MAX=2_000_000
RETENTION_SECONDS=10*24*60*60
_cleanup_log=logging.getLogger(__name__)

def init():
 with closing(crm_store.connect()) as c, c:
  c.executescript('''CREATE TABLE IF NOT EXISTS industry_news(id TEXT PRIMARY KEY,published TEXT NOT NULL,data TEXT NOT NULL,created INTEGER NOT NULL);
 CREATE INDEX IF NOT EXISTS industry_news_created ON industry_news(created);
 CREATE TABLE IF NOT EXISTS news_retired_ids(id TEXT PRIMARY KEY);
 CREATE TABLE IF NOT EXISTS news_previews(token TEXT PRIMARY KEY,actor TEXT NOT NULL,expires INTEGER NOT NULL,digest TEXT NOT NULL,data TEXT NOT NULL,result TEXT);
 CREATE TABLE IF NOT EXISTS news_imports(digest TEXT PRIMARY KEY,filename TEXT NOT NULL,actor TEXT NOT NULL,created INTEGER NOT NULL,result TEXT NOT NULL);''')
  refresh_images(c)

def purge_expired(now=None):
 """Remove expired article bodies from live storage; keep only deduplication IDs."""
 now=int(time.time() if now is None else now)
 cutoff=now-RETENTION_SECONDS
 with closing(crm_store.connect()) as c, c:
  c.execute('BEGIN IMMEDIATE')
  c.execute('INSERT OR IGNORE INTO news_retired_ids SELECT id FROM industry_news WHERE created<=?',(cutoff,))
  removed=c.execute('DELETE FROM industry_news WHERE created<=?',(cutoff,)).rowcount
  c.execute('DELETE FROM news_previews WHERE expires<=?',(now,))
 return removed

def start_retention_worker():
 """Run independently of requests and imports, including weekends."""
 def sweep():
  while True:
   try:purge_expired()
   except Exception:_cleanup_log.exception('Industry news retention sweep failed')
   time.sleep(60)
 threading.Thread(target=sweep,name='industry-news-retention',daemon=True).start()

def url(value):
 p=urlsplit(value or '')
 if p.scheme!='https' or not p.hostname or p.username or p.password or '\\' in value or any(ch.isspace() for ch in value):raise ValueError('В ссылках допускаются только полные HTTPS-адреса')
 return value

def text(node,limit=10000):
 s=node.get_text(' ',strip=True) if node else ''
 if len(s)>limit:raise ValueError('Слишком длинный текст новости')
 return s

def day(node):
 try:return date.fromisoformat(node['datetime']).isoformat()
 except (ValueError,TypeError,KeyError):raise ValueError('Укажите дату в теге time: ГГГГ-ММ-ДД')

def parse(raw,filename):
 if len(raw)>10_000_000:raise ValueError('Файл больше 10 МБ')
 if filename.lower().endswith('.zip'):
  try:
   with zipfile.ZipFile(io.BytesIO(raw)) as z:
    files=[f for f in z.infolist() if not f.is_dir()]
    if len(files)!=1:raise ValueError('В архиве должен быть один HTML-файл')
    f=files[0];p=PurePosixPath(f.filename)
    if p.is_absolute() or '..' in p.parts or stat.S_ISLNK(f.external_attr>>16) or f.flag_bits&1 or p.suffix.lower() not in ('.html','.htm') or f.file_size>MAX:raise ValueError('Некорректный HTML-файл в архиве')
    with z.open(f) as stream:html=stream.read(MAX+1)
  except (zipfile.BadZipFile,RuntimeError,NotImplementedError):raise ValueError('Не удалось прочитать ZIP-архив')
 elif filename.lower().endswith(('.html','.htm')):html=raw
 else:raise ValueError('Выберите ZIP-архив или HTML-файл')
 if len(html)>MAX:raise ValueError('HTML-файл больше 2 МБ')
 try:s=BeautifulSoup(html.decode('utf-8-sig'),'html.parser')
 except UnicodeDecodeError:raise ValueError('HTML-файл должен быть в кодировке UTF-8')
 main=s.find('main');header=main.find('header',recursive=False) if main else None
 if not header or not header.h1:raise ValueError('Не найден заголовок выпуска в main/header/h1')
 result={'title':text(header.h1,300),'date':day(header.find('time')),'summary':' '.join(text(p) for p in header.find_all('p') if not p.find('time')),'articles':[]}
 for article in main.find_all('article',recursive=False):
  title=text(article.h2,500);published=day(article.find('time'));paragraphs=[];sources=[];images=[]
  for p in article.find_all('p'):
   if p.find_parent('figure') or p.find('time'):continue
   if text(p).startswith('Источник:'):
    sources.extend({'label':text(a,300),'url':url(a.get('href',''))} for a in p.select('a[href]'))
   elif text(p):paragraphs.append(text(p))
  if not title or not paragraphs or not sources:raise ValueError('В каждой новости нужны заголовок, текст, дата и ссылка на источник')
  for figure in article.find_all('figure'):
   image=figure.find('img')
   if not image:continue
   caption=[]
   def walk(node):
    for child in node.children:
     if isinstance(child,NavigableString):caption.append({'text':str(child)})
     elif child.name=='a':caption.append({'text':text(child,500),'url':url(child.get('href',''))})
     else:walk(child)
   if figure.figcaption:walk(figure.figcaption)
   images.append({'url':url(image.get('src','')),'alt':image.get('alt','')[:500],'caption':caption})
  source=urlsplit(sources[0]['url']);query=urlencode([(k,v) for k,v in parse_qsl(source.query) if not k.startswith('utm_') and k not in ('erid','fbclid')]);identity=urlunsplit((source.scheme,source.netloc,source.path,query,''))
  result['articles'].append({'id':hashlib.sha256(identity.encode()).hexdigest()[:24],'title':title,'published':published,'paragraphs':paragraphs,'sources':sources,'images':images})
 if not 1<=len(result['articles'])<=200:raise ValueError('В выпуске должно быть от 1 до 200 новостей')
 if len({x['id'] for x in result['articles']})!=len(result['articles']):raise ValueError('В файле повторяются ссылки на одну новость')
 return result

def preview(raw,filename,actor):
 data=parse(raw,filename);digest=hashlib.sha256(raw).hexdigest();token=secrets.token_urlsafe(32)
 with crm_store.connect() as c:
  present={r[0] for r in c.execute('SELECT id FROM industry_news UNION ALL SELECT id FROM news_retired_ids')}
  c.execute('DELETE FROM news_previews WHERE expires<?',(int(time.time()),))
  c.execute('INSERT INTO news_previews VALUES(?,?,?,?,?,NULL)',(token,actor,int(time.time())+1800,digest,json.dumps({'filename':filename,'digest':data},ensure_ascii=False)))
 return {'token':token,'title':data['title'],'date':data['date'],'summary':data['summary'],'articles':[dict(a,exists=a['id'] in present) for a in data['articles']],'new':sum(a['id'] not in present for a in data['articles'])}

def apply(token,actor):
 with crm_store.connect() as c:
  c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT actor,expires,digest,data,result FROM news_previews WHERE token=?',(token,)).fetchone()
  if not row or row[0]!=actor:raise ValueError('Загрузите файл и проверьте его заново')
  if row[4]:return json.loads(row[4])
  if row[1]<time.time():raise ValueError('Срок проверки истёк. Загрузите файл ещё раз')
  data=json.loads(row[3]);added=0;created=int(time.time())
  for a in data['digest']['articles']:
   added+=c.execute('INSERT OR IGNORE INTO industry_news SELECT ?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM news_retired_ids WHERE id=?)',(a['id'],a['published'],json.dumps(a,ensure_ascii=False),created,a['id'])).rowcount
  result={'added':added,'skipped':len(data['digest']['articles'])-added}
  c.execute('INSERT OR IGNORE INTO news_imports VALUES(?,?,?,?,?)',(row[2],data['filename'],actor,int(time.time()),json.dumps(result)))
  c.execute('UPDATE news_previews SET result=? WHERE token=?',(json.dumps(result),token));admin_store.record_in(c,actor,'news_import','Новости отрасли','Загружен выпуск новостей',dict(result,filename=data['filename']))
 return result

def listing(page=1):
 with crm_store.connect() as c:
  rows=c.execute('SELECT data FROM industry_news WHERE created>? ORDER BY published DESC,created DESC,rowid DESC LIMIT 7 OFFSET ?',(int(time.time())-RETENTION_SECONDS,(page-1)*6)).fetchall()
 return {'articles':[json.loads(r[0]) for r in rows[:6]],'hasNext':len(rows)>6,'page':page}
