"""Owner-only desk: snapshot import, durable feedback, private read feed."""
import base64
import io
import os
import sys
import tempfile
from pathlib import Path
from openpyxl import Workbook

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def pack(sheet, headers, rows):
    book=Workbook(); ws=book.active;ws.title=sheet
    for _ in range(7):ws.append([''])
    ws.append(headers)
    for row in rows:ws.append(row)
    buf=io.BytesIO();book.save(buf);buf.seek(0)
    return buf

def auth(name):
    return {'Authorization':'Basic '+base64.b64encode((name+':test-desk-password').encode()).decode(),
            'X-Requested-With':'OSK-Map'}

with tempfile.TemporaryDirectory() as directory:
    os.environ.update(DATA_DIR=directory,APP_USER='owner',APP_PASSWORD='test-desk-password')
    import server,manager_desk
    c=server.app.test_client(); owner=auth('owner'); manager=auth('Менеджер')
    PAGE, API, SYNC=manager_desk.PAGE,manager_desk.API,manager_desk.SYNC
    assert c.get(PAGE).status_code==302
    assert c.get(API+'/snapshot').status_code==401
    assert c.get('/login',query_string={'next':PAGE}).get_data(as_text=True).find(PAGE)>=0
    assert c.post('/api/admin/accounts',headers=owner,json={'login':'Менеджер','role':'manager','password':'test-desk-password'}).status_code==201
    assert PAGE not in c.get('/',headers=manager).get_data(as_text=True)
    assert PAGE in c.get('/',headers=owner).get_data(as_text=True)
    assert c.get(PAGE,headers=owner).status_code==200
    assert c.get(PAGE,headers=manager).status_code==403
    assert c.get(API+'/snapshot',headers=manager).status_code==403
    assert c.get(API+'/comments',headers=manager).status_code==403
    assert c.post(API+'/comments',headers=manager,json={}).status_code==403
    assert c.post(API+'/comments/1/resolve',headers=manager,json={}).status_code==403
    assert c.post(API+'/import',headers=manager,data={}).status_code==403
    day='2026-12-14'
    plan=['ID компании в CRM','Компания','Ответственный','№','Блок','Задача на день','Комментарий руководителя']
    sample=[123,'Тестовая компания','Менеджер','1','Приоритет','Позвонить','Не обещать срок без сверки']
    def upload(kind='plan',day=day,headers=plan,rows=None,sheet='План',filename=None):
        data={'kind':kind,'day':day,'file':(pack(sheet,headers,rows if rows is not None else [sample]),
                                               filename or f'ОСК_{day}.xlsx')}
        return c.post(API+'/import',headers=owner,data=data)
    resp=upload(); assert resp.status_code==201,resp.get_data(as_text=True)
    snap=c.get(API+'/snapshot',headers=owner).json
    row=snap['rows'][0];target=row['target']
    assert row['detail']=='Позвонить' and 'note' not in row
    assert c.get(API+'/snapshot',headers=owner).headers['Cache-Control']=='private, no-store'
    assert c.get(API+'/comments',headers=owner).json['comments'][0]['body']==sample[-1]
    add={'target':target,'kind':'plan','day':day,'body':'Проверить поставщика'}
    assert c.post(API+'/comments',headers={'Authorization':owner['Authorization']},json=add).status_code==403
    note=c.post(API+'/comments',headers=owner,json=add)
    assert note.status_code==201,note.get_data(as_text=True)
    assert upload().status_code==201
    assert upload(rows=[[123,'Тестовая компания','Менеджер','1','Приоритет','Уточнить количество','']]).status_code==201
    assert c.get(API+'/snapshot',headers=owner).json['rows'][0]['target']==target
    notes=c.get(API+'/comments',headers=owner,query_string={'target':target}).json['comments']
    assert len(notes)==2 and notes[0]['body']=='Проверить поставщика'
    assert upload(rows=[sample,sample]).status_code==400
    assert upload(filename='2026-12-15.xlsx').status_code==400
    assert upload(rows=[sample[:5]+['=1+1','']]).status_code==400
    assert c.get(API+'/snapshot',headers=owner).json['rows'][0]['detail']=='Уточнить количество'
    analysis=['ID компании','Компания в CRM','Ответственный в Битрикс24','Приоритет','Следующий шаг']
    assert upload('analysis',day,analysis,[[123,'Тестовая компания','Менеджер','A','Позвонить']], 'Компании').status_code==201
    assert len(c.get(API+'/snapshot',headers=owner,query_string={'kind':'analysis'}).json['rows'])==1
    assert c.get(SYNC,headers=owner).status_code==401
    token='a'*52;os.environ['OSK_MANAGER_DESK_READ_TOKEN']=token
    sync={'Authorization':'Bearer '+token}
    inbox=c.get(SYNC,headers=sync)
    assert inbox.status_code==200 and len(inbox.json['comments'])==2
    assert inbox.headers['Cache-Control']=='private, no-store'
    assert c.get(API+'/snapshot',headers=sync).status_code==401
    assert c.post(API+'/comments',headers=sync,json=add).status_code==401
    assert c.post(SYNC,headers=sync,json=add).status_code in (401,405)
    ident=note.json['id']
    assert c.post(API+f'/comments/{ident}/resolve',headers=owner,json={}).status_code==200
    assert c.post(API+f'/comments/{ident}/resolve',headers=owner,json={}).status_code==200
    assert len(c.get(SYNC,headers=sync).json['comments'])==1
    assert len(c.get(API+'/comments',headers=owner,query_string={'mode':'all'}).json['comments'])==2
    print('PASS: owner-only routes and card, XLSX import, notes survive reimport, read-only scope and history')
    # A prospect without a CRM card can be assigned without inventing an ID.
    another_day='2026-12-15'
    prospect=[None,'Тестовый объект','Анна Первый','1','1. Приоритет','Посмотри ведомость','',
              '=HYPERLINK("https://www.b2b-center.ru/market/tender-123/","Открыть извещение")']
    named=[55,'Другая компания','Борис Второй','1','1. Приоритет','Проверь счёт','',None]
    book_cols=plan+['Карточка Битрикс24']
    assert upload(day=another_day,headers=book_cols,rows=[prospect,named]).status_code==201
    assert upload(day=another_day,headers=book_cols,rows=[prospect,prospect]).status_code==400
    assert upload(day=another_day,headers=book_cols,rows=[['outside',*prospect[1:]]]).status_code==400
    assert upload('analysis',day,analysis,[[None,'Тестовая компания','Менеджер','A','Позвонить']], 'Компании').status_code==400
    plan_query={'day':another_day,'manager':'Анна Первый'}
    path=API+'/plan.xlsx'
    assert c.get(path,headers=manager,query_string=plan_query).status_code==403
    assert c.get(path,query_string=plan_query).status_code==401
    exported=c.get(path,headers=owner,query_string=plan_query)
    assert exported.status_code==200 and exported.mimetype.endswith('spreadsheetml.sheet')
    assert exported.headers['Cache-Control']=='private, no-store'
    assert "filename*=UTF-8" in exported.headers['Content-Disposition']
    sheet=__import__('openpyxl').load_workbook(__import__('io').BytesIO(exported.data))['План']
    assert sheet['B2'].value=='Анна, план на 15.12.2026.'
    assert 'не отправляем' in sheet['B3'].value and 'фиксируем' in sheet['B4'].value
    assert sheet['E7'].value=='Посмотри ведомость' and sheet['G7'].hyperlink.target.endswith('tender-123/')
    assert sheet.max_row==7 and sheet.freeze_panes=='A7'
    assert c.get(path,headers=owner,query_string={**plan_query,'day':day}).status_code==404
    assert c.get(path,headers=owner,query_string={**plan_query,'manager':'Борис Второй'}).status_code==200
    print('PASS: manager-specific Excel plan download and unlinked prospects, owner only')
    # Report summaries stay separate from plan snapshots and comments.
    data={'day':'2026-01-05','source':'Отчёт 01','body':'Тест: сумма и следующий шаг.'}
    assert c.get(API+'/digests').status_code==401
    assert c.get(API+'/digests',headers=manager).status_code==403
    assert c.post(API+'/digests',headers=manager,json=data).status_code==403
    assert c.get(API+'/digests',headers=sync).status_code==401
    assert c.post(API+'/digests',headers=sync,json=data).status_code==401
    assert c.post(API+'/digests',headers={'Authorization':owner['Authorization']},json=data).status_code==403
    assert c.post(API+'/digests',headers=owner,json={**data,'day':'2026-02-31'}).status_code==400
    assert c.post(API+'/digests',headers=owner,json={**data,'body':'x'*8001}).status_code==400
    saved=c.post(API+'/digests',headers=owner,json=data)
    assert saved.status_code==200
    updated=c.post(API+'/digests',headers=owner,json={**data,'body':'Уточнённая сводка'})
    assert updated.json['id']==saved.json['id']
    assert c.post(API+'/digests',headers=owner,json={**data,'source':'Другой отчёт в тот же день'}).status_code==200
    for i in range(20):
        assert c.post(API+'/digests',headers=owner,json={**data,'source':f'Проверка {i}'}).status_code==200
    first=c.get(API+'/digests',headers=owner)
    assert first.headers['Cache-Control']=='private, no-store' and len(first.json['digests'])==20
    second=c.get(API+'/digests',headers=owner,query_string={'before':first.json['next_before']}).json
    assert len(second['digests'])==2 and second['next_before'] is None
    assert second['digests'][-1]['body']=='Уточнённая сводка'
    # A backdated report saved later must not displace a newer report on top.
    new=c.post(API+'/digests',headers=owner,json={**data,'day':'2026-02-02','source':'Новая дата'}).json
    old=c.post(API+'/digests',headers=owner,json={**data,'day':'2026-01-03','source':'Поздно внесённая старая дата'}).json
    middle=c.post(API+'/digests',headers=owner,json={**data,'day':'2026-01-09','source':'Средняя дата'}).json
    page=c.get(API+'/digests',headers=owner).json
    assert [r['id'] for r in page['digests'][:2]]==[new['id'],middle['id']]
    following=c.get(API+'/digests',headers=owner,query_string={'before':page['next_before']}).json
    ordered=page['digests']+following['digests']
    keys=[(r['day'],r['id']) for r in ordered]
    assert keys==sorted(keys,reverse=True) and len(keys)==len(set(keys))==25
    assert ordered[-1]['id']==old['id'] and following['next_before'] is None
    assert c.get(API+'/digests',headers=owner,query_string={'before':'99999'}).status_code==400
    assert len(c.get(API+'/snapshot',headers=owner,query_string={'day':day}).json['rows'])==1
    assert len(c.get(API+'/comments',headers=owner,query_string={'mode':'all'}).json['comments'])==2
    print('PASS: owner-only client digests, separate dated reports, idempotent updates and pagination')

    # The decision queue is visible to the owner, not to staff or delegated admins.
    decision_path=API+'/decisions'
    payload={'company':'Учебный клиент','manager':'Менеджер','due_day':'2026-12-18',
             'proposal':'1 200 м, 24,50 ₽/м с НДС',
             'crm_url':'https://optik-sk.bitrix24.ru/online/?IM_DIALOG=chat123'}
    assert c.post('/api/admin/accounts',headers=owner,json={'login':'delegate','role':'manager','password':'test-desk-password'}).status_code==201
    delegate=next(row for row in c.get('/api/admin/accounts',headers=owner).json if row['login']=='delegate')
    access={**delegate['permissions'],'administration':True}
    assert c.post('/api/admin/accounts/change',headers=owner,json={
        'login':'delegate','version':delegate['version'],'action':'permissions','permissions':access}).status_code==200
    assert c.get('/api/admin/overview',headers=auth('delegate')).status_code==200
    for headers, code in (({},401),(manager,403),(auth('delegate'),403),(sync,401)):
        assert c.get(decision_path,headers=headers).status_code==code
        assert c.post(decision_path,headers=headers,json=payload).status_code==code
        assert c.post(decision_path+'/1/resolve',headers=headers,json={'status':'approved'}).status_code==code
    assert c.post(decision_path,headers={'Authorization':owner['Authorization']},json=payload).status_code==403
    assert c.post(decision_path,headers={**owner,'Origin':'https://example.org'},json=payload).status_code==403
    for url in ('javascript:alert(1)','https://optik-sk.bitrix24.ru@example.org/online/',
                'https://optik-sk.bitrix24.ru/rest/123/private/', 'https://external.example/online/'):
        assert c.post(decision_path,headers=owner,json={**payload,'crm_url':url}).status_code==400
    assert c.post(decision_path,headers=owner,json={**payload,'due_day':'2026-02-31'}).status_code==400
    first=c.post(decision_path,headers=owner,json=payload)
    assert first.status_code==201
    second=c.post(decision_path,headers=owner,json={**payload,'due_day':'2026-12-16'}).json['id']
    queue=c.get(decision_path,headers=owner)
    assert queue.headers['Cache-Control']=='private, no-store'
    assert [row['id'] for row in queue.json['decisions']]==[second,first.json['id']]
    decision_path_item=decision_path+f'/{second}/resolve'
    assert c.post(decision_path_item,headers=owner,json={'status':'revise'}).status_code==400
    assert c.post(decision_path_item,headers=owner,json={'status':'revise','note':'Уточните доставку.'}).status_code==200
    assert c.post(decision_path_item,headers=owner,json={'status':'approved'}).status_code==409
    history=c.get(decision_path,headers=owner,query_string={'mode':'history'}).json['decisions']
    assert len(history)==1 and history[0]['note']=='Уточните доставку.'
    assert history[0]['decided_at'] and history[0]['decided_by']=='owner' and history[0]['status']=='revise'
    assert [row['id'] for row in c.get(decision_path,headers=owner).json['decisions']]==[first.json['id']]
    assert c.post(decision_path+f"/{first.json['id']}/resolve",headers=owner,json={'status':'approved'}).status_code==200
    assert len(c.get(decision_path,headers=owner).json['decisions'])==0
    assert len(c.get(decision_path,headers=owner,query_string={'mode':'history'}).json['decisions'])==2
    print('PASS: decision queue, role checks, CSRF, fixed CRM origin, dates, history and conflicting decisions')
