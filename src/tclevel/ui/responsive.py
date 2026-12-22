"""Keep dense desktop tool rows reachable at narrow window widths."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame,QScrollArea,QSizePolicy,QWidget


def toolbar_separator():
    line=QFrame();line.setObjectName('toolbarSeparator');line.setFrameShape(QFrame.VLine);line.setFrameShadow(QFrame.Plain)
    return line


def scrollable_toolbar(content):
    if not isinstance(content,QWidget):
        widget=QWidget();widget.setLayout(content);content=widget
    scroll=QScrollArea();scroll.setFrameShape(QFrame.NoFrame);scroll.setWidgetResizable(True)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    scroll.setMinimumWidth(0);scroll.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
    scroll.setWidget(content);scroll.setFixedHeight(content.sizeHint().height()+18)
    scroll.setAccessibleName('工具栏；窗口较窄时可横向滚动，Tab 可逐项访问')
    return scroll
