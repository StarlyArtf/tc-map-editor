"""Application identity shared by Qt windows and the Windows taskbar."""
import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from .. import __version__


def application_icon():
    return QIcon(str(Path(__file__).resolve().parents[1] / 'data' / 'app.ico'))


def configure_identity(app):
    app.setApplicationVersion(__version__)
    if sys.platform == 'win32':
        set_app_id = ctypes.WinDLL('shell32').SetCurrentProcessExplicitAppUserModelID
        set_app_id.argtypes = [ctypes.c_wchar_p]
        set_app_id.restype = ctypes.c_long
        set_app_id('TCLevelTools.TCLevelEditor')
    app.setWindowIcon(application_icon())
