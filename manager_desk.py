"""Owner-only sales desk. Workbook snapshots and feedback are stored separately."""
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from flask import abort, g, jsonify, render_template, request, send_file
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException

import crm_store
import activity_store

PAGE = '/admin/manager-desk/'
API = '/api/admin/manager-desk'
SYNC = '/api/manager-desk-sync/comments'
MAX_FILE = 8_000_000
MAX_EXPANDED = 40_000_000
MAX_ROWS = 5_000
FIELDS = {
    'plan': ('План', {
        'crm': 'ID компании в CRM', 'company': 'Компания', 'manager': 'Ответственный',
        'rank': '№', 'priority': 'Блок', 'detail': 'Задача на день', 'next': 'Следующий шаг',
        'expected': 'Ожидаемый результат', 'status': 'Статус', 'result': 'Итог / договорённость',
        'channel': 'Канал', 'next_day': 'Дата следующего шага', 'note': 'Комментарий руководителя',
    }, {'crm', 'company', 'manager', 'rank', 'detail'}),
    'analysis': ('Компании', {
        'crm': 'ID компании', 'company': 'Компания в CRM', 'manager': 'Ответственный в Битрикс24',
        'priority': 'Приоритет', 'detail': 'Профиль и проверка', 'next': 'Следующий шаг',
        'region': 'Город / регион', 'basis': 'Основание', 'offer': 'Что может предложить ОСК',
        'latest': 'Вывод из ежедневных отчётов',
    }, {'crm', 'company', 'manager', 'priority', 'next'}),
}
DATE_RE = re.compile(r'(?<![0-9])([0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9])')
DECISION_RESULTS = ('approved', 'revise', 'declined')
DECISION_PAGE_SIZE = 30
TOKEN_RE = re.compile(r'[A-Za-z0-9_-]{43,128}', re.ASCII)


def init():
    with closing(crm_store.connect()) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS manager_desk_snapshot(
            kind TEXT NOT NULL, day TEXT NOT NULL, rows_json TEXT NOT NULL,
            saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(kind, day)
        );
        CREATE TABLE IF NOT EXISTS manager_desk_comment(
            id INTEGER PRIMARY KEY, target TEXT NOT NULL, kind TEXT NOT NULL,
            day TEXT NOT NULL, crm TEXT NOT NULL, company TEXT NOT NULL,
            manager TEXT NOT NULL, task TEXT NOT NULL, body TEXT NOT NULL,
            author TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            resolved_at TEXT, import_key TEXT UNIQUE
        );
        CREATE INDEX IF NOT EXISTS manager_desk_comment_target ON manager_desk_comment(target, id);
        CREATE TABLE IF NOT EXISTS manager_desk_digest(
            id INTEGER PRIMARY KEY,
            day TEXT NOT NULL, source TEXT NOT NULL, source_key TEXT NOT NULL,
            body TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(day, source_key)
        );
        CREATE INDEX IF NOT EXISTS manager_desk_digest_day ON manager_desk_digest(day DESC,id DESC);
        CREATE TABLE IF NOT EXISTS manager_desk_decision(
            id INTEGER PRIMARY KEY, company TEXT NOT NULL, manager TEXT NOT NULL,
            due_day TEXT NOT NULL, proposal TEXT NOT NULL, crm_url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','approved','revise','declined')),
            note TEXT NOT NULL DEFAULT '', decided_by TEXT, decided_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS manager_desk_decision_status
            ON manager_desk_decision(status, due_day, id);
        """)


def _day(value):
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise ValueError('Укажите дату в формате ГГГГ-ММ-ДД.')
    return date.fromisoformat(value).isoformat()


def _cell(value):
    return str(value).strip() if value is not None else ''


def _target(day, kind, row):
    # A plan has at most one row for each company and owner on a given day.
    # An analytical note remains linked to its company across dated snapshots.
    identity = row['crm'] or ['unlinked', ' '.join(row['company'].casefold().split())]
    return json.dumps([kind, day if kind == 'plan' else '', identity,
                       row['manager'].casefold() if kind == 'plan' else ''],
                      ensure_ascii=False, separators=(',', ':'))


def _read_xlsx_upload(day, file):
    """Проверяем имя и размер книги до того, как открывать её листы."""
    name = Path(file.filename or '').name
    if not name.lower().endswith('.xlsx') or DATE_RE.findall(name) != [day]:
        raise ValueError('Выберите Excel с датой выбранного выпуска в названии.')
    raw = file.stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError('Файл больше 8 МБ.')
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if (
            len(entries) > 400
            or sum(entry.file_size for entry in entries) > MAX_EXPANDED
            or any(entry.flag_bits & 1 for entry in entries)
            or any('vbaproject' in entry.filename.lower() for entry in entries)
        ):
            raise ValueError('Файл слишком большой после распаковки или содержит неподдерживаемые данные.')
    return raw


def _find_upload_columns(kind, title, mapping, required, rows):
    """Находим шапку и оставляем итератор на первой строке данных."""
    for _, line in zip(range(15), rows):
        headers = [_cell(cell.value) for cell in line]
        positions = {}
        repeated = set()
        for index, label in enumerate(headers):
            if label in positions:
                repeated.add(label)
            else:
                positions[label] = index

        columns = {key: positions[label] for key, label in mapping.items() if label in positions}
        if not required <= columns.keys():
            continue
        if repeated.intersection(mapping[key] for key in columns):
            raise ValueError('В заголовке повторяются названия колонок.')
        link = 'Карточка Битрикс24'
        link_column = positions.get(link) if kind == 'plan' and link not in repeated else None
        return columns, link_column

    raise ValueError(f'На листе «{title}» не найдены обязательные колонки.')


def _check_import_fields(kind, line, columns, values):
    if any(line[index].data_type == 'f' for index in columns.values()):
        raise ValueError('Поля импорта должны содержать значения, а не формулы.')
    if any(len(value) > 8000 for value in values.values()):
        raise ValueError('Одно из текстовых полей длиннее 8000 символов.')

    crm = values['crm']
    needs_crm_id = kind == 'analysis' or bool(crm)
    if not values['company'] or (needs_crm_id and not re.fullmatch(r'[1-9][0-9]{0,15}', crm)):
        raise ValueError('Укажите название компании и корректный ID CRM, если он необходим.')
    if kind == 'plan':
        if not all(values[key] for key in ('manager', 'detail', 'rank')):
            raise ValueError('В строке плана нет ответственного, номера или задачи.')
        if len(values['company']) > 280 or len(values['manager']) > 140:
            raise ValueError('Слишком длинное название компании или имя ответственного.')


def _tender_link(cell):
    # Extract the literal address of a public tender without evaluating Excel.
    source = re.fullmatch(
        r'(?:=HYPERLINK\(")?(https://www\.b2b-center\.ru/[A-Za-z0-9_./%-]+)(?:","[^"\r\n]*"\))?',
        _cell(cell.value),
        flags=re.IGNORECASE,
    )
    return source[1] if source and len(source[1]) <= 1000 else None


def _collect_upload_rows(kind, day, lines, columns, link_column):
    result, targets = [], set()
    for line in lines:
        values = {key: _cell(line[index].value) for key, index in columns.items()}
        if not any(values.values()):
            continue
        if len(result) >= MAX_ROWS:
            raise ValueError('В книге больше 5000 строк.')
        _check_import_fields(kind, line, columns, values)
        if kind == 'plan' and not values['crm'] and link_column is not None:
            link = _tender_link(line[link_column])
            if link:
                values['source_url'] = link
        target = _target(day, kind, values)
        if target in targets:
            raise ValueError('В файле повторяется компания для одного ответственного.')
        targets.add(target)
        values['target'] = target
        result.append(values)

    if not result:
        raise ValueError('В файле нет строк для импорта.')
    return result


def parse_upload(kind, day, file):
    """Читаем отдельную проекцию для импорта. Рабочую базу здесь не меняем."""
    title, mapping, required = FIELDS[kind]
    raw = _read_xlsx_upload(day, file)
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)

    with closing(workbook):
        if title not in workbook.sheetnames:
            raise ValueError(f'В книге нет листа «{title}».')
        sheet = workbook[title]
        if sheet.max_row and sheet.max_row > MAX_ROWS + 15:
            raise ValueError('В книге больше 5000 строк.')
        rows = sheet.iter_rows(
            max_col=64, max_row=min(sheet.max_row or MAX_ROWS + 16, MAX_ROWS + 16)
        )
        columns, link_column = _find_upload_columns(kind, title, mapping, required, rows)
        return _collect_upload_rows(kind, day, rows, columns, link_column)


PLAN_HEADERS = ('№', 'Блок', 'Компания', 'Что сделать', 'Результат', 'Ссылка', 'Итог / следующий шаг')
PLAN_COLUMN_WIDTHS = (2, 6, 16, 29, 55, 43, 14, 37)
PLAN_HEADER_ROW = 6


def _format_plan_title(sheet, manager, day):
    shown_date = date.fromisoformat(day).strftime('%d.%m.%Y')
    for row_number, text in (
        (2, f'{manager.split()[0]}, план на {shown_date}.'),
        (3, 'Цены и условия поставки: сначала согласование со мной. Без моего одобрения КП клиенту не отправляем.'),
        (4, 'Сначала приоритеты. Итог, следующий шаг и дату фиксируем в Битрикс24.'),
    ):
        is_title = row_number == 2
        sheet.merge_cells(start_row=row_number, start_column=2, end_row=row_number, end_column=8)
        cell = sheet.cell(row_number, 2, text)
        cell.alignment = Alignment(vertical='center', wrap_text=True)
        cell.font = Font(name='Helvetica Neue', size=14 if is_title else 10,
                         color='FFFFFF' if is_title else '123049', bold=is_title)
        if is_title:
            cell.fill = PatternFill('solid', fgColor='123049')
        sheet.row_dimensions[row_number].height = 30 if is_title else 22


def _format_plan_header(sheet):
    font = Font(name='Helvetica Neue', size=10, color='123049', bold=True)
    fill = PatternFill('solid', fgColor='DCE9F3')
    for column, header in enumerate(PLAN_HEADERS, 2):
        cell = sheet.cell(PLAN_HEADER_ROW, column, header)
        cell.fill = fill
        cell.font = font
    sheet.row_dimensions[PLAN_HEADER_ROW].height = 23


def _plan_row_values(index, row):
    url = (f"https://optik-sk.bitrix24.ru/crm/company/details/{row['crm']}/"
           if row['crm'] else row.get('source_url'))
    block = row.get('priority') or ''
    if block.startswith(('1.', '2.')):
        block = 'Приоритет' if block.startswith('1.') else 'Дальше'
    return (
        (index, block, row['company'], row['detail'], row.get('expected'),
         'Открыть' if url else None, None),
        url,
    )


def _write_plan_rows(sheet, rows):
    # Reuse the same styles for the entire sheet instead of allocating them per cell.
    body_font = Font(name='Helvetica Neue', size=10, color='123049')
    link_font = Font(name='Helvetica Neue', size=10, color='14589D', underline='single')
    alignment = Alignment(vertical='center', wrap_text=True)
    feedback_fill = PatternFill('solid', fgColor='FFF5D5')
    striped_fill = PatternFill('solid', fgColor='F0F5F9')
    for index, row in enumerate(rows, 1):
        row_number = PLAN_HEADER_ROW + index
        values, url = _plan_row_values(index, row)
        for column, value in enumerate(values, 2):
            cell = sheet.cell(row_number, column, value)
            if isinstance(value, str):
                cell.data_type = 's'  # Imported text must never become an Excel formula.
            cell.font = body_font
            cell.alignment = alignment
            if column == 8:
                cell.fill = feedback_fill
            elif row_number % 2 == 0:
                cell.fill = striped_fill
        if url:
            link_cell = sheet.cell(row_number, 7)
            link_cell.hyperlink = url
            link_cell.font = link_font
        sheet.row_dimensions[row_number].height = 84


def _plan_workbook(day, manager, rows):
    """Build the owner's download without including hidden data or other managers."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'План'
    sheet.sheet_view.showGridLines = False
    _format_plan_title(sheet, manager, day)
    _format_plan_header(sheet)
    _write_plan_rows(sheet, rows)
    for column, width in zip('ABCDEFGH', PLAN_COLUMN_WIDTHS):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = f'A{PLAN_HEADER_ROW + 1}'
    sheet.auto_filter.ref = f'B{PLAN_HEADER_ROW}:H{PLAN_HEADER_ROW + len(rows)}'
    stream = io.BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream


def _owner(username):
    if (getattr(g, 'user', {}) or {}).get('role') != 'admin' or g.user['login'] != username:
        abort(403)


def _note(db, row, kind, day, body, actor, import_key=None):
    return db.execute(
        'INSERT OR IGNORE INTO manager_desk_comment'
        '(target,kind,day,crm,company,manager,task,body,author,import_key) VALUES(?,?,?,?,?,?,?,?,?,?)',
        (row['target'], kind, day, row['crm'], row['company'], row['manager'],
         row['detail'] if kind == 'plan' else '', body, actor, import_key)
    ).lastrowid


def _comments(db, *, after=0, limit=200, target=None, pending=False):
    db.row_factory = sqlite3.Row
    if target is not None:
        return [dict(row) for row in db.execute(
            'SELECT * FROM manager_desk_comment WHERE target=? ORDER BY id DESC LIMIT ?', (target,limit))]
    return [dict(row) for row in db.execute(
        'SELECT id,kind,day,crm,company,manager,task,body,author,created_at,resolved_at,target '
        'FROM manager_desk_comment WHERE id>? ' + ('AND resolved_at IS NULL ' if pending else '') +
        'ORDER BY id LIMIT ?', (after, limit))]


def sync_authorized(header):
    secret = os.environ.get('OSK_MANAGER_DESK_READ_TOKEN', '')
    supplied = header.removeprefix('Bearer ') if header.startswith('Bearer ') else ''
    return bool(TOKEN_RE.fullmatch(secret) and TOKEN_RE.fullmatch(supplied)
                and hmac.compare_digest(secret, supplied))


def _decision_text(obj, key, limit, required=True):
    value = obj.get(key, '')
    if not isinstance(value, str) or '\x00' in value:
        raise ValueError('Проверьте заполнение полей.')
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise ValueError('Проверьте заполнение полей.')
    return value


def _decision_fields(obj):
    company = _decision_text(obj, 'company', 200)
    manager = _decision_text(obj, 'manager', 140)
    due = _day(obj.get('due_day'))
    proposal = _decision_text(obj, 'proposal', 4000)
    url = _decision_text(obj, 'crm_url', 800, required=False)
    if url:
        try:
            # Only regular links to the company portal; never store REST webhook URLs.
            parsed = urlsplit(url)
            allowed_path = re.fullmatch(
                r'/(?:crm/(?:company|deal|lead|contact)/details/[1-9][0-9]*/?|'
                r'company/personal/user/[1-9][0-9]*/tasks/task/view/[1-9][0-9]*/?|'
                r'workgroups/group/[1-9][0-9]*/tasks/task/view/[1-9][0-9]*/?|online/?)',
                parsed.path,
            )
            if (parsed.scheme != 'https' or parsed.netloc.lower() != 'optik-sk.bitrix24.ru'
                    or not allowed_path or any(ch.isspace() or ord(ch) < 32 or ch == chr(92) for ch in url)):
                raise ValueError
        except ValueError:
            raise ValueError('Вставьте обычную ссылку на карточку, задачу или чат в Битрикс24 ОСК.') from None
    return company, manager, due, proposal, url


def register(app, username):
    @app.get(PAGE)
    def manager_desk_page():
        _owner(username)
        return render_template('manager_desk.html')

    @app.get(API + '/sales-news')
    def manager_desk_sales_news():
        _owner(username)
        try:
            day = _day(request.args.get('day', activity_store.sales_day().isoformat()))
            return jsonify(activity_store.sales_report(day))
        except (ValueError, OverflowError):
            return jsonify(error='Проверьте дату.'), 400

    @app.get(API + '/sales-news.xlsx')
    def manager_desk_sales_news_export():
        _owner(username)
        try:
            day = _day(request.args.get('day', activity_store.sales_day().isoformat()))
            report = activity_store.sales_report(day)
        except (ValueError, OverflowError):
            return jsonify(error='Проверьте дату.'), 400
        wb = Workbook()
        ws = wb.active
        ws.title = 'Открытия новостей'
        ws.append(['Новости для продаж', day, 'МСК'])
        ws.append(['Первое открытие полной новости, не подтверждение прочтения.'])
        ws.append(['Учёт начат', activity_store.dt.datetime.fromtimestamp(report['startedAt']/1000, activity_store.MSK).strftime('%d.%m.%Y %H:%M')])
        if not report['available']:
            ws.append(['Нет данных за указанную дату (до начала учёта или по истечении срока хранения).'])
        elif report['partial']:
            ws.append(['Данные неполного дня: учёт начался в этот день.'])
        ws.append(['Менеджер', 'Уникальных материалов', 'Первое открытие (МСК)', 'Название новости'])
        header = ws.max_row
        for cell in ws[header]:
            cell.font=Font(bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='14589D')
        for manager in report['managers']:
            for article in manager['articles'] or [None]:
                stamp=activity_store.dt.datetime.fromtimestamp(article['openedAt']/1000, activity_store.MSK).strftime('%d.%m.%Y %H:%M') if article else ''
                ws.append([manager['actor'],manager['unique'],stamp,article['title'] if article else 'Нет зарегистрированных открытий'])
                # Literal strings even if a title or display name starts with an Excel formula.
                for cell in [ws.cell(ws.max_row,1),ws.cell(ws.max_row,4)]:cell.data_type='s'
        for column,width in {'A':32,'B':24,'C':26,'D':100}.items():ws.column_dimensions[column].width=width
        for row in ws.iter_rows(min_row=header+1):
            for cell in row:cell.alignment=Alignment(wrap_text=True,vertical='top')
        ws.freeze_panes=f'A{header+1}'
        stream=io.BytesIO()
        wb.save(stream); stream.seek(0)
        return send_file(stream,as_attachment=True,download_name=f'ОСК_Открытия_новостей_{day}.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.get(API + '/decisions')
    def manager_desk_decisions():
        _owner(username)
        mode = request.args.get('mode', 'pending')
        raw_page = request.args.get('page', '1')
        if mode not in ('pending', 'history') or not re.fullmatch(r'[1-9][0-9]{0,5}', raw_page):
            return jsonify(error='Некорректная страница.'), 400
        # The earliest due requests lead the queue. Closed requests stay in history.
        condition, order = {
            'pending': ("status='pending'", 'due_day ASC,id ASC'),
            'history': ("status!='pending'", 'decided_at DESC,id DESC'),
        }[mode]
        with closing(crm_store.connect()) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute(
                f'SELECT * FROM manager_desk_decision WHERE {condition} ORDER BY {order} LIMIT ? OFFSET ?',
                (DECISION_PAGE_SIZE + 1, (int(raw_page) - 1) * DECISION_PAGE_SIZE))]
        return jsonify(decisions=rows[:DECISION_PAGE_SIZE], has_more=len(rows) > DECISION_PAGE_SIZE)

    @app.post(API + '/decisions')
    def manager_desk_add_decision():
        _owner(username)
        obj = request.get_json(silent=True)
        if not isinstance(obj, dict):
            return jsonify(error='Проверьте заполнение полей.'), 400
        try:
            fields = _decision_fields(obj)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with closing(crm_store.connect()) as db, db:
            ident = db.execute(
                'INSERT INTO manager_desk_decision(company,manager,due_day,proposal,crm_url) VALUES(?,?,?,?,?)',
                fields).lastrowid
        return jsonify(id=ident), 201

    @app.post(API + '/decisions/<int:ident>/resolve')
    def manager_desk_resolve_decision(ident):
        _owner(username)
        if not 0 < ident < 2**63:
            return jsonify(error='Запрос не найден.'), 404
        obj = request.get_json(silent=True)
        if not isinstance(obj, dict) or obj.get('status') not in DECISION_RESULTS:
            return jsonify(error='Выберите решение.'), 400
        try:
            note = _decision_text(obj, 'note', 2000, required=obj['status'] != 'approved')
        except ValueError:
            return jsonify(error='Укажите комментарий (до 2000 символов).'), 400
        with closing(crm_store.connect()) as db, db:
            result = db.execute(
                "UPDATE manager_desk_decision SET status=?,note=?,decided_by=?,decided_at=CURRENT_TIMESTAMP "
                "WHERE id=? AND status='pending'", (obj['status'], note, g.user['login'], ident))
            if not result.rowcount:
                present = db.execute('SELECT 1 FROM manager_desk_decision WHERE id=?', (ident,)).fetchone()
                if not present:
                    return jsonify(error='Запрос не найден.'), 404
                return jsonify(error='Решение уже сохранено. Откройте историю.'), 409
        return jsonify(id=ident)

    @app.get(API + '/digests')
    def manager_desk_digests():
        _owner(username)
        raw_before = request.args.get('before','')
        if raw_before and not re.fullmatch(r'[1-9][0-9]{0,14}',raw_before):
            return jsonify(error='Некорректная страница.'),400
        with closing(crm_store.connect()) as db:
            db.row_factory = sqlite3.Row
            sql = 'SELECT id,day,source,body FROM manager_desk_digest'
            params = ()
            if raw_before:
                cursor = db.execute('SELECT day,id FROM manager_desk_digest WHERE id=?',
                                    (int(raw_before),)).fetchone()
                if cursor is None:
                    return jsonify(error='Эта страница недоступна. Откройте сводки заново.'), 400
                # Continue after the last visible date and break same-day ties by ID.
                sql += ' WHERE (day,id) < (?,?)'
                params = (cursor['day'], cursor['id'])
            rows = [dict(x) for x in db.execute(sql + ' ORDER BY day DESC,id DESC LIMIT 21', params)]
        return jsonify(digests=rows[:20], next_before=rows[19]['id'] if len(rows)>20 else None)

    @app.post(API + '/digests')
    def manager_desk_save_digest():
        _owner(username)
        obj = request.get_json(silent=True)
        if not isinstance(obj,dict): return jsonify(error='Заполните поля сводки.'),400
        source, body = (obj.get(key) for key in ('source','body'))
        if not all(isinstance(value,str) for value in (source,body)):
            return jsonify(error='Заполните поля сводки.'),400
        source = ' '.join(source.split())
        body = body.replace('\r\n','\n').replace('\r','\n').strip()
        try:
            day = _day(obj.get('day'))
        except ValueError:
            return jsonify(error='Укажите дату отчёта.'),400
        if not 1<=len(source)<=220 or not 1<=len(body)<=8000 or '\x00' in body+source:
            return jsonify(error='Проверьте название отчёта и текст сводки.'),400
        # Same dated report can be corrected; resubmitting unchanged text is a no-op.
        key = source.casefold()
        with closing(crm_store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute(
                'INSERT INTO manager_desk_digest (day,source,source_key,body) VALUES(?,?,?,?) '
                'ON CONFLICT(day,source_key) DO UPDATE SET source=excluded.source,body=excluded.body,'
                'updated_at=CURRENT_TIMESTAMP WHERE manager_desk_digest.body!=excluded.body '
                'OR manager_desk_digest.source!=excluded.source',(day,source,key,body))
            row = db.execute('SELECT id FROM manager_desk_digest WHERE day=? AND source_key=?',
                             (day,key)).fetchone()
        return jsonify(id=row[0],day=day),200

    @app.get(API + '/snapshot')
    def manager_desk_snapshot():
        _owner(username)
        kind = request.args.get('kind', 'plan')
        day = request.args.get('day', '')
        try:
            if kind not in FIELDS: raise ValueError('Неизвестный вид отчёта.')
            if day: _day(day)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with closing(crm_store.connect()) as db:
            days = [row[0] for row in db.execute(
                'SELECT day FROM manager_desk_snapshot WHERE kind=? ORDER BY day DESC', (kind,))]
            chosen = day if day in days else (days[0] if not day and days else '')
            row = db.execute(
                'SELECT rows_json,saved_at FROM manager_desk_snapshot WHERE kind=? AND day=?',
                (kind, chosen)).fetchone()
        return jsonify(days=days,day=chosen,rows=json.loads(row[0]) if row else [],
                       saved_at=row[1] if row else None)

    @app.get(API + '/plan.xlsx')
    def manager_desk_plan_workbook():
        _owner(username)
        manager = request.args.get('manager', '').strip()
        try:
            day = _day(request.args.get('day', ''))
            if not manager or len(manager) > 140:
                raise ValueError('Выберите ответственного.')
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with closing(crm_store.connect()) as db:
            snapshot = db.execute(
                "SELECT rows_json FROM manager_desk_snapshot WHERE kind='plan' AND day=?",
                (day,)).fetchone()
        rows = [r for r in json.loads(snapshot[0]) if r['manager'] == manager] if snapshot else []
        if not rows:
            return jsonify(error='План для этого менеджера за выбранную дату не найден.'), 404
        safe = re.sub(r'[^\w-]+', '_', manager).strip('_') or 'менеджер'
        response = send_file(_plan_workbook(day, manager, rows),
                             mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                             as_attachment=True, download_name=f'ОСК_План_{safe}_{day}.xlsx')
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.post(API + '/import')
    def manager_desk_import():
        _owner(username)
        kind = request.form.get('kind', '')
        file = request.files.get('file')
        try:
            day = _day(request.form.get('day'))
            if kind not in FIELDS or file is None: raise ValueError('Выберите вид отчёта и файл Excel.')
            rows = parse_upload(kind, day, file)
            with closing(crm_store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                for row in rows:
                    body = row.pop('note', '')
                    if body:
                        key = hashlib.sha256(json.dumps([row['target'],body],ensure_ascii=False).encode()).hexdigest()
                        _note(db,row,kind,day,body,'Из Excel',key)
                db.execute(
                    'INSERT INTO manager_desk_snapshot(kind,day,rows_json) VALUES(?,?,?) '
                    'ON CONFLICT(kind,day) DO UPDATE SET rows_json=excluded.rows_json,saved_at=CURRENT_TIMESTAMP',
                    (kind,day,json.dumps(rows,ensure_ascii=False,separators=(',',':'))))
        except (ValueError, BadZipFile, InvalidFileException, DefusedXmlException,
                KeyError, OSError, TypeError, SyntaxError) as exc:
            # Do not expose parser errors or archive internals.
            msg = str(exc) if type(exc) is ValueError and re.search('[А-Яа-я]',str(exc)) else 'Не удалось прочитать файл Excel.'
            return jsonify(error=msg),400
        return jsonify(ok=True,count=len(rows),day=day),201

    @app.get(API + '/comments')
    def manager_desk_list_comments():
        _owner(username)
        target = request.args.get('target')
        mode = request.args.get('mode', 'pending')
        raw_after = request.args.get('after', '0')
        if not re.fullmatch(r'[0-9]{1,15}', raw_after) or (target is not None and len(target)>512):
            return jsonify(error='Некорректный фильтр.'),400
        with closing(crm_store.connect()) as db:
            rows = _comments(db, after=int(raw_after), limit=201, target=target, pending=mode=='pending')
        return jsonify(comments=rows[:200], has_more=len(rows)>200)

    @app.post(API + '/comments')
    def manager_desk_add_comment():
        _owner(username)
        obj = request.get_json(silent=True) or {}
        if not isinstance(obj, dict): return jsonify(error='Некорректный запрос.'),400
        kind, day, target, body = (obj.get(k) for k in ('kind','day','target','body'))
        if (not all(isinstance(s,str) for s in (kind,day,target,body))
                or kind not in FIELDS or not 1<=len(body.strip())<=4000 or len(target)>512):
            return jsonify(error='Введите комментарий до 4000 символов.'),400
        with closing(crm_store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            found=db.execute('SELECT rows_json FROM manager_desk_snapshot WHERE kind=? AND day=?',(kind,day)).fetchone()
            match=next((r for r in json.loads(found[0]) if r['target']==target),None) if found else None
            if not match: return jsonify(error='Строка не найдена в этом выпуске.'),404
            note_id=_note(db,match,kind,day,body.strip(),g.user['login'])
        return jsonify(id=note_id),201

    @app.post(API + '/comments/<int:note_id>/resolve')
    def manager_desk_resolve(note_id):
        _owner(username)
        with closing(crm_store.connect()) as db, db:
            result = db.execute('UPDATE manager_desk_comment SET resolved_at=COALESCE(resolved_at,CURRENT_TIMESTAMP) '
                                'WHERE id=? AND id<9007199254740991',(min(note_id,9007199254740991),))
        return (jsonify(ok=True) if result.rowcount else (jsonify(error='Комментарий не найден.'),404))

    @app.get(SYNC)
    def manager_desk_sync():
        # This token grants only read access to outstanding comments, never to the cabinet or mutations.
        if not sync_authorized(request.headers.get('Authorization','')): abort(401)
        after = request.args.get('after','0')
        if not re.fullmatch(r'[0-9]{1,15}',after):return jsonify(error='Invalid cursor'),400
        with closing(crm_store.connect()) as db:
            comments=_comments(db,after=int(after),limit=201,pending=True)
        return jsonify(comments=comments[:200], next_after=comments[199]['id'] if len(comments)>200 else None)
