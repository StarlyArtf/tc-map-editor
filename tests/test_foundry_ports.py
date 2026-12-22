import copy
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from tclevel.circuit import CircuitDocument,CircuitError
from tclevel.codec import Wire,decode_circuit,encode_circuit
from tclevel.exporting import export_campaign
from tclevel.metadata import MetaDocument
from tclevel.project import Project,ProjectError
from tclevel.ui.workbench import MainWindow


class FoundryPortCircuitTests(unittest.TestCase):
    def test_conversion_preserves_connected_pin_and_all_saved_attributes_at_every_rotation(self):
        for kind,target,width in ((60,106,1),(61,106,8),(68,58,1),(69,58,32)):
            for rotation in range(4):
                with self.subTest(kind=kind,rotation=rotation):
                    doc=CircuitDocument();c=doc.add(kind,12,18,rotation=rotation,word_size=width,
                        user_label='signal',custom_string='label',settings=[7,99],is_immutable=True)
                    old_pin=doc.catalog.pins(c)[0];point=(old_pin.x,old_pin.y)
                    doc.data.wires=[Wire(points=[point,(point[0]+8,point[1])]),
                                    Wire(points=[(point[0],point[1]-4),(point[0],point[1]+4)])]
                    before=copy.deepcopy(doc.data);history=len(doc.history)
                    self.assertTrue(hasattr(doc,'set_port_foundry'),'端口需要可转工坊的切换入口')
                    self.assertTrue(doc.set_port_foundry(c.permanent_id,True))
                    changed=doc.component(c.permanent_id);new_pin=doc.catalog.pins(changed)[0]
                    self.assertEqual(changed.kind,target);self.assertEqual(changed.word_size,width)
                    self.assertEqual((new_pin.x,new_pin.y),point);self.assertEqual(new_pin.direction,old_pin.direction)
                    self.assertEqual(doc.data.wires,before.wires)
                    for name in ('permanent_id','user_label','custom_string','rotation','settings','is_immutable'):
                        self.assertEqual(getattr(changed,name),getattr(before.components[0],name))
                    self.assertEqual(len(doc.history),history+1)
                    saved=decode_circuit(encode_circuit(doc.data));self.assertEqual(saved.components[0].kind,target)
                    doc.undo();self.assertEqual(doc.data.signature(),before.signature())
                    doc.redo();self.assertEqual(doc.component(c.permanent_id).kind,target)

    def test_conversion_back_keeps_width_and_wire_anchor(self):
        for kind,width,target in ((106,1,60),(106,8,61),(58,1,68),(58,64,69)):
            with self.subTest(kind=kind,width=width):
                doc=CircuitDocument();c=doc.add(kind,10,20,word_size=width)
                p=doc.catalog.pins(c)[0];self.assertTrue(hasattr(doc,'set_port_foundry'))
                doc.set_port_foundry(c.permanent_id,False)
                self.assertEqual(c.kind,target);self.assertEqual(c.word_size,width)
                new=doc.catalog.pins(c)[0];self.assertEqual((new.x,new.y),(p.x,p.y))

    def test_switching_unchanged_mode_does_not_create_undo_entry(self):
        doc=CircuitDocument();c=doc.add(106,0,0);history=len(doc.history)
        self.assertTrue(hasattr(doc,'set_port_foundry'))
        self.assertFalse(doc.set_port_foundry(c.permanent_id,True));self.assertEqual(len(doc.history),history)

    def test_unsupported_component_is_rejected_without_changing_board(self):
        doc=CircuitDocument();c=doc.add(4,0,0);before=copy.deepcopy(doc.data)
        self.assertTrue(hasattr(doc,'set_port_foundry'))
        with self.assertRaises(CircuitError):doc.set_port_foundry(c.permanent_id,True)
        self.assertEqual(doc.data.signature(),before.signature())

    def test_new_convertible_word_ports_default_to_eight_bits(self):
        doc=CircuitDocument()
        self.assertEqual([doc.add(kind,0,0).word_size for kind in (106,58)],[8,8])


class FoundryPortUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.project=Project.create_blank(self.root/'project');self.project.create_level('lesson','Lesson')
        self.window=MainWindow(settings_path=self.root/'session.json')
        self.window.load_project(self.project,active_level='lesson');self.window.show();self.app.processEvents()
        self.doc=self.window.current_document.circuit
    def tearDown(self):
        self.window.discard_on_close=True;self.window.close();self.window.deleteLater()
        self.app.processEvents();self.tmp.cleanup()
    def select(self,c):
        self.window.circuit_view.rebuild();self.window.circuit_view.select_ids([c.permanent_id])
        self.window.inspect_component([c.permanent_id]);self.app.processEvents()

    def test_setting_foundry_name_automatically_converts_existing_ports(self):
        c=self.doc.add(61,10,20,word_size=2,user_label='state',is_immutable=True);self.select(c)
        field=self.window.properties.solution_transfer.foundry
        field.setFocus();QTest.keyClicks(field,'FSM/Cycle');self.app.processEvents()
        self.assertEqual(self.doc.component(c.permanent_id).kind,106)
        self.assertTrue(self.window.save_all())
        saved=decode_circuit(self.project.read_file('lesson','circuit.data')).components[0]
        self.assertEqual((saved.kind,saved.user_label,saved.word_size,saved.is_immutable),(106,'state',2,True))
        self.window.undo();self.app.processEvents()
        self.assertEqual(self.doc.component(c.permanent_id).kind,61)

    def test_existing_input_and_output_are_both_automatic_without_a_manual_switch(self):
        a=self.doc.add(69,10,10,word_size=8);b=self.doc.add(61,20,10,word_size=8)
        gate=self.doc.add(4,30,10);self.select(a)
        field=self.window.properties.solution_transfer.foundry
        field.setFocus();QTest.keyClicks(field,'FSM/Cycle');self.app.processEvents();self.select(b)
        self.assertEqual(self.doc.component(a.permanent_id).kind,58);self.assertEqual(self.doc.component(b.permanent_id).kind,106)
        from PySide6.QtWidgets import QCheckBox
        self.assertFalse(any('转为工坊' in c.text() for c in self.window.component_properties.findChildren(QCheckBox)))

    def test_io_palette_uses_unified_ports_and_new_placement_follows_foundry_setting(self):
        self.window.current_document.set_metadata('copy_solution_to_foundry','FSM/Cycle');self.window.metadata_changed()
        self.window.palette_group.setCurrentIndex(3);self.window.palette_search.setText('关卡输入')
        self.app.processEvents()
        kinds={self.window.palette.item(i).data(Qt.UserRole) for i in range(self.window.palette.count())}
        self.assertIn(61,kinds);self.assertNotIn(106,kinds)
        row=next(self.window.palette.item(i) for i in range(self.window.palette.count()) if self.window.palette.item(i).data(Qt.UserRole)==61)
        self.window.place_component_from_keyboard(row);self.app.processEvents()
        self.assertEqual(self.doc.data.components[-1].kind,106)

    def test_clearing_foundry_field_restores_selected_ports_and_new_placement(self):
        a=self.doc.add(61,10,20,word_size=8,user_label='signal');b=self.doc.add(69,30,20,word_size=8)
        self.doc.connect((a.permanent_id,'out',0),(b.permanent_id,'in',0))
        initial=copy.deepcopy(self.doc.data.signature());self.select(a)
        field=self.window.properties.solution_transfer.foundry
        field.setFocus();QTest.keyClicks(field,'FSM/Cycle');self.app.processEvents()
        self.assertEqual([c.kind for c in self.doc.data.components],[106,58])
        field.selectAll();QTest.keyClick(field,Qt.Key_Backspace);self.app.processEvents()
        self.assertEqual(self.doc.data.signature(),initial)
        self.assertEqual(self.window.inspected_component_id,a.permanent_id)
        self.assertTrue(self.window.save_all())
        self.assertEqual([c.kind for c in decode_circuit(self.project.read_file('lesson','circuit.data')).components],[61,69])
        self.assertEqual(self.doc.add(61,50,20).kind,61)


class FoundryPortExportTests(unittest.TestCase):
    def test_export_automatically_converts_ports_when_copy_to_foundry_is_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);project=Project.create_blank(root/'project');project.create_level('lesson','Lesson')
            meta=MetaDocument.parse(project.read_file('lesson','meta.txt').decode());meta.set('no_controls',True)
            meta.set('copy_solution_to_foundry','FSM/Handshake')
            project.write_file('lesson','meta.txt',meta.render().encode())
            circuit=CircuitDocument();c=circuit.add(61,0,0,user_label='start',word_size=1)
            project.write_file('lesson','circuit.data',encode_circuit(circuit.data))
            target=export_campaign(project,root/'good')
            self.assertEqual(decode_circuit((target/'lesson/circuit.data').read_bytes()).components[0].kind,106)
            self.assertEqual(decode_circuit(project.read_file('lesson','circuit.data')).components[0].kind,61)


if __name__=='__main__':unittest.main()
