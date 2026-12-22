"""Render actual Qt pages for interface QA, without manipulating other apps."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont,QFontDatabase
from tclevel.preview import PreviewProject
from tclevel.ui.app import EditorWindow,WelcomeDialog
from tclevel.ui.theme import configure_application

app=QApplication([])
# The offscreen Qt platform has no Windows font database. Load installed fonts
# for QA only; no Microsoft font files are copied or distributed.
for name in ['msyh.ttc','msyhbd.ttc','consola.ttf','segoeui.ttf']:
    font=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name
    if font.exists():QFontDatabase.addApplicationFont(str(font))
configure_application(app)
root=Path(__file__).resolve().parents[1]/'build'/'screenshots';root.mkdir(parents=True,exist_ok=True)
window=EditorWindow(settings_path=root/'session.json');window.load_project(PreviewProject.example());window.resize(1530,960);window.show();app.processEvents();window.circuit_view.fit_all();app.processEvents()
window.grab().save(str(root/'01-map.png'))
window.open_level('byte_adder');app.processEvents();window.circuit_view.fit_all();app.processEvents();window.grab().save(str(root/'02-circuit.png'))
for index,name in [(1,'03-properties'),(2,'04-ui-designer'),(3,'05-script'),(5,'06-blueprint')]:
    window.workspace.setCurrentIndex(index);app.processEvents()
    if index==2:window.designer.fit();app.processEvents()
    window.grab().save(str(root/(name+'.png')))
window.workspace.setCurrentIndex(1);window.prop_size.setValue(1024);app.processEvents()
window.grab().save(str(root/'07-size-saturated.png'))
window.prop_background.combo.showPopup();app.processEvents()
window.prop_background.combo.view().window().grab().save(str(root/'08-background-menu.png'))
window.prop_background.combo.hidePopup()
welcome=WelcomeDialog();welcome.show();app.processEvents();welcome.grab().save(str(root/'00-welcome.png'))
welcome.close();window.discard_on_close=True;window.close();print(root)
