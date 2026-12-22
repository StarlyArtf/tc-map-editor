"""Exercise this application's own Qt windows on the native platform."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFontDatabase,QImage,QColor
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from tclevel.preview import PreviewProject
from tclevel.ui.app import EditorWindow
from tclevel.ui.theme import configure_application

app=QApplication([]);configure_application(app)
target=Path(__file__).resolve().parents[1]/'build/native-smoke';target.mkdir(parents=True,exist_ok=True)
window=EditorWindow(settings_path=target/'session.json');window.load_project(PreviewProject.example());window.show()
report={'platform':app.platformName(),'font_families':len(QFontDatabase.families()),'pages':[]}
def check():
    try:
        window.circuit_view.fit_all();app.processEvents();window.grab().save(str(target/'map.png'))
        window.open_level('byte_adder')
        window.workspace.setCurrentIndex(1);window.prop_size.setValue(1024);app.processEvents()
        assert window.current_level.size==256
        assert '饱和' in window.prop_size.feedback.text()
        assert not window.prop_background.preview.pixmap().isNull()
        window.grab().save(str(target/'properties.png'))
        window.prop_background.combo.showPopup();app.processEvents()
        QTest.qWait(150)
        assert window.prop_background.combo.view().isVisible()
        window.prop_background.combo.view().window().grab().save(str(target/'background-menu.png'))
        window.prop_background.combo.hidePopup()
        file=target/'custom-background-test.png'
        image=QImage(64,64,QImage.Format_ARGB32);image.fill(QColor('#325b74'));image.save(str(file))
        assert window.prop_background.add_custom_files([str(file)])==1
        assert window.current_level.background>=9
        assert all(window.prop_background.combo.findData(i)>=0 for i in range(9))
        app.processEvents();window.grab().save(str(target/'custom-background.png'))
        report['custom_background_added']=window.current_level.background
        report['size_saturation']=window.current_level.size
        report['background_directory']=str(window.prop_background.directory)
        for index in range(6):
            window.workspace.setCurrentIndex(index);app.processEvents()
            if index==2:window.designer.fit();app.processEvents()
            report['pages'].append(window.workspace.tabText(index))
        window.workspace.setCurrentIndex(2);app.processEvents();window.grab().save(str(target/'ui-designer.png'))
        report['window_size']=[window.width(),window.height()];report['success']=True
    except Exception as error:
        report['success']=False;report['error']=repr(error)
    finally:
        (target/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        window.discard_on_close=True;window.close();app.quit()
QTimer.singleShot(250,check)
app.exec()
print(json.dumps(report,ensure_ascii=True))
raise SystemExit(0 if report.get('success') else 1)
