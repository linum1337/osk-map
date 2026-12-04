"""Hide forbidden navigation before first paint without removing scripted nodes."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
import section_access

IDS={'portal-rights':['exports'],'crm-bitrix-import':['administration'],'prices-tab':['warehouse','prices'],'prices-view':['warehouse','prices'],'download-prices':['warehouse','prices'],'download-stock':['warehouse','administration','exports'],'product-cable':['references','referenceCable'],'reference-cable':['references','referenceCable'],'product-hardware':['references','referenceHardware'],'reference-hardware':['references','referenceHardware'],'product-closures':['references','referenceClosures'],'reference-closures':['references','referenceClosures']}
STYLE='<style id="section-visibility-style">[hidden],[data-access-denied]{display:none!important}</style>'


def allowed_link(user,href,path,host):
    url=urlsplit(urljoin('https://'+host+path,href))
    if url.scheme not in ('http','https') or url.netloc!=host:return True
    if not section_access.allowed_path(user,url.path):return False
    p=section_access.canonical(url.path)
    if p=='/warehouse/api/prices.xlsx' and section_access.has(user,'prices'):return True
    return not (p.lower().endswith(('.csv','.xlsx','.xls','.zip')) and not section_access.has(user,'exports'))


def denied(tag,attrs,user,path,host):
    a=dict(attrs);required=IDS.get(a.get('id'),[])+(a.get('data-permission') or '').split()
    if 'data-hq' in a:required+=['requests']
    if 'price-column' in a.get('class','').split():required+=['prices']
    export='data-export' in a or 'download' in a or 'export' in a.get('class','').split() or a.get('id') in ('crm-export','crm-excel','hq-export')
    if export and a.get('id')!='download-prices':required+=['exports']
    if not all(section_access.has(user,key) for key in required):return True
    return tag=='a' and 'href' in a and not allowed_link(user,a['href'] or '',path,host)


def render(html,user,path,host):
    class Markup(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False);self.edits=[];self.offsets=[0]
            for line in html.splitlines(keepends=True):self.offsets.append(self.offsets[-1]+len(line))
        def handle_starttag(self,tag,attrs):
            if not denied(tag,attrs,user,path,host):return
            raw=self.get_starttag_text();line,column=self.getpos();pos=self.offsets[line-1]+column
            closing=2 if raw.endswith('/>') else 1
            extra=' data-access-denied="true"'+(' hidden' if 'hidden' not in dict(attrs) else '')
            self.edits.append((pos+len(raw)-closing,extra))
        handle_startendtag=handle_starttag
    parser=Markup();parser.feed(html)
    for pos,extra in reversed(parser.edits):html=html[:pos]+extra+html[pos:]
    scripts=STYLE+'<script src="/access.js"></script><script src="/section-visibility.js" defer></script>'
    html,count=re.subn(r'(<head\b[^>]*>)',lambda m:m[1]+scripts,html,count=1,flags=re.I)
    if not count:
        html,count=re.subn(r'(<html\b[^>]*>)',lambda m:m[1]+'<head>'+scripts+'</head>',html,count=1,flags=re.I)
        if not count:html=scripts+html
    return html
