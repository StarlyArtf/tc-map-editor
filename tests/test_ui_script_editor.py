import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtWidgets import QApplication
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.ui.script_editor import ScriptEditor
from tclevel.ui.script import CodeEditor

class ScriptEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_second_file_find_replace_and_unsaved_buffers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'source/main').mkdir(parents=True);(root/'source/main/meta.txt').write_text('title = "Main"',encoding='utf-8')
            project=Project.create(root/'source',root/'project');project.create_level('a','A');level=Workspace(project).document('a')
            editor=ScriptEditor();editor.load_document(level)
            editor.create_script('second.si');editor.editor.setPlainText('var alpha = 1\n')
            editor.find_field.setText('alpha');editor.replace_field.setText('beta');editor.replace_all()
            self.assertEqual(level.text_document('second.si').text,'var beta = 1\n');self.assertTrue(level.dirty)
            editor.open_file('test.si');editor.open_file('second.si');self.assertIn('beta',editor.editor.toPlainText());editor.close()


class SimplexHighlightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor=CodeEditor();self.editor.setPlainText(
            'def get_input(cycle: Int) Input {\n'
            '    helper(Point)\n'
            '    return pass\n'
            '}\n'
            'var message = "get_input Int helper"\n'
            '// Int get_input helper\n'
        )
        self.editor.highlighter.rehighlight();self.app.processEvents()

    def tearDown(self):self.editor.close()

    def color_at(self,line,needle,offset=0):
        block=self.editor.document().findBlockByNumber(line-1);index=block.text().index(needle)+offset
        for item in block.layout().formats():
            if item.start<=index<item.start+item.length:return item.format.foreground().color().name()
        return None

    def test_clion_roles_use_orange_keywords_blue_functions_and_purple_types(self):
        self.assertEqual(self.color_at(1,'def'),'#cc7832')
        self.assertEqual(self.color_at(1,'get_input'),'#56a8f5')
        self.assertEqual(self.color_at(1,'Int'),'#b48ead')
        self.assertEqual(self.color_at(1,'Input'),'#b48ead')
        self.assertEqual(self.color_at(2,'helper'),'#56a8f5')
        self.assertEqual(self.color_at(2,'Point'),'#b48ead')
        self.assertEqual(self.color_at(3,'return'),'#cc7832')

    def test_comments_and_strings_keep_their_own_color_inside_semantic_words(self):
        self.assertEqual(self.color_at(5,'get_input'),'#a7c899')
        self.assertEqual(self.color_at(5,'Int'),'#a7c899')
        self.assertEqual(self.color_at(6,'get_input'),'#758b9f')
        self.assertEqual(self.color_at(6,'Int'),'#758b9f')

    def test_uppercase_constant_is_not_mistaken_for_a_type(self):
        self.editor.setPlainText('type Point Struct { x: Int }\nconst OFF = 0\nvar x: Point\n')
        self.editor.highlighter.rehighlight();self.app.processEvents()
        self.assertEqual(self.color_at(1,'Point'),'#b48ead')
        self.assertNotEqual(self.color_at(2,'OFF'),'#b48ead')
        self.assertEqual(self.color_at(3,'Point'),'#b48ead')

    def test_generic_function_call_uses_blue_and_its_type_argument_uses_purple(self):
        self.editor.setPlainText('var value = convert<U8>(1)\n')
        self.editor.highlighter.rehighlight();self.app.processEvents()
        self.assertEqual(self.color_at(1,'convert'),'#56a8f5')
        self.assertEqual(self.color_at(1,'U8'),'#b48ead')

