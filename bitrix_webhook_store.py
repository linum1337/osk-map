"""Private server-only integration settings, outside SQLite and backup allowlists."""
import os
import stat
import tempfile
from pathlib import Path

class StoreError(Exception):
    pass

def path():
    # DATA_DIR is the persistent mounted data directory, not an app/static/module path.
    return Path(os.environ.get("DATA_DIR",str(Path(__file__).resolve().parent/"data"))).resolve()/".private-integrations"/"bitrix-lookup-webhook"

def _directory(create=False):
    parent=path().parent
    if create:
        try:parent.mkdir(mode=0o700)
        except FileExistsError:pass
        except OSError:raise StoreError("settings_storage") from None
    try:s=parent.lstat()
    except FileNotFoundError:return None
    except OSError:raise StoreError("settings_storage") from None
    if not stat.S_ISDIR(s.st_mode) or stat.S_IMODE(s.st_mode)!=0o700 or s.st_uid!=os.geteuid():
        raise StoreError("settings_storage")
    return parent

def read():
    """Return None only if no managed setting exists. Unsafe files fail closed."""
    parent=_directory()
    if parent is None:return None
    try:fd=os.open(path(),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:return None
    except OSError:raise StoreError("settings_storage") from None
    try:
        s=os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode)!=0o600 or s.st_uid!=os.geteuid() or s.st_nlink!=1:
            raise StoreError("settings_storage")
        with os.fdopen(fd,"rb",closefd=False) as f:
            raw=f.read(4097)
        if not raw or len(raw)>4096:raise StoreError("settings_storage")
        try:value=raw.decode("utf-8").strip()
        except UnicodeError:raise StoreError("settings_storage") from None
        if not value:raise StoreError("settings_storage")
        return value
    except OSError:raise StoreError("settings_storage") from None
    finally:os.close(fd)

def save(value):
    """Call only after verification, under the shared lookup lock.

    No database or log writes. Preserve the old file on any pre-commit error.
    Return whether a directory fsync could confirm durability after replacement.
    """
    if not isinstance(value,str) or not value or len(value)>4096:
        raise StoreError("settings_storage")
    parent=_directory(True)
    if parent is None:raise StoreError("settings_storage")
    # Refuse replacing an unsafe existing file (e.g. symlink or permissive mode).
    read()
    tmp=None
    try:
        fd,tmp=tempfile.mkstemp(prefix=".setting-",dir=parent)
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),0o600)
            f.write((value+"\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path())
        tmp=None # atomic commit point
    except (OSError,UnicodeError):
        raise StoreError("settings_storage") from None
    finally:
        if tmp is not None:
            try:os.unlink(tmp)
            except OSError:pass
    # The replacement has succeeded; never say the old setting is preserved now.
    # A failing sync does not revert the committed atomic rename.
    try:
        fd=os.open(parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    except OSError:return False
    return True
