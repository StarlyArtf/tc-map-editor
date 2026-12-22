"""Capture this application's widgets using an independent imported project."""
import os
import sys
import json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase
from tclevel.project import Project
from tclevel.ui.workbench import MainWindow
from tclevel.ui.theme import configure_application

root=Path(__file__).resolve().parents[1];locations=json.loads((root/'build/validation-locations.json').read_text(encoding='utf-8'))
app=QApplication([])
if app.platformName()=='offscreen':
    for name in ['msyh.ttc','msyhbd.ttc','consola.ttf','segoeui.ttf']:
        file=Path('C:/Windows/Fonts')/name
        if file.exists():QFontDatabase.addApplicationFont(str(file))
configure_application(app);output=root/'build/native-workbench';output.mkdir(parents=True,exist_ok=True)
window=MainWindow(settings_path=output/'session.json');window.load_project(Project.open(locations['project']));window.resize(1530,960);window.show();app.processEvents();window.circuit_view.fit_all();app.processEvents()
window.grab().save(str(output/'01-main.png'))
window.open_level('byte_adder');app.processEvents();window.circuit_view.fit_all();app.processEvents();window.grab().save(str(output/'02-byte-adder.png'))
for index,name in [(1,'03-properties'),(2,'04-ui'),(3,'05-script'),(4,'06-files')]:
    window.pages.setCurrentIndex(index);app.processEvents()
    if index==2:window.designer.fit();app.processEvents()
    window.grab().save(str(output/(name+'.png')))
print(json.dumps({'platform':app.platformName(),'levels':len(window.project.levels()),'byte_adder_components':len(window.current_document.circuit.data.components)},ensure_ascii=True))
window.discard_on_close=True;window.close()
