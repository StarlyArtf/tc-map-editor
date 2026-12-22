"""Keep user data writable when Windows restricts a workspace executable."""
import os
from pathlib import Path
import sys
import tempfile
import uuid


def writable_directory(folder):
    """Probe creation, rename and deletion without touching existing user data."""
    probe = folder / ('.tc-probe-' + uuid.uuid4().hex)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe.mkdir()
        try:
            item = probe / 'file'
            item.touch(exist_ok=False)
            item = item.rename(probe / 'renamed')
            item.unlink()
        finally:
            probe.rmdir()
    except OSError:
        return False
    return True


def local_profiles():
    if os.name == 'nt':
        yield Path.home() / 'AppData' / 'LocalLow'
    root = (Path(sys.executable).parent if getattr(sys, 'frozen', False)
            else Path(__file__).resolve().parents[2])
    yield root / '.editor' / 'profiles' / Path.home().name


def session_path(name):
    preferred = Path(os.environ.get('APPDATA') or Path.home()) / name
    if writable_directory(preferred):
        return preferred / 'session.json'
    for root in local_profiles():
        if writable_directory(root / name):
            return root / name / 'session.json'
    # Preserve the normal path for reading and for reporting a genuine error.
    return preferred / 'session.json'


def configure_temp():
    if os.name != 'nt':
        return
    for key in ('TMPDIR', 'TEMP', 'TMP'):
        value = os.environ.get(key)
        if value and Path(value).is_dir() and writable_directory(Path(value)):
            folder = Path(value)
            break
    else:
        for root in local_profiles():
            folder = root / 'TCLevelEditor' / 'Temp'
            if writable_directory(folder):
                break
        else:
            return
    for key in ('TMPDIR', 'TEMP', 'TMP'):
        os.environ[key] = str(folder)
    tempfile.tempdir = str(folder)
