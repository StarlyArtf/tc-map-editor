"""Native BBCode insertion tools; the dialogue remains plain source text."""
import re
from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QColor,QIcon,QPixmap,QTextCursor
from PySide6.QtWidgets import QWidget,QHBoxLayout,QVBoxLayout,QPushButton,QToolButton,QMenu,QLabel,QPlainTextEdit,QColorDialog,QDialogButtonBox,QDialog
from shiboken6 import isValid
from .window_chrome import EditorDialog

GAME_COLORS=[('蓝色','#66ccff'),('绿色','#66ff99'),('黄色','#ffe666'),('橙色','#E49F44'),('红色','#E5787D'),('紫色','#9966ff'),('灰色','#bbbbbb'),('白色','#ffffff')]

def format_region(text,start,end,tag):
    """Replace complete same-family formatting without changing other tags."""
    family={'color'} if tag.startswith('color=') else {'left','center','right'} if tag in {'left','center','right'} else set()
    pairs=[];stack=[]
    for token in re.finditer(r'\[(/?)(color|left|center|right)(=[^\]\r\n]+)?\]',text):
        closing,name,attribute=token.groups()
        if name not in family:continue
        if not closing:
            if (name=='color')!=bool(attribute):continue
            stack.append(token)
        elif not attribute and stack and stack[-1].group(2)==name:
            pairs.append((stack.pop(),token))
    # The toolbar leaves the inner text selected after applying a format.
    # Include enclosing tags only when that entire inner range is selected.
    while True:
        outer=next(((opening,closing) for opening,closing in pairs if opening.end()==start and closing.start()==end),None)
        if outer is None:break
        start,end=outer[0].start(),outer[1].end()
    remove=sorted((token.start(),token.end()) for opening,closing in pairs
                  if start<=opening.start() and closing.end()<=end for token in (opening,closing))
    parts=[];position=start
    for left,right in remove:parts.append(text[position:left]);position=right
    parts.append(text[position:end])
    return start,end,''.join(parts)

class DialogueTextEdit(QPlainTextEdit):
    activated=Signal(object)
    def __init__(self,parent=None):
        super().__init__(parent)
        # Track the user's editing target independently of incidental focus
        # changes while moving the pointer toward the toolbar.
        self.selectionChanged.connect(lambda:self.activated.emit(self))
    def focusInEvent(self,event):
        super().focusInEvent(event)
        if event.reason() in (Qt.TabFocusReason,Qt.BacktabFocusReason,Qt.ShortcutFocusReason):
            self.activated.emit(self)
    def mousePressEvent(self,event):
        super().mousePressEvent(event);self.activated.emit(self)
    def keyPressEvent(self,event):
        self.activated.emit(self);super().keyPressEvent(event)

class TextColorDialog(EditorDialog):
    def __init__(self,color,parent=None):
        super().__init__(parent);self.setWindowTitle('文字颜色');self.resize(620,490)
        layout=QVBoxLayout(self.content)
        self.picker=QColorDialog(QColor(color),self.content)
        self.picker.setOptions(QColorDialog.DontUseNativeDialog|QColorDialog.NoButtons)
        self.picker.setWindowFlags(Qt.Widget);layout.addWidget(self.picker)
        self.picker.rejected.connect(self.reject)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('确认');buttons.button(QDialogButtonBox.Cancel).setText('取消')
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);self.layout().addWidget(buttons)

class DialogueFormatTools(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.editor=None;self.buttons={};self.last_color='#66ccff';self.color_dialog=None
        layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.addWidget(QLabel('格式：'))
        for tag,title in [('b','加粗'),('left','左对齐'),('center','居中'),('right','右对齐')]:
            button=QPushButton(title);button.setFocusPolicy(Qt.NoFocus);button.setToolTip(f'插入 [{tag}]…[/{tag}]')
            button.clicked.connect(lambda checked=False,key=tag:self.wrap(key));self.buttons[tag]=button;layout.addWidget(button)
        self.color_button=QToolButton();self.color_button.setText('文字颜色');self.color_button.setPopupMode(QToolButton.InstantPopup)
        self.color_button.setFocusPolicy(Qt.NoFocus);menu=QMenu(self.color_button)
        for title,color in GAME_COLORS:
            swatch=QPixmap(16,16);swatch.fill(QColor(color));action=menu.addAction(QIcon(swatch),f'{title}  {color}')
            action.triggered.connect(lambda checked=False,value=color:self.apply_color(value))
        menu.addSeparator();menu.addAction('自定义颜色…',self.choose_color)
        self.color_button.setMenu(menu);layout.addWidget(self.color_button);layout.addStretch();self.setEnabled(False)
    def bind_editor(self,editor):
        self.editor=editor;self.setEnabled(bool(editor and isValid(editor) and not editor.isReadOnly()))
    def target(self):
        return self.editor if self.editor is not None and isValid(self.editor) and not self.editor.isReadOnly() else None
    def wrap(self,tag):
        editor=self.target()
        if editor is None:return
        cursor=editor.textCursor();text=editor.toPlainText();encoded=text.encode('utf-16-le')
        start=len(encoded[:cursor.selectionStart()*2].decode('utf-16-le'));end=len(encoded[:cursor.selectionEnd()*2].decode('utf-16-le'))
        start,end,selected=format_region(text,start,end,tag)
        start=len(text[:start].encode('utf-16-le'))//2;end=len(text[:end].encode('utf-16-le'))//2
        cursor.setPosition(start);cursor.setPosition(end,QTextCursor.KeepAnchor)
        opening=f'[{tag}]';closing=f'[/{tag.split("=",1)[0]}]'
        cursor.beginEditBlock();cursor.insertText(opening+selected+closing);cursor.endEditBlock()
        # QTextCursor positions are UTF-16 offsets, including for emoji.
        cursor.setPosition(start+len(opening))
        if selected:cursor.setPosition(start+len(opening)+len(selected.encode('utf-16-le'))//2,QTextCursor.KeepAnchor)
        editor.setTextCursor(cursor);editor.setFocus()
    def apply_color(self,color):
        value=QColor(color)
        if not value.isValid():return
        self.last_color=value.name();self.wrap('color='+self.last_color)
    def choose_color(self):
        editor=self.target()
        if editor is None:return
        cursor=QTextCursor(editor.textCursor())
        if self.color_dialog is None:self.color_dialog=TextColorDialog(self.last_color,self)
        dialog=self.color_dialog;dialog.picker.setCurrentColor(QColor(self.last_color));dialog.picker.show()
        if dialog.exec()==QDialog.Accepted and self.target() is editor:
            editor.setTextCursor(cursor);self.apply_color(dialog.picker.currentColor())
