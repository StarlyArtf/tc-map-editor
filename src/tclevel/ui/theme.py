import re
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPalette

BG = '#171e29'
PANEL = '#202a38'
INK = '#e0e8f2'
MUTED = '#91a2ba'
ACCENT = '#63bdd3'
GOLD = '#d8af70'

STYLE = '''
QWidget { color: #e0e8f2; font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; }
QMainWindow, QDialog { background: #171e29; }
QWidget#startPage, QWidget#startScroll, QWidget#startSurface { background: #151d29; }
QLabel#startLogo { background: #203449; border: 1px solid #36536b; border-radius: 12px; }
QLabel#startTitle { color: #f1f7fc; font-family: "Segoe UI", "Microsoft YaHei UI"; font-size: 34px; font-weight: 600; }
QLabel#startProduct { color: #77c7d8; font-size: 14px; font-weight: 600; }
QLabel#startLead { color: #c4d2e1; font-size: 16px; }
QFrame#startFeature { background: #192838; border: none; border-left: 2px solid #4ba6ba; border-radius: 0px; }
QLabel#startFeatureTitle { color: #d9e8f3; font-size: 14px; font-weight: 600; }
QLabel#startFeatureBody { color: #91a6bc; font-size: 13px; }
QPushButton#startPrimary { background: #3d8ea3; color: #f5fcff; border: 1px solid #73c7d8; border-radius: 6px; padding: 10px 22px; font-size: 15px; font-weight: 600; }
QPushButton#startPrimary:hover { background: #4ea1b6; border-color: #9eddea; }
QPushButton#startPrimary:pressed { background: #2f788a; }
QPushButton#startSecondary { background: #223247; color: #dce9f4; border: 1px solid #465d76; border-radius: 6px; padding: 10px 22px; font-size: 15px; }
QPushButton#startSecondary:hover { background: #2d435c; border-color: #708ca8; }
QLabel#startShortcut { color: #71879e; font-size: 12px; }
QLabel#startFootnote { color: #687d93; font-size: 12px; }
QFrame#startRecentPanel { background: #1c2939; border: 1px solid #334a61; border-radius: 10px; }
QLabel#startPanelTitle { color: #e3edf6; font-size: 19px; font-weight: 600; }
QLabel#startPanelCaption { color: #8299b0; font-size: 13px; }
QPushButton#startRecentItem { background: #223348; color: #d8e6f1; border: 1px solid #365069; border-radius: 7px; padding: 10px 14px; min-height: 48px; text-align: left; }
QPushButton#startRecentItem:hover { background: #2b435b; border-color: #5c849f; }
QPushButton#startRecentItem:disabled { color: #6e8093; background: #1d2b3b; border-color: #2a3b4d; }
QLabel#startEmpty { color: #8298ae; background: #192534; border: 1px dashed #3a5168; border-radius: 8px; padding: 28px 16px; }
QFrame#startHelp { background: #182636; border: 1px solid #2e465d; border-radius: 7px; }
QLabel#startHelpTitle { color: #cbdce9; font-size: 13px; font-weight: 600; }
QLabel#startHelpBody { color: #8399ae; font-size: 12px; }
QWidget#panel { background: #202a38; }
QWidget#workspaceHeader { background: #1d2735; border-bottom: 1px solid #354051; }
QLabel#muted { color: #91a2ba; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#section { color: #a7bdd3; font-size: 12px; font-weight: 600; padding-top: 9px; padding-bottom: 7px; }
QLabel#badge { background: #2c3d48; color: #84cfe1; border: 1px solid #41606b; border-radius: 4px; padding: 3px 9px; }
QLabel#notice { color: #c4b393; background: #302d29; border-bottom: 1px solid #494238; padding: 7px 13px; }
QLabel#wireModeNotice { color: #bfe9f0; background: #19313d; border: 1px solid #4f8fa2; border-radius: 4px; padding: 7px 11px; margin: 5px 10px 0 10px; }
QPushButton, QToolButton { background: #2b3747; border: 1px solid #3c4b60; border-radius: 5px; padding: 6px 11px; }
QPushButton:hover, QToolButton:hover { background: #36495d; border-color: #648197; }
QPushButton:focus, QToolButton:focus { border-color: #a2ecff; }
QPushButton:pressed, QToolButton:pressed { background: #1b303f; }
QPushButton:checked, QToolButton:checked { background: #2d3d58; color: #e2e8f2; border-color: #4b6595; }
QPushButton:checked:hover, QToolButton:checked:hover { background: #344765; }
QPushButton:disabled, QToolButton:disabled { color: #718095; background: #252e3b; border-color: #303b49; }
QPushButton#primary { background: #4ca6bc; color: #102331; border-color: #64bed4; font-weight: 600; }
QPushButton#primary:hover { background: #78c7d9; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #17212e; border: 1px solid #3b485c; border-radius: 5px; padding: 6px 8px; selection-background-color: #344c61; }
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: #648197; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: #6f8ec6; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { color: #718095; background: #252e3b; border-color: #303b49; }
QComboBox { padding-right: 36px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 28px; margin: 3px; border: none; border-radius: 3px; background: transparent; }
QComboBox::drop-down:hover { background: #3b5267; }
QComboBox#largeSelector::down-arrow, QComboBox#backgroundSelector::down-arrow, QComboBox#kindSelector::down-arrow { image: none; }
QComboBox QAbstractItemView { background: #202c3b; color: #e0e8f2; selection-background-color: #2d3d58; border: 1px solid #536377; border-radius: 5px; padding: 4px; outline: none; }
QComboBox QAbstractItemView::item { padding: 5px 8px; margin: 1px 2px; border: 1px solid transparent; border-radius: 5px; }
QComboBox QAbstractItemView::item:hover { background: #303237; }
QComboBox QAbstractItemView::item:selected { background: #2d3d58; color: #e2e8f2; border-color: #4b6595; }
QComboBox#largeSelector { font-size: 14px; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 20px; margin: 2px 2px 0 0; border: none; border-radius: 3px; background: transparent; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 20px; margin: 0 2px 2px 0; border: none; border-radius: 3px; background: transparent; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: #3b5267; }
QPlainTextEdit, QTextEdit { background: #17212d; border: 1px solid #354257; border-radius: 5px; selection-background-color: #34556b; }
QPlainTextEdit:focus, QTextEdit:focus { border-color: #6f8ec6; }
QTreeWidget, QListWidget { background: #202a38; border: 1px solid transparent; border-radius: 5px; outline: none; }
QTreeWidget:focus, QListWidget:focus { border-color: #6f8ec6; }
QScrollArea, QGraphicsView { border: none; }
QTreeWidget::item, QListWidget::item { min-height: 29px; padding: 3px 5px; border: 1px solid transparent; border-radius: 5px; }
QTreeWidget::item:selected, QListWidget::item:selected { background: #2d3d58; color: #e2e8f2; border-color: #4b6595; }
QTreeWidget::item:hover, QListWidget::item:hover { background: #2c3a4e; }
QTreeWidget::branch { background: transparent; }
QTreeWidget::branch:selected { background: #202a38; }
QTreeWidget#projectTree { font-family: "Segoe UI", "Microsoft YaHei UI"; font-size: 12px; }
QTreeWidget#projectTree::item { min-height: 22px; padding: 1px 3px; border-radius: 5px; }
QLineEdit#projectSearch { font-size: 12px; padding: 4px 6px; }
QLabel#projectCount { color: #91a2ba; font-size: 11px; }
QTabWidget::pane { border: none; background: #171e29; }
QTabBar::tab { background: #202a38; color: #aeb3bd; padding: 8px 14px; margin: 3px 2px; border: 1px solid transparent; border-radius: 5px; }
QTabBar::tab:selected { background: #2d3d58; color: #e2e8f2; border-color: #4b6595; }
QTabBar::tab:hover { color: #eef0f5; background: #303237; }
QTabBar::tab:selected:hover { background: #344765; }
QWidget#customTitleBar { background: #2b2d30; border-bottom: 1px solid #393b40; }
QLabel#dialogTitle { font-family: "Segoe UI", "Microsoft YaHei UI"; font-size: 12px; background: transparent; }
QToolButton#captionButton, QToolButton#windowClose, QToolButton#tabClose { background: transparent; border: none; border-radius: 5px; padding: 0; }
QToolButton#captionButton:hover, QToolButton#tabClose:hover { background: #414349; }
QToolButton#windowClose:hover { background: #c84043; }
QToolButton#projectSelector, QToolButton#titleAction { font-family: "Segoe UI", "Microsoft YaHei UI"; font-size: 12px; background: transparent; border: none; padding: 5px 10px; }
QToolButton#titleAction { padding: 7px 10px; min-height: 18px; }
QToolButton#titleAction[actionRole="primary"] { color: #9de4f1; font-weight: 600; }
QToolButton#projectSelector:hover, QToolButton#titleAction:hover { background: #3b3e44; }
QWidget#customTitleBar QToolButton::menu-indicator { image: none; width: 0px; height: 0px; }
QToolButton#projectSelector:focus, QToolButton#titleAction:focus, QToolButton#captionButton:focus, QToolButton#windowClose:focus, QToolButton#tabClose:focus { border: 1px solid #6f8ec6; }
QTabBar#documentTabs, QTabBar#workspaceTabs { font-family: "Segoe UI", "Microsoft YaHei UI"; font-size: 13px; background: #1e1f22; }
QTabBar#documentTabs::tab { background: #1e1f22; color: #aeb3bd; border: 1px solid transparent; border-radius: 5px; padding: 4px 12px; margin: 4px 2px; min-height: 20px; }
QTabBar#documentTabs::tab:selected { background: #2d3d58; color: #e2e8f2; border: 1px solid #4b6595; }
QTabBar#documentTabs::tab:hover { background: #303237; color: #eef0f5; }
QTabBar#documentTabs::tab:selected:hover { background: #344765; }
QTabBar#documentTabs::base { background: #1e1f22; border: none; }
QTabBar#workspaceTabs::tab { background: transparent; color: #9fb0c4; border: none; border-bottom: 2px solid transparent; border-radius: 0; padding: 7px 12px 6px 12px; margin: 1px 1px 0 1px; min-height: 23px; }
QTabBar#workspaceTabs::tab:selected { background: #1d2735; color: #f0f6fb; border-bottom: 2px solid #63bdd3; }
QTabBar#workspaceTabs::tab:hover { background: #243143; color: #eef0f5; }
QTabBar#workspaceTabs::tab:selected:hover { background: #25364a; }
QTabBar#workspaceTabs::base { background: #1e1f22; border: none; }
QSplitter::handle { background: #314155; width: 8px; height: 8px; }
QSplitter::handle:hover { background: #55728c; }
QFrame#toolbarSeparator { background: #3b4d64; min-width: 1px; max-width: 1px; margin: 5px 1px; }
QLabel#zoomReadout { color: #b9d2e2; background: #1c2a3a; border: 1px solid #38516a; border-radius: 5px; padding: 5px 2px; }
QScrollBar:vertical { background: #1c2634; width: 14px; margin: 0; }
QScrollBar::handle:vertical { background: #52657e; min-height: 32px; border-radius: 6px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: #6b849f; }
QScrollBar:horizontal { background: #1c2634; height: 14px; }
QScrollBar::handle:horizontal { background: #52657e; min-width: 32px; border-radius: 6px; margin: 2px; }
QScrollBar::handle:horizontal:hover { background: #6b849f; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; }
QMenuBar { background: #1c2533; border-bottom: 1px solid #344055; padding: 3px; }
QMenuBar::item { padding: 5px 9px; margin: 1px 2px; border-radius: 5px; }
QMenuBar::item:selected { background: #2d3d58; }
QMenu { background: #243143; border: 1px solid #536377; border-radius: 5px; padding: 5px; }
QMenu::item { padding: 7px 27px; margin: 1px 2px; border: 1px solid transparent; border-radius: 5px; }
QMenu::item:selected { background: #2d3d58; color: #e2e8f2; border-color: #4b6595; }
QMenu::item:disabled { color: #718095; }
QMenu::separator { height: 1px; background: #3b485c; margin: 4px 8px; }
QMenu#editorTabMenu { background: #26282c; border: 1px solid #41444b; border-radius: 7px; padding: 6px; font-size: 12px; }
QMenu#editorTabMenu::item { padding: 7px 26px; border-radius: 5px; }
QMenu#editorTabMenu::item:selected { background: #354b70; }
QStatusBar { background: #172332; color: #9cb0c7; border-top: 1px solid #354155; }
QMainWindow::separator { background: #314155; width: 8px; height: 8px; }
QMainWindow::separator:hover { background: #3b5267; }
QDockWidget { color: #a7bdd3; background: #202a38; border-top: 1px solid #354051; }
QDockWidget::title { background: #253445; color: #c4d8e8; padding: 6px 9px; text-align: left; }
QDockWidget::close-button { background: #2b3747; border: 1px solid #3c4b60; border-radius: 3px; margin-right: 5px; }
QDockWidget::close-button:hover { background: #3b5267; }
QGroupBox { border: 1px solid #37465a; border-radius: 5px; margin-top: 16px; padding: 17px 12px 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; color: #b9cadd; padding: 0 5px; }
QTableWidget { background: #17212e; alternate-background-color: #1c2938; border: 1px solid #3b485c; border-radius: 5px; gridline-color: #334359; }
QTableWidget::item { border: 1px solid transparent; border-radius: 5px; padding: 2px 4px; }
QTableWidget::item:hover { background: #2c3a4e; }
QTableWidget::item:selected { background: #2d3d58; color: #e2e8f2; border-color: #4b6595; }
QHeaderView { background: #17212e; }
QHeaderView::section { background: #2a394d; color: #b9cce0; border: 1px solid transparent; border-radius: 5px; padding: 7px; }
QHeaderView::section:hover { background: #344765; }
QTableCornerButton::section { background: #2a394d; border: none; border-radius: 5px; }
QTabBar::base { border: none; background: #202a38; }
QScrollBar::add-page, QScrollBar::sub-page { background: #1c2634; }
QCheckBox, QRadioButton { spacing: 8px; border: 1px solid transparent; border-radius: 5px; padding: 3px 4px; }
QCheckBox:hover, QRadioButton:hover { background: #2c3a4e; }
QCheckBox:focus, QRadioButton:focus { border-color: #6f8ec6; }
QCheckBox:disabled, QRadioButton:disabled { color: #718095; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #50627a; border-radius: 5px; background: #17212e; }
QCheckBox::indicator:hover { border-color: #6f8ec6; }
QCheckBox::indicator:checked, QCheckBox::indicator:indeterminate { background: #4b6595; border-color: #a2bce6; image: url("__CHECK_ICON__"); width: 15px; height: 15px; }
QCheckBox::indicator:disabled { background: #252e3b; border-color: #303b49; }
QRadioButton::indicator { width: 14px; height: 14px; border: 1px solid #50627a; border-radius: 8px; background: #17212e; }
QRadioButton::indicator:checked { background: #a2bce6; border: 4px solid #4b6595; border-radius: 11px; }
QSlider::groove:horizontal { height: 6px; border: none; border-radius: 3px; background: #344155; }
QSlider::handle:horizontal { width: 14px; margin: -5px 0; border: 1px solid #6f8ec6; border-radius: 5px; background: #a2bce6; }
QSlider::groove:vertical { width: 6px; border: none; border-radius: 3px; background: #344155; }
QSlider::handle:vertical { height: 14px; margin: 0 -5px; border: 1px solid #6f8ec6; border-radius: 5px; background: #a2bce6; }
QProgressBar { border: 1px solid #3b485c; border-radius: 5px; background: #17212e; text-align: center; }
QProgressBar::chunk { background: #4b6595; border-radius: 4px; }
QPushButton[actionRole="danger"] { background: #3a2932; color: #ffc9ce; border-color: #73404b; }
QPushButton[actionRole="danger"]:hover { background: #50313c; border-color: #b45d69; }
QPushButton[actionRole="danger"]:pressed { background: #2a1e26; }
QPushButton[actionRole="primary"] { background: #3d7e90; color: #f3fbff; border-color: #67b8ca; font-weight: 600; }
QPushButton[actionRole="primary"]:hover { background: #4b91a4; border-color: #8bd4e2; }
QLabel#emptyState { color: #aabdd1; background: #1b2736; border: 1px solid #354b61; border-radius: 7px; padding: 14px 16px; }
QLabel#activityState { color: #c5e9d5; background: #203a32; border: 1px solid #35604f; border-radius: 5px; padding: 2px 8px; margin: 2px 4px; }
QLabel#activityState[activityState="warning"] { color: #f2d5a6; background: #3c3225; border-color: #755b37; }
QToolTip { background: #314457; color: #edf6ff; border: 1px solid #647e96; border-radius: 5px; padding: 6px; }
QDialogButtonBox { background: transparent; }
QWidget#messageFooter { background: #171e29; border-top: 1px solid #354051; }
QDialog#editorSettings, QDialog#editorSettings QWidget#settingsPage,
QDialog#editorSettings QWidget#settingsEmpty { background: #1e1f22; }
QDialog#editorSettings QWidget#customTitleBar { background: #2b2d30; }
QDialog#editorSettings QWidget#settingsSidebar { background: #2b2d30; border-right: 1px solid #393b40; }
QDialog#editorSettings QTreeWidget#settingsCategories { background: transparent; border: none; }
QDialog#editorSettings QTreeWidget#settingsCategories::branch { background: transparent; }
QDialog#editorSettings QTreeWidget#settingsCategories::branch:selected { background: #2b2d30; }
QDialog#editorSettings QTreeWidget#settingsCategories::item { padding: 4px 7px; }
QDialog#editorSettings QWidget#settingsThemeGroup,
QDialog#editorSettings QWidget#settingsScaleGroup { border-top: 1px solid #393b40; }
QDialog#editorSettings QWidget#settingsFooter { background: #2b2d30; border-top: 1px solid #393b40; }
QDialog#editorSettings QPushButton#settingsConfirm { background: #3574f0; color: white; border-color: #4b83ee; }
QDialog#editorSettings QPushButton#settingsConfirm:hover { background: #4682fa; }
QDialog#editorSettings QPushButton#settingsConfirm:pressed { background: #2865d5; }
QDialog#editorSettings QPushButton#settingsConfirm:focus { border-color: #a2bce6; }
'''

# Scene transforms already scale these widgets with their containing node.
INLINE_STYLE = STYLE + '''
QLineEdit, QComboBox { padding: 2px 4px; font-size: 12px; }
QComboBox { padding-right: 24px; }
QComboBox::drop-down { width: 18px; margin: 2px; }
'''

CHECK_ICON=(Path(__file__).resolve().parents[1]/'data/check.xpm').as_posix()
STYLE=STYLE.replace('__CHECK_ICON__',CHECK_ICON)
INLINE_STYLE=INLINE_STYLE.replace('__CHECK_ICON__',CHECK_ICON)


def style_combobox_options(combo):
    """Qt's native menu delegate ignores rounded item selection styles."""
    from PySide6.QtWidgets import QStyledItemDelegate
    if combo.itemDelegate().metaObject().className() in ('QComboMenuDelegate','QComboBoxDelegate'):
        combo.setItemDelegate(QStyledItemDelegate(combo))


def theme_color(value, widget=None, theme=None):
    """Resolve editor chrome colors without changing game preview artwork."""
    if theme is None:
        while widget is not None:
            theme = widget.property('editorTheme')
            if theme:break
            widget = widget.parentWidget()
    color = QColor(value)
    if theme != 'light':return color
    overrides = {'#171e29':'#f5f7fa', '#202a38':'#ffffff', '#e0e8f2':'#243247',
                 '#2b2d30':'#e9edf3', '#1e1f22':'#f3f5f8', '#c9cbd1':'#4a5261',
                 '#141d29':'#f4f6fa', '#151e2b':'#f4f6fa', '#5a252b':'#ffe3e5',
                 '#233246':'#e8eef8', '#ffffff':'#172332', '#c84043':'#c84043',
                 '#102331':'#ffffff', '#4ca6bc':'#287a91', '#78c7d9':'#338ba3',
                 '#61758e':'#405a75', '#223447':'#c4d5e3', '#172331':'#e7eef5',
                 '#202d40':'#d3e0ec', '#293c4d':'#cbdbe8', '#263548':'#d6e2ed'}
    if color.name() in overrides:return QColor(overrides[color.name()])
    h,s,l,a = color.getHslF()
    if l < .30:l,s = .98-l*.6,s*.35
    elif l > .62:l,s = .20+(1-l)*.45,min(s,.55)
    elif s > .45:l = min(l,.40)
    else:l,s = (.66 if l < .50 else .38),s*.5
    color.setHslF(h,s,l,a)
    return color


def appearance_stylesheet(source, theme='dark', scale=1):
    source = re.sub(r'#[0-9a-fA-F]{6}\b', lambda m:theme_color(m[0],theme=theme).name(), source)
    return re.sub(r'(-?\d+(?:\.\d+)?)px',
                  lambda m:f'{round(float(m[1])*scale)}px', source)


def application_palette(theme='dark'):
    palette=QPalette()
    for role,color in [(QPalette.Window,BG),(QPalette.WindowText,INK),(QPalette.Base,'#17212e'),
                       (QPalette.AlternateBase,PANEL),(QPalette.Text,INK),(QPalette.Button,'#2b3747'),
                       (QPalette.ButtonText,INK),(QPalette.Highlight,'#344c61'),(QPalette.HighlightedText,'#eff8ff'),
                       (QPalette.ToolTipBase,PANEL),(QPalette.ToolTipText,INK),(QPalette.PlaceholderText,MUTED),(QPalette.Light,'#415269'),
                       (QPalette.Mid,'#344155'),(QPalette.Dark,'#121a25')]:palette.setColor(role,theme_color(color,theme=theme))
    palette.setColor(QPalette.Disabled,QPalette.Text,theme_color('#718095',theme=theme))
    palette.setColor(QPalette.Disabled,QPalette.ButtonText,theme_color('#718095',theme=theme))
    palette.setColor(QPalette.Disabled,QPalette.PlaceholderText,theme_color('#718095',theme=theme))
    return palette


def configure_application(app):
    from .branding import configure_identity
    configure_identity(app)
    app.setPalette(application_palette())
    app.setFont(QFont('Microsoft YaHei UI',10))
    app.setStyle('Fusion')


def icon(name, color=ACCENT):
    pixmap = QPixmap(60, 60)
    pixmap.setDevicePixelRatio(3)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 1.6))
    if name == 'save':
        p.drawRoundedRect(QRectF(3, 3, 14, 14), 2, 2)
        p.drawRect(6, 3, 7, 5)
        p.drawRect(6, 11, 8, 6)
    elif name == 'folder':
        p.drawPolyline([__import__('PySide6.QtCore', fromlist=['QPoint']).QPoint(x,y) for x,y in [(2,7),(2,4),(8,4),(10,7),(17,7),(17,16),(2,16),(2,7)]])
    elif name == 'fit':
        for x,y,sx,sy in [(3,3,1,1),(17,3,-1,1),(3,17,1,-1),(17,17,-1,-1)]:
            p.drawLine(x,y,x+sx*5,y)
            p.drawLine(x,y,x,y+sy*5)
    elif name == 'plus':
        p.drawLine(10,4,10,16); p.drawLine(4,10,16,10)
    elif name == 'play':
        from PySide6.QtGui import QPolygonF
        p.setBrush(QColor(color)); p.drawPolygon(QPolygonF([QPointF(6,3),QPointF(16,10),QPointF(6,17)]))
    elif name == 'node':
        p.drawRoundedRect(QRectF(4,5,12,10),2,2)
        p.drawLine(1,10,4,10); p.drawLine(16,10,19,10)
    elif name == 'hammer':
        path=QPainterPath(QPointF(2,3));path.lineTo(6,3);path.lineTo(6,5)
        path.cubicTo(9,1,13,2,17,5);path.lineTo(18,8);path.lineTo(13,6)
        path.lineTo(11,7);path.lineTo(11,18);path.lineTo(8,18);path.lineTo(8,7)
        path.lineTo(6,6);path.lineTo(6,8);path.lineTo(2,8);path.closeSubpath();p.drawPath(path)
    elif name == 'settings':
        import math
        path=QPainterPath()
        for i in range(24):
            angle=math.radians(i*15-90);radius=8 if i%4 in (1,2) else 6.3
            point=QPointF(10+radius*math.cos(angle),10+radius*math.sin(angle))
            path.moveTo(point) if i==0 else path.lineTo(point)
        path.closeSubpath();p.drawPath(path);p.drawEllipse(QRectF(6.8,6.8,6.4,6.4))
    elif name == 'export':
        p.drawPolyline([QPointF(x,y) for x,y in [(3,9),(3,17),(17,17),(17,9)]])
        p.drawLine(10,3,10,13);p.drawLine(6,7,10,3);p.drawLine(10,3,14,7)
    else:
        p.drawEllipse(4,4,12,12)
        p.drawLine(10,6,10,11); p.drawPoint(10,14)
    p.end()
    return QIcon(pixmap)
