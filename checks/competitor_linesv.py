import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import competitor_catalog as c
from competitor_sources_extended import listing,scope_allowed
s=c.BY_SOURCE['linesv'];assert len(s['seeds'])==29
assert scope_allowed(s,'https://linesv.ru/mufty') and scope_allowed(s,'https://linesv.ru/v-grunt')
html='<h1>Муфты</h1><div id=block-system-main><div class=views-row><div class="views-field views-field-title"><span class=field-content><a href="/mufta-real">Муфта HTSC-502</a></span></div><p>Техническая справка: 96 волокон, расстояние 500 м, условный пример 999 руб.</p></div></div><aside class=related><div class=views-row><div class=views-field-title><a href="/other">Чужая муфта</a></div><meta itemprop=price content=99999></div></aside>'
ps,links=listing(s,'https://linesv.ru/mufty',html);assert len(ps)==1 and ps[0]['name']=='Муфта HTSC-502' and not ps[0]['prices'] and not ps[0]['availability']
assert c.canonical(s,'https://linesv.ru/mufty?page=1')=='https://linesv.ru/mufty?page=1'
try:listing(s,s['seeds'][0],'<title>Loading...</title><p>JavaScript отключен в вашем браузере</p>')
except PermissionError:pass
else:raise AssertionError('Blocked request is not an empty successful catalogue')
print('PASS Linesv: observed category routes and Drupal cards, unrelated numbers/widgets excluded, unknown prices/stock retained, zero-based paging and blocked status')
