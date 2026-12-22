"""Application message dialogs with the shared editor window frame."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialogButtonBox,QHBoxLayout,QLabel,QMessageBox as QtMessageBox,
                              QSizePolicy,QStyle,QVBoxLayout,QWidget)
from .window_chrome import EditorDialog


class EditorMessageBox(EditorDialog):
    StandardButton=QtMessageBox.StandardButton
    Icon=QtMessageBox.Icon
    NoButton=QtMessageBox.NoButton
    Ok=QtMessageBox.Ok
    Save=QtMessageBox.Save
    Discard=QtMessageBox.Discard
    Cancel=QtMessageBox.Cancel
    Yes=QtMessageBox.Yes
    No=QtMessageBox.No
    Close=QtMessageBox.Close
    Question=QtMessageBox.Question
    Information=QtMessageBox.Information
    Warning=QtMessageBox.Warning
    Critical=QtMessageBox.Critical

    def __init__(self,icon,title,text,buttons=Ok,default_button=NoButton,parent=None):
        super().__init__(parent)
        self.setWindowTitle(title);self.setWindowModality(Qt.ApplicationModal)
        self.setMinimumWidth(420)
        layout=QVBoxLayout(self.content);layout.setContentsMargins(24,22,24,20);layout.setSpacing(22)
        message=QHBoxLayout();message.setSpacing(18)
        standard_icons={self.Question:QStyle.SP_MessageBoxQuestion,self.Information:QStyle.SP_MessageBoxInformation,
                        self.Warning:QStyle.SP_MessageBoxWarning,self.Critical:QStyle.SP_MessageBoxCritical}
        if icon in standard_icons:
            symbol=QLabel();symbol.setFixedSize(40,40);symbol.setScaledContents(True)
            symbol.setPixmap(self.style().standardIcon(standard_icons[icon]).pixmap(96,96))
            message.addWidget(symbol,0,Qt.AlignTop)
        self.message_label=QLabel(text);self.message_label.setObjectName('messageText')
        self.message_label.setTextFormat(Qt.PlainText);self.message_label.setWordWrap(True)
        self.message_label.setTextInteractionFlags(Qt.TextSelectableByMouse|Qt.TextSelectableByKeyboard)
        self.message_label.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        message.addWidget(self.message_label,1);layout.addLayout(message)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton(int(buttons)))
        labels={self.Ok:'确定',self.Save:'保存',self.Discard:'不保存',self.Cancel:'取消',
                self.Yes:'是',self.No:'否',self.Close:'关闭'}
        shortcuts={self.Save:'Alt+S',self.Discard:'Alt+D',self.Cancel:'Alt+C',self.Yes:'Alt+Y',self.No:'Alt+N'}
        for button in self.buttons.buttons():
            standard=self.StandardButton(self.buttons.standardButton(button).value)
            if standard in labels:button.setText(labels[standard])
            if standard in shortcuts:button.setShortcut(shortcuts[standard])
            button.setMinimumWidth(72)
        self.buttons.clicked.connect(self._clicked)
        self.footer=QWidget();self.footer.setObjectName('messageFooter')
        self.footer.setAttribute(Qt.WA_StyledBackground,True)
        footer_layout=QHBoxLayout(self.footer);footer_layout.setContentsMargins(24,12,24,20)
        footer_layout.addWidget(self.buttons);self.layout().addWidget(self.footer)
        self._escape_button=self._find_escape()
        default=self.button(default_button) if default_button!=self.NoButton else None
        if default is None:
            default=next((b for b in self.buttons.buttons() if self.buttons.buttonRole(b) in
                          (QDialogButtonBox.AcceptRole,QDialogButtonBox.YesRole)),None)
        if default is not None:
            default.setDefault(True);default.setFocus();default.setObjectName('primary')
        self.resize(520,max(220,min(520,self.content.sizeHint().height()+self.footer.sizeHint().height()+40)))

    def button(self,standard):
        return self.buttons.button(QDialogButtonBox.StandardButton(int(standard)))

    def _find_escape(self):
        buttons=self.buttons.buttons()
        if len(buttons)==1:return self.StandardButton(self.buttons.standardButton(buttons[0]).value)
        if self.button(self.Cancel) is not None:return self.Cancel
        candidates=[button for button in buttons if self.buttons.buttonRole(button) in
                    (QDialogButtonBox.RejectRole,QDialogButtonBox.NoRole)]
        return self.StandardButton(self.buttons.standardButton(candidates[0]).value) if len(candidates)==1 else self.NoButton

    def _clicked(self,button):
        self.done(self.buttons.standardButton(button).value)

    def reject(self):
        if self._escape_button!=self.NoButton:self.done(int(self._escape_button))

    @classmethod
    def _show(cls,icon,parent,title,text,buttons,default_button):
        dialog=cls(icon,title,text,buttons,default_button,parent)
        try:return cls.StandardButton(dialog.exec())
        finally:dialog.deleteLater()

    @classmethod
    def question(cls,parent,title,text,buttons=Yes|No,defaultButton=NoButton):
        return cls._show(cls.Question,parent,title,text,buttons,defaultButton)

    @classmethod
    def information(cls,parent,title,text,buttons=Ok,defaultButton=NoButton):
        return cls._show(cls.Information,parent,title,text,buttons,defaultButton)

    @classmethod
    def warning(cls,parent,title,text,buttons=Ok,defaultButton=NoButton):
        return cls._show(cls.Warning,parent,title,text,buttons,defaultButton)

    @classmethod
    def critical(cls,parent,title,text,buttons=Ok,defaultButton=NoButton):
        return cls._show(cls.Critical,parent,title,text,buttons,defaultButton)

    def showEvent(self,event):
        super().showEvent(event)
        self.layout().activate()
        # The shared frame applies UI scale before measuring the message content.
        self.resize(self.width(),max(self.height(),min(600,self.content.sizeHint().height()+self.title_bar.height()+self.footer.sizeHint().height())))
        self.fit_available_screen()
