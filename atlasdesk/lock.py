"""Verrous de processus : un seul rejeu, un seul suivi du soir, un seul téléchargement de cours à la fois.

Le verrou est un fichier reports/locks/<nom>.lock qui contient le numéro du processus propriétaire. S'il existe et que ce
processus vit encore, l'acquisition échoue ; si le processus est mort (arrêt brutal), le verrou est repris.
Utilisation :
    with lock.hold("replay"):
        ...
"""
import atexit
import contextlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "reports" / "locks"


class Busy(RuntimeError):
    pass


def pid_alive(pid):
    if pid <= 0:
        return False
    if sys.platform == "win32":   # os.kill(pid, 0) TERMINERAIT le processus sous Windows : on interroge l'API
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259   # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def owner(name):
    p = DIR / f"{name}.lock"
    try:
        pid = int(p.read_text(encoding="utf-8").split()[0])
    except (OSError, ValueError, IndexError):
        return None
    return pid if pid_alive(pid) else None


def acquire(name):
    DIR.mkdir(parents=True, exist_ok=True)
    p = DIR / f"{name}.lock"
    other = owner(name)
    if other and other != os.getpid():
        raise Busy(f"« {name} » tourne déjà (processus {other}). Attendez sa fin ou arrêtez-le.")
    p.write_text(f"{os.getpid()}\n", encoding="utf-8")
    atexit.register(release, name)


def release(name):
    p = DIR / f"{name}.lock"
    with contextlib.suppress(OSError, ValueError):
        if int(p.read_text(encoding="utf-8").split()[0]) == os.getpid():
            p.unlink()


@contextlib.contextmanager
def hold(name):
    acquire(name)
    try:
        yield
    finally:
        release(name)
