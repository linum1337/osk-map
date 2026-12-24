"""Проверка распакованного архива и подготовка новой установки ОСК."""

from contextlib import closing
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import sys

FORMAT = "osk-portable-v2"
CRM_DB = "data/crm.sqlite3"
FEED_DB = "data/private-industry-humor/feed.sqlite3"
FEED_UPLOADS = "data/private-industry-humor/uploads/"
BAKERY_DB = "data/bakery/bakery.sqlite3"
REQUIRED_FILES = {
    "Dockerfile", "compose.restore.yaml", "Caddyfile", "requirements.txt",
    "server.py", "portable_restore.py", CRM_DB,
}
BAKERY_FILES = {
    "bakery/__init__.py", "bakery/gateway.py", "bakery/engine.py",
    "bakery/starter.json", "bakery/starter-v2.json", "bakery/public/index.html",
}
DOMAIN_NAME = re.compile(
    r"(?:(?!-)[a-zA-Z0-9-]{1,63}(?<!-)\.)+(?!-)[a-zA-Z0-9-]{1,63}(?<!-)"
)


def member(root, name):
    """Находим один обычный файл, не выходя из папки распакованной копии."""
    if not isinstance(name, str):
        raise ValueError("Некорректное имя файла.")
    key = PurePosixPath(name)
    if (
        key.is_absolute() or ".." in key.parts or not key.parts
        or key.as_posix() != name or "\\" in name
    ):
        raise ValueError("Небезопасный путь в архиве.")

    path = root
    for part in key.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Символьная ссылка в архиве: " + name)
    if not path.is_file():
        raise ValueError("Отсутствует файл: " + name)
    return path


def _check_file_hashes(root, files):
    for name, expected in files.items():
        path = member(root, name)
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if path.stat().st_size != expected["size"] or digest.hexdigest() != expected["sha256"]:
            raise ValueError("Контрольная сумма не совпала: " + name)


def _table_row_counts(db):
    tables = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )
    counts = {}
    for (name,) in tables:
        # Имена таблиц нельзя передать параметром SQLite: экранируем кавычки.
        quoted_name = '"' + name.replace('"', '""') + '"'
        counts[name] = db.execute(f"SELECT COUNT(*) FROM {quoted_name}").fetchone()[0]
    return counts


def _check_feed_media(db, files):
    for media, size in db.execute(
        "SELECT media, bytes FROM industry_humor WHERE media IS NOT NULL"
    ):
        entry = files.get(FEED_UPLOADS + media)
        if entry is None or entry["size"] != size:
            raise ValueError("Отсутствует вложение ленты.")


def _check_databases(root, files, databases):
    for name, expected in databases.items():
        path = member(root, name)
        # Снимки уже закрыты, WAL не нужен: проверка не меняет ни одного файла.
        uri = path.as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Нарушена целостность базы: " + name)
            if _table_row_counts(db) != expected:
                raise ValueError("Число записей не совпало: " + name)
            if name == FEED_DB:
                _check_feed_media(db, files)


def verify(root):
    """Проверяем состав, контрольные суммы и базы без запуска портала."""
    root = Path(root).resolve()
    manifest = json.loads(member(root, "BACKUP-MANIFEST.json").read_text(encoding="utf-8"))
    if manifest.get("format") != FORMAT:
        raise ValueError("Неизвестный формат дампа.")

    files = manifest["files"]
    databases = manifest["databases"]
    if not REQUIRED_FILES.issubset(files) or CRM_DB not in databases:
        raise ValueError("Не хватает файлов для восстановления.")
    if not set(databases).issubset(files):
        raise ValueError("Некорректный список баз.")

    _check_file_hashes(root, files)
    server_imports_bakery = "from bakery.gateway import" in member(root, "server.py").read_text(
        encoding="utf-8"
    )
    if server_imports_bakery and not BAKERY_FILES.issubset(files):
        raise ValueError("В этой копии нет файлов «Муки и магии», необходимых для запуска.")
    if server_imports_bakery and "from .editor_auth import" in member(root, "bakery/gateway.py").read_text(encoding="utf-8"):
        editor_files = {"bakery/editor_auth.py", "bakery/public/editor-login.html", "bakery/public/editor-account.html"}
        if not editor_files.issubset(files):
            raise ValueError("Нет компонентов редактора «Муки и магии».")
    if BAKERY_DB in files and BAKERY_DB not in databases:
        raise ValueError("База «Муки и магии» не включена в проверку баз.")

    _check_databases(root, files, databases)
    if not isinstance(manifest.get("adminLogin"), str) or not manifest["adminLogin"]:
        raise ValueError("Не указан владелец портала.")
    return manifest


def _validate_settings(domain, password):
    if not isinstance(domain, str) or len(domain) > 253 or not DOMAIN_NAME.fullmatch(domain):
        raise ValueError("Укажите домен без https://, порта, пути или пробелов.")
    if (
        not isinstance(password, str) or not 16 <= len(password) <= 128
        or any(ord(char) < 32 or ord(char) == 127 for char in password)
    ):
        raise ValueError("Новый пароль владельца должен содержать 16–128 символов.")


def _write_new_settings(settings):
    # Повторный запуск не должен заменить рабочий пароль или домен.
    if any(path.exists() or path.is_symlink() for path in settings):
        raise ValueError("Настройки уже существуют. Используйте отдельный чистый каталог восстановления.")
    created = []
    try:
        for path, body in settings.items():
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            fd = os.open(path, flags, 0o600)
            created.append(path)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(body)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def setup(root, domain, password):
    """Записываем новый домен и пароль владельца только в проверенную копию."""
    root = Path(root).resolve()
    manifest = verify(root)
    _validate_settings(domain, password)
    access = {"APP_USER": manifest["adminLogin"], "APP_PASSWORD": password}
    _write_new_settings({
        root / ".env": f"DOMAIN={domain}\n",
        root / "data/runtime-settings.json": json.dumps(access, ensure_ascii=False) + "\n",
    })


def cli():
    root = Path(__file__).resolve().parent
    if len(sys.argv) != 2 or sys.argv[1] not in ("verify", "setup"):
        raise SystemExit("Использование: python3 portable_restore.py verify | setup")
    try:
        if sys.argv[1] == "verify":
            manifest = verify(root)
            print("Дамп проверен:", len(manifest["files"]), "файлов,", len(manifest["databases"]), "баз.")
            return

        domain = input("Домен нового сервера: ").strip()
        password = getpass("Новый пароль владельца: ")
        if password != getpass("Повторите пароль владельца: "):
            raise ValueError("Пароли не совпадают.")
        setup(root, domain, password)
        print("Настройки созданы. Запустите: docker compose -f compose.restore.yaml up -d --build")
    except (ValueError, OSError, KeyError, sqlite3.Error) as error:
        raise SystemExit("Восстановление остановлено: " + str(error)) from None


if __name__ == "__main__":
    cli()
