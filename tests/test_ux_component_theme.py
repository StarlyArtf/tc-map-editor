import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QPixmap,QPainter,QColor,QPen
from PySide6.QtWidgets import QApplication,QStyleOptionGraphicsItem
from tclevel.project import Project
from tclevel.circuit import CircuitDocument
from tclevel.ui.native_canvas import NativeCircuitView
from tclevel.ui.workbench import MainWindow


class ComponentThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.windows=[]
        self.source=QImage(48,32,QImage.Format_RGBA8888);self.source.fill(Qt.transparent)
        painter=QPainter(self.source);painter.setBrush(QColor('red'));painter.setPen(QPen(QColor('green'),2))
        painter.drawRect(4,4,40,24);painter.fillRect(18,12,12,8,QColor('blue'));painter.end()
        self.source.save(str(self.root/'com_and_bit.png'))

    def tearDown(self):
        for window in self.windows:
            if isinstance(window,MainWindow):window.discard_on_close=True
            window.close();window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()

    def test_light_sprite_has_light_body_dark_text_and_preserves_alpha(self):
        for level in (False,True):
            image=NativeCircuitView._sprite_theme(QPixmap.fromImage(self.source),level,theme='light').toImage()
            self.assertGreater(image.pixelColor(10,10).lightness(),180)
            self.assertLess(image.pixelColor(22,15).lightness(),100)
            self.assertLess(image.pixelColor(4,10).lightness(),170)
            self.assertEqual(image.size(),self.source.size())
            for y in range(image.height()):
                for x in range(image.width()):
                    self.assertEqual(image.pixelColor(x,y).alpha(),self.source.pixelColor(x,y).alpha())

    def test_sprite_cache_follows_theme_and_restores_original_dark_colors(self):
        view=NativeCircuitView();self.windows.append(view);view.set_sprite_directory(self.root)
        dark=view.sprite_pixmap('com_and_bit').toImage()
        view.setProperty('editorTheme','light');light=view.sprite_pixmap('com_and_bit').toImage()
        self.assertNotEqual(dark,light)
        self.assertGreater(light.pixelColor(10,10).lightness(),180)
        view.setProperty('editorTheme','dark')
        self.assertEqual(view.sprite_pixmap('com_and_bit').toImage(),dark)

    def test_level_node_label_preserves_transparent_sprite_padding(self):
        source=QImage(96,96,QImage.Format_RGBA8888);source.fill(Qt.transparent)
        painter=QPainter(source);painter.fillRect(28,28,40,40,QColor('red'));painter.end()
        source.save(str(self.root/'com_deleted_4.png'))
        document=CircuitDocument();component=document.add(41,0,0,allow_unknown=True,user_label='Level')
        view=NativeCircuitView();self.windows.append(view);view.set_sprite_directory(self.root);view.load_document(document)
        node=view.nodes[component.permanent_id]
        for theme in ('dark','light'):
            view.setProperty('editorTheme',theme)
            self.assertEqual(self.render_node(node).pixelColor(70,80).alpha(),0,theme)

    def workbench(self,project=None):
        window=MainWindow(settings_path=self.root/'session.json');self.windows.append(window)
        window.load_project(project if project is not None else Project.create_blank(self.root/'project'))
        window.show();self.app.processEvents();return window

    def test_blank_project_loads_game_shapes_in_palette_placement_and_canvas(self):
        steam=self.root/'Program Files/Steam';sprites=steam/'steamapps/common/Turing Complete/asset/component_sprites'
        sprites.mkdir(parents=True);self.source.save(str(sprites/'com_and_bit.png'))
        project=Project.create_blank(self.root/'project')
        with patch.dict(os.environ,{'PROGRAMFILES(X86)':str(steam.parent)}),patch('winreg.OpenKey',side_effect=OSError):
            os.environ.pop('TC_GAME_DIR',None)
            os.environ.pop('TC_TEST_GAME',None)
            window=self.workbench(project)
        view=window.circuit_view
        self.assertEqual(view.sprite_directory,sprites.resolve())
        self.assertFalse(view.sprite_pixmap('com_and_bit').isNull())
        document=window.current_document.circuit;component=document.add(4,0,0)
        view.rebuild();view.begin_placement(4)
        self.assertFalse(view.nodes[component.permanent_id].sprite.isNull())
        self.assertFalse(view.placement_ghost.sprite.isNull())
        row=next(window.palette.item(i) for i in range(window.palette.count()) if window.palette.item(i).data(Qt.UserRole)==4)
        self.assertEqual(row.icon().pixmap(84,58).toImage().pixelColor(30,20),view.sprite_pixmap('com_and_bit').toImage().pixelColor(10,10))

    def test_blank_project_uses_explicit_compiler_game_before_auto_discovery(self):
        game=self.root/'chosen-game';sprites=game/'asset/component_sprites';sprites.mkdir(parents=True)
        self.source.save(str(sprites/'com_and_bit.png'))
        project=Project.create_blank(self.root/'project');project.config['compiler_game']=str(game)
        with patch('tclevel.catalog.installed_game_directories',return_value=iter(())):
            window=self.workbench(project)
        self.assertEqual(window.circuit_view.sprite_directory,sprites.resolve())
        self.assertFalse(window.circuit_view.sprite_pixmap('com_and_bit').isNull())

    def render_node(self,node):
        image=QImage(200,160,QImage.Format_ARGB32);image.fill(Qt.transparent)
        painter=QPainter(image);painter.translate(100,80)
        node.paint(painter,QStyleOptionGraphicsItem());painter.end();return image

    def test_live_theme_updates_placed_and_preview_sprites_without_rebuilding(self):
        window=self.workbench();view=window.circuit_view;document=window.current_document.circuit
        component=document.add(4,0,0);view.set_sprite_directory(self.root)
        view.select_ids([component.permanent_id]);view.begin_placement(4)
        node=view.nodes[component.permanent_id];ghost=view.placement_ghost
        before=self.render_node(node);preview_before=self.render_node(ghost)
        state=(document.data.signature(),len(document.history),len(document.future),document.dirty)
        window.appearance.change('light',100);self.app.processEvents()
        self.assertIs(view.nodes[component.permanent_id],node);self.assertIs(view.placement_ghost,ghost)
        self.assertTrue(node.isSelected());self.assertEqual(view.placement_kind,4)
        self.assertGreater(self.render_node(node).pixelColor(87,75).lightness(),180)
        self.assertNotEqual(self.render_node(ghost),preview_before)
        window.appearance.change('dark',100);self.app.processEvents()
        self.assertEqual(self.render_node(node),before)
        self.assertEqual((document.data.signature(),len(document.history),len(document.future),document.dirty),state)

    def test_palette_icons_update_in_place_for_sprites_and_fallbacks(self):
        window=self.workbench();window.circuit_view.set_sprite_directory(self.root)
        window.palette_icon_cache.clear();window.fill_palette()
        row=next(window.palette.item(i) for i in range(window.palette.count()) if window.palette.item(i).data(Qt.UserRole)==4)
        fallback=next(window.palette.item(i) for i in range(window.palette.count()) if window.palette.item(i).data(Qt.UserRole)==2)
        window.palette.setCurrentItem(row)
        before=row.icon().pixmap(84,58).toImage();fallback_before=fallback.icon().pixmap(84,58).toImage()
        window.appearance.change('light',100);self.app.processEvents()
        self.assertIs(window.palette.currentItem(),row)
        self.assertNotEqual(row.icon().pixmap(84,58).toImage(),before)
        self.assertNotEqual(fallback.icon().pixmap(84,58).toImage(),fallback_before)
        window.appearance.change('dark',100);self.app.processEvents()
        self.assertEqual(row.icon().pixmap(84,58).toImage(),before)
