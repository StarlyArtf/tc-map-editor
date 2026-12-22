import argparse
import sys
from pathlib import Path

if not getattr(sys,'frozen',False):
    sys.path.insert(0,str(Path(__file__).resolve().parent/'src'))

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication,QDialog
from tclevel.preview import PreviewProject
from tclevel.ui.app import EditorWindow,WelcomeDialog
from tclevel.ui.theme import configure_application


def main():
    from tclevel.runtime_paths import configure_temp
    configure_temp()
    parser=argparse.ArgumentParser();parser.add_argument('--demo',action='store_true');parser.add_argument('--preview',action='store_true');parser.add_argument('--project',type=Path);parser.add_argument('--agent-session',type=Path,help='Enable agent bridge and write a local session file');args=parser.parse_args()
    app=QApplication(sys.argv[:1]);app.setApplicationName('TCLevelEditorPreview');app.setOrganizationName('TCLevelTools')
    configure_application(app)
    if args.demo or args.preview:
        window=EditorWindow()
        if args.demo:window.load_project(PreviewProject.example())
        elif not window.restore_session():
            welcome=WelcomeDialog()
            if welcome.exec()!=QDialog.Accepted:return 0
            window.load_project(welcome.project)
    else:
        from tclevel.ui.workbench import MainWindow,ProjectWizard
        from tclevel.project import Project
        window=MainWindow()
        if args.project:window.load_project(Project.open(args.project))
        elif not window.restore_session():
            welcome=ProjectWizard(appearance=window.appearance)
            if welcome.exec()!=QDialog.Accepted:return 0
            window.load_project(welcome.project)
    if args.agent_session:
        if args.demo or args.preview:parser.error('--agent-session requires the standard editor')
        from tclevel.agent.gui import install
        install(window,args.agent_session)
    window.show();return app.exec()


if __name__=='__main__':
    sys.exit(main())
