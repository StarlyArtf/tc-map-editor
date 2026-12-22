import re
from difflib import SequenceMatcher
from PySide6.QtCore import Qt, QRect, QSize
from PySide6.QtGui import QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QWidget, QTextEdit
from .theme import theme_color


class SimplexHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.rules=[]
        for pattern,color in [
            (r'\b(def|dot|var|let|const|type|Struct|Enum|return|if|else|while|for|in|case|switch|break|continue|pass|true|false|None|import|extern|call_conv)\b','#cc7832'),
            (r'\b(Int|Bool|Str|Arr|U\d+|S\d+|Input|Output|TestResult|[A-Z][a-z][A-Za-z0-9_]*)\b','#b48ead'),
            (r'\b\d+\b','#dcbd85'),(r'"[^"\\]*(?:\\.[^"\\]*)*"|`[^`]*`','#a7c899'),
            (r'//.*','#758b9f')]:
            self.rules.append((re.compile(pattern),self._format(color)))
        self.function_definition=re.compile(r'\bdef\s+([A-Za-z_]\w*)')
        self.function_call=re.compile(r'\b([A-Za-z_]\w*)\s*(?:<[^>\n]+>)?\s*(?=\()')
        self.function_format=self._format('#56a8f5')
        self.keywords={'def','dot','var','let','const','type','Struct','Enum','return','if','else','while','for','in','case','switch','break','continue','pass','true','false','None','import','extern','call_conv'}
        self.theme='dark'

    def set_theme(self,theme):
        if self.theme!=theme:self.theme=theme;self.rehighlight()

    def themed(self,fmt):
        if self.theme=='dark':return fmt
        result=QTextCharFormat(fmt)
        result.setForeground(theme_color(fmt.foreground().color(),theme=self.theme))
        return result

    @staticmethod
    def _format(color):
        result=QTextCharFormat();result.setForeground(QColor(color));return result

    def highlightBlock(self,text):
        for match in self.function_definition.finditer(text):self.setFormat(match.start(1),len(match.group(1)),self.themed(self.function_format))
        for match in self.function_call.finditer(text):
            name=match.group(1)
            if name not in self.keywords and not name[0].isupper():self.setFormat(match.start(1),len(name),self.themed(self.function_format))
        for pattern,fmt in self.rules:
            for match in pattern.finditer(text):self.setFormat(match.start(),match.end()-match.start(),self.themed(fmt))


class LineArea(QWidget):
    def __init__(self,editor):super().__init__(editor);self.editor=editor
    def sizeHint(self):return QSize(self.editor.gutter_width(),0)
    def paintEvent(self,event):self.editor.paint_gutter(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setFont(QFont('Cascadia Mono',11))
        self.setStyleSheet('QPlainTextEdit { font-family: "Cascadia Mono", "Consolas"; font-size: 13px; }')
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(' ')*4)
        self.gutter=LineArea(self)
        self.blockCountChanged.connect(self.update_gutter)
        self.updateRequest.connect(self.update_area)
        self.cursorPositionChanged.connect(self.highlight_line)
        self.highlighter=SimplexHighlighter(self.document())
        self.error_lines=set()
        self.update_gutter();self.highlight_line()

    def replace_preserving_view(self,text):
        text=text.replace('\r\n','\n').replace('\r','\n')
        old=self.toPlainText()
        if old==text:return
        if not old:self.setPlainText(text);return
        cursor=self.textCursor();horizontal=self.horizontalScrollBar().value()
        top=self.firstVisibleBlock().position()
        # Align complete lines before mapping a changed line. Character-level
        # popularity heuristics lose identifiers in otherwise repetitive source.
        old_lines,new_lines=old.splitlines(keepends=True),text.splitlines(keepends=True)
        def offsets(lines):
            result=[0]
            for line in lines:result.append(result[-1]+len(line))
            return result
        old_offsets,new_offsets=offsets(old_lines),offsets(new_lines)
        opcodes=[(tag,old_offsets[a],old_offsets[b],new_offsets[c],new_offsets[d]) for tag,a,b,c,d in SequenceMatcher(None,old_lines,new_lines,autojunk=False).get_opcodes()]
        def replaced_position(index,a,b,c,d):
            before,after=old[a:b],text[c:d];limit=min(len(before),len(after));prefix=0
            while prefix<limit and before[prefix]==after[prefix]:prefix+=1
            suffix=0
            while suffix<limit-prefix and before[-suffix-1]==after[-suffix-1]:suffix+=1
            relative=index-a
            if relative<=prefix:return c+relative
            if relative>=len(before)-suffix:return d-(len(before)-relative)
            return c+prefix+min(relative-prefix,len(after)-prefix-suffix)
        def map_position(position):
            # Qt cursor offsets count UTF-16 units; the diff uses Python characters.
            index=len(old.encode('utf-16-le')[:position*2].decode('utf-16-le',errors='ignore'))
            mapped=len(text)
            for tag,a,b,c,d in opcodes:
                if a<=index<b or (tag=='insert' and index==a):
                    mapped=c+index-a if tag=='equal' else d if tag=='insert' else replaced_position(index,a,b,c,d);break
            return len(text[:mapped].encode('utf-16-le'))//2
        anchor,position,top=map_position(cursor.anchor()),map_position(cursor.position()),map_position(top)
        self.setPlainText(text);cursor=self.textCursor()
        cursor.setPosition(anchor);cursor.setPosition(position,QTextCursor.KeepAnchor);self.setTextCursor(cursor)
        self.verticalScrollBar().setValue(self.document().findBlock(top).blockNumber())
        self.horizontalScrollBar().setValue(horizontal)

    def gutter_width(self):return 18+self.fontMetrics().horizontalAdvance('9')*max(2,len(str(self.blockCount())))
    def update_gutter(self,*args):self.setViewportMargins(self.gutter_width(),0,0,0)
    def update_area(self,rect,dy):
        if dy:self.gutter.scroll(0,dy)
        else:self.gutter.update(0,rect.y(),self.gutter.width(),rect.height())
    def resizeEvent(self,event):
        super().resizeEvent(event)
        r=self.contentsRect();self.gutter.setGeometry(QRect(r.left(),r.top(),self.gutter_width(),r.height()))
    def paint_gutter(self,event):
        p=QPainter(self.gutter);p.fillRect(event.rect(),theme_color('#1c2937',self));p.setFont(self.font())
        block=self.firstVisibleBlock();number=block.blockNumber();top=round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        while block.isValid() and top<=event.rect().bottom():
            height=round(self.blockBoundingRect(block).height())
            if block.isVisible():
                p.setPen(theme_color('#ff7777' if number+1 in self.error_lines else '#6d829b',self))
                p.drawText(0,top,self.gutter.width()-9,self.fontMetrics().height(),Qt.AlignRight,str(number+1))
            top+=height;block=block.next();number+=1
    def highlight_line(self):
        selections=[]
        for line in sorted(self.error_lines):
            block=self.document().findBlockByNumber(line-1)
            if not block.isValid():continue
            selection=QTextEdit.ExtraSelection();selection.format.setBackground(theme_color('#5a252b',self))
            selection.format.setProperty(QTextCharFormat.FullWidthSelection,True)
            selection.cursor=QTextCursor(block);selection.cursor.clearSelection();selections.append(selection)
        current=self.textCursor().blockNumber()+1
        if current not in self.error_lines:
            selection=QTextEdit.ExtraSelection();selection.format.setBackground(theme_color('#233246',self))
            selection.format.setProperty(QTextCharFormat.FullWidthSelection,True)
            selection.cursor=self.textCursor();selection.cursor.clearSelection();selections.append(selection)
        self.setExtraSelections(selections)
    def set_error_lines(self,lines):
        values={int(line) for line in lines if int(line)>0}
        if values==self.error_lines:return
        self.error_lines=values;self.highlight_line();self.gutter.update()
    def error_line_numbers(self):return set(self.error_lines)
    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Tab:self.insertPlainText('    ')
        elif event.key()==Qt.Key_Return:
            cursor=self.textCursor();text=cursor.block().text();indent=re.match(r'\s*',text).group()
            if text.rstrip().endswith('{'):indent+='    '
            super().keyPressEvent(event);self.insertPlainText(indent)
        else:super().keyPressEvent(event)
