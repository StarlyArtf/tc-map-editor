"""Editor preferences and live presentation changes, independent of project data."""
import json
import weakref
from pathlib import Path

from PySide6.QtCore import QObject, QEvent, QTimer, Qt, QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QWidget, QLayout, QAbstractButton,
    QGraphicsView, QGraphicsProxyWidget, QDialog, QVBoxLayout, QLabel, QComboBox,
    QPushButton, QAbstractItemView, QHeaderView, QTabBar, QHBoxLayout,
    QLineEdit, QTreeWidget, QTreeWidgetItem, QStackedWidget)
from shiboken6 import isValid

from ..project import atomic_write
from .theme import STYLE, INLINE_STYLE, application_palette, appearance_stylesheet, icon, theme_color,style_combobox_options
from .property_controls import ChoiceComboBox
from .window_chrome import EditorDialog


class EditorAppearance(QObject):
    def __init__(self, window, path):
        super().__init__(window)
        self.window = window
        self.path = Path(path)
        self.theme = 'dark'
        self.scale = 100
        self._applied_scale = 1.0
        self._widgets = weakref.WeakKeyDictionary()
        self._layouts = weakref.WeakKeyDictionary()
        self._headers = weakref.WeakKeyDictionary()
        self._updating = False
        self._pending = False
        self._active = False
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(saved, dict):
                if saved.get('theme') in ('dark', 'light'):self.theme = saved['theme']
                value = saved.get('scale')
                if type(value) is int and 75 <= value <= 200:self.scale = value
        except (OSError, ValueError, TypeError):pass
        self.apply()
        window.installEventFilter(self)
        self._set_active(window.isVisible())

    def _set_active(self, active):
        if active == self._active:return
        self._active = active
        app = QApplication.instance()
        if active:app.installEventFilter(self)
        else:app.removeEventFilter(self)

    def change(self, theme, scale):
        if theme not in ('dark', 'light') or type(scale) is not int or not 75 <= scale <= 200:
            raise ValueError('无效的编辑器外观设置。')
        self.theme, self.scale = theme, scale
        self.apply()
        try:
            atomic_write(self.path, json.dumps({'theme':theme, 'scale':scale}, indent=2).encode('utf-8'))
        except OSError as error:
            self.window.statusBar().showMessage(f'外观已生效，但设置保存失败：{error}', 10000)

    def _owned(self, widget):
        while widget is not None:
            if widget is self.window:return True
            widget = widget.parentWidget()
        return False

    def eventFilter(self, watched, event):
        if watched is self.window:
            if event.type() == QEvent.Show:self._set_active(True)
            elif event.type() == QEvent.Hide:self._set_active(False)
        if (not self._updating and event.type() in (QEvent.Polish, QEvent.ShowToParent)
                and isinstance(watched, QWidget) and self._owned(watched) and not self._pending):
            self._pending = True
            QTimer.singleShot(0, self._refresh_new)
        return False

    def _refresh_new(self):
        self._pending = False
        if isValid(self.window):self.prepare(self.window, only_new=True)

    def prepare(self, root, only_new=False):
        """Also cover controls created later, such as node properties and dialogs."""
        self._updating = True
        try:
            widgets = [root] + root.findChildren(QWidget)
            for widget in widgets:
                if only_new and widget in self._widgets:continue
                self._apply_widget(widget)
            for layout in root.findChildren(QLayout):
                if only_new and layout in self._layouts:continue
                if layout not in self._layouts:
                    margins = layout.contentsMargins()
                    self._layouts[layout] = ((margins.left(), margins.top(), margins.right(), margins.bottom()),
                                             layout.spacing())
                margins, spacing = self._layouts[layout]
                factor = self.scale / 100
                layout.setContentsMargins(*(round(v*factor) for v in margins))
                if spacing >= 0:layout.setSpacing(round(spacing*factor))
                layout.invalidate()
        finally:
            self._updating = False

    def _apply_widget(self, widget):
        if isinstance(widget,QTabBar):widget.setDrawBase(False)
        if isinstance(widget,QComboBox):style_combobox_options(widget)
        if widget not in self._widgets:
            explicit_font = (QFont(widget.font()) if widget.testAttribute(Qt.WA_SetFont)
                             and not widget.styleSheet() else None)
            self._widgets[widget] = (widget.minimumSize(), widget.maximumSize(),
                                    widget.styleSheet(), explicit_font,
                                    widget.iconSize() if isinstance(widget, (QAbstractButton,QComboBox,QAbstractItemView)) else None)
        minimum, maximum, source, font, icon_size = self._widgets[widget]
        factor = self.scale / 100
        # Keep the window's minimum usable on small monitors even at 200%.
        if widget is not self.window:
            def dimension(value):return value if value >= 16777215 else round(value*factor)
            widget.setMinimumSize(QSize(dimension(minimum.width()), dimension(minimum.height())))
            widget.setMaximumSize(QSize(dimension(maximum.width()), dimension(maximum.height())))
            if source:widget.setStyleSheet(appearance_stylesheet(source, self.theme, factor))
        if font is not None:
            scaled = QFont(font)
            if font.pixelSize() > 0:scaled.setPixelSize(max(1,round(font.pixelSize()*factor)))
            else:scaled.setPointSizeF(font.pointSizeF()*factor)
            widget.setFont(scaled)
        if icon_size is not None:widget.setIconSize(icon_size*factor)
        if isinstance(widget,QHeaderView) and widget.orientation()==Qt.Vertical:
            self._scale_header(widget)
        if hasattr(widget,'_fit_two_columns'):widget._fit_two_columns()
        if hasattr(widget, 'update_gutter'):
            widget.setTabStopDistance(widget.fontMetrics().horizontalAdvance(' ')*4)
            widget.update_gutter()
            widget.highlight_line()
            widget.highlighter.set_theme(self.theme)
        widget.updateGeometry()
        widget.setPalette(self._palette)
        widget.update()

    def _scale_header(self, header):
        factor=self.scale/100
        default, minimum, previous, custom = self._headers.get(header,
            (header.defaultSectionSize(),header.minimumSectionSize(),1,{}))
        current_default=header.defaultSectionSize()
        for index in range(header.count()):
            size=header.sectionSize(index)
            if size!=current_default:custom[index]=size/previous
        header.setMinimumSectionSize(round(minimum*factor))
        header.setDefaultSectionSize(round(default*factor))
        for index in range(header.count()):
            header.resizeSection(index,round(custom.get(index,default)*factor))
        self._headers[header]=(default,minimum,factor,custom)

    def apply(self):
        factor = self.scale / 100
        window = self.window
        window.setProperty('editorTheme', self.theme)
        window.setProperty('editorScale', factor)
        self._palette=application_palette(self.theme)
        window.setPalette(self._palette)
        # Capture explicit constraints before QSS changes the computed metrics.
        self.prepare(window)
        window.setStyleSheet(appearance_stylesheet(STYLE, self.theme, factor))
        # Re-polishing the root QSS restores child palettes from Qt's cache.
        # Set them afterwards, including auto-filled scroll-area contents.
        for widget in window.findChildren(QWidget):widget.setPalette(self._palette)
        for header in window.findChildren(QHeaderView):
            if header.orientation()==Qt.Vertical:self._scale_header(header)
        for dialog in window.findChildren(QDialog):
            dialog.setPalette(application_palette(self.theme))
        foreground = theme_color('#c9cbd1', theme=self.theme).name()
        for name, glyph in [('compile_action','hammer'), ('settings_action','settings'),
                            ('save_all_action','save'), ('export_action','export')]:
            getattr(window, name).setIcon(icon(glyph, foreground))
        ratio = factor / self._applied_scale
        for view in window.findChildren(QGraphicsView):
            if ratio != 1:view.scale(ratio, ratio)
            view.resetCachedContent()
            if view.scene():
                for item in view.scene().items():
                    if hasattr(item,'apply_pen'):item.apply_pen()
                    if isinstance(item,QGraphicsProxyWidget) and item.widget():
                        item.widget().setProperty('editorTheme',self.theme)
                        item.widget().setStyleSheet(appearance_stylesheet(INLINE_STYLE,self.theme))
                view.scene().update()
            view.viewport().update()
        window.refresh_palette_icons()
        self._applied_scale = factor
        # Explicit child styles (source editors) need their own font metrics refreshed.
        for widget in window.findChildren(QWidget):
            if hasattr(widget, 'update_gutter'):
                widget.update_gutter();widget.viewport().update()
        window.layout().activate()


class EditorSettingsDialog(EditorDialog):
    def __init__(self, appearance, parent):
        super().__init__(parent)
        self.appearance = appearance
        self.setObjectName('editorSettings')
        self.setWindowTitle('设置')
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumSize(720, 420)
        self.resize(1040, 680)
        body = QHBoxLayout(self.content)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName('settingsSidebar')
        sidebar.setAttribute(Qt.WA_StyledBackground, True)
        sidebar.setFixedWidth(230)
        navigation = QVBoxLayout(sidebar)
        navigation.setContentsMargins(12, 16, 12, 16)
        navigation.setSpacing(16)
        self.search_field = QLineEdit()
        self.search_field.setObjectName('settingsSearch')
        self.search_field.setPlaceholderText('搜索设置…')
        self.search_field.setAccessibleName('搜索设置')
        self.search_field.setClearButtonEnabled(True)
        self.search_field.installEventFilter(self)
        navigation.addWidget(self.search_field)
        self.categories = QTreeWidget()
        self.categories.setObjectName('settingsCategories')
        self.categories.setAccessibleName('设置分类')
        self.categories.setHeaderHidden(True)
        self.categories.setIndentation(16)
        self.categories.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.category = QTreeWidgetItem(self.categories, ['外观与行为'])
        self.appearance_item = QTreeWidgetItem(self.category, ['外观'])
        self.category.setExpanded(True)
        self.categories.setCurrentItem(self.appearance_item)
        navigation.addWidget(self.categories, 1)
        body.addWidget(sidebar)
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        page = QWidget()
        page.setObjectName('settingsPage')
        page.setAttribute(Qt.WA_StyledBackground, True)
        self.pages.addWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(22)
        breadcrumb = QLabel('外观与行为')
        breadcrumb.setObjectName('muted')
        layout.addWidget(breadcrumb)
        heading = QLabel('外观')
        heading.setObjectName('title')
        layout.addWidget(heading)
        description = QLabel('主题和界面缩放即时生效，设置自动保存。')
        description.setObjectName('muted')
        description.setWordWrap(True)
        layout.addWidget(description)
        self.theme_selector = ChoiceComboBox()
        self.theme_selector.setObjectName('themeSelector')
        self.theme_selector.setAccessibleName('编辑器外观主题')
        self.theme_selector.addItem('深色', 'dark')
        self.theme_selector.addItem('浅色', 'light')
        self.theme_selector.setCurrentIndex(self.theme_selector.findData(appearance.theme))
        self.scale_selector = ChoiceComboBox()
        self.scale_selector.setObjectName('scaleSelector')
        self.scale_selector.setAccessibleName('整体界面缩放')
        for value in sorted({75, 90, 100, 110, 125, 150, 175, 200, appearance.scale}):
            self.scale_selector.addItem(f'{value}%'+('（默认）' if value == 100 else ''), value)
        self.scale_selector.setCurrentIndex(self.scale_selector.findData(appearance.scale))
        self.theme_group = self._setting_group('settingsThemeGroup', '外观主题',
            '选择编辑器的深色或浅色外观。', self.theme_selector)
        self.scale_group = self._setting_group('settingsScaleGroup', '整体界面缩放',
            '同时调整文字、图标、控件和间距。', self.scale_selector)
        layout.addWidget(self.theme_group)
        layout.addWidget(self.scale_group)
        layout.addStretch(1)
        self.empty_page = QWidget()
        self.empty_page.setObjectName('settingsEmpty')
        empty_layout = QVBoxLayout(self.empty_page)
        empty_layout.setContentsMargins(30, 30, 30, 30)
        empty_layout.addStretch(1)
        empty_title = QLabel('没有匹配的设置')
        empty_title.setObjectName('title')
        empty_layout.addWidget(empty_title)
        empty_hint = QLabel('试试“主题”或“缩放”，也可以清空搜索查看全部设置。')
        empty_hint.setObjectName('muted')
        empty_hint.setWordWrap(True)
        empty_layout.addWidget(empty_hint)
        empty_layout.addStretch(2)
        self.pages.addWidget(self.empty_page)
        footer = QWidget(self)
        footer.setObjectName('settingsFooter')
        footer.setAttribute(Qt.WA_StyledBackground, True)
        buttons = QHBoxLayout(footer)
        buttons.setContentsMargins(20, 12, 20, 12)
        buttons.setSpacing(12)
        buttons.addStretch(1)
        self.reset_button = QPushButton('恢复默认')
        self.confirm_button = QPushButton('确认')
        self.confirm_button.setObjectName('settingsConfirm')
        self.confirm_button.setDefault(True)
        for button in (self.reset_button, self.confirm_button):
            button.setMinimumWidth(88)
            buttons.addWidget(button)
        self.reset_button.clicked.connect(self.restore_defaults)
        self.confirm_button.clicked.connect(self.accept)
        self.layout().addWidget(footer)
        self.search_field.textChanged.connect(self.filter_settings)
        self.theme_selector.currentIndexChanged.connect(self.apply_selection)
        self.scale_selector.currentIndexChanged.connect(self.apply_selection)
        appearance.prepare(self)
        self.search_field.setFocus()

    def _setting_group(self, name, title, description, selector):
        group = QWidget()
        group.setObjectName(name)
        column = QVBoxLayout(group)
        column.setContentsMargins(0, 18, 0, 4)
        column.setSpacing(10)
        label = QLabel(title)
        label.setBuddy(selector)
        column.addWidget(label)
        selector.setMaximumWidth(380)
        column.addWidget(selector)
        hint = QLabel(description)
        hint.setObjectName('muted')
        hint.setWordWrap(True)
        column.addWidget(hint)
        return group

    def filter_settings(self, text):
        tokens = text.casefold().split()
        context = '外观与行为 外观 appearance '
        theme = all(token in context+'外观主题 配色 深色 浅色 theme color' for token in tokens)
        scale = all(token in context+'整体界面缩放 比例 字体 图标 大小 scale zoom' for token in tokens)
        self.theme_group.setVisible(theme)
        self.scale_group.setVisible(scale)
        self.category.setHidden(not (theme or scale))
        self.pages.setCurrentIndex(0 if theme or scale else 1)

    def eventFilter(self, watched, event):
        if watched is self.search_field and event.type() == QEvent.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):return True
            if event.key() == Qt.Key_Escape and self.search_field.text():
                self.search_field.clear()
                return True
        return super().eventFilter(watched, event)

    def apply_selection(self):
        self.appearance.change(self.theme_selector.currentData(), self.scale_selector.currentData())
        self.fit_available_screen()

    def restore_defaults(self):
        self.theme_selector.blockSignals(True)
        self.scale_selector.blockSignals(True)
        self.theme_selector.setCurrentIndex(self.theme_selector.findData('dark'))
        self.scale_selector.setCurrentIndex(self.scale_selector.findData(100))
        self.theme_selector.blockSignals(False)
        self.scale_selector.blockSignals(False)
        self.apply_selection()
