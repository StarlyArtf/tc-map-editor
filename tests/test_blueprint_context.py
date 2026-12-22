import unittest
from tclevel.codec import CircuitData,Component
from tclevel.host_context import describe_io
from tclevel.simplex import build_context
from tclevel.ui_layout import UILayoutDocument
from tclevel.blueprint.context import build_blueprint_context

def board():
    return CircuitData(components=[Component(61,0,0,permanent_id=1,user_label='A',word_size=8),
        Component(61,2,0,permanent_id=2,user_label='B',word_size=8),
        Component(69,4,0,permanent_id=3,user_label='Result',word_size=8)])

class BlueprintContextTests(unittest.TestCase):
    def test_host_and_blueprint_fields_identical(self):
        b=board();io=describe_io(b);ctx=build_blueprint_context('main',b,UILayoutDocument.parse(''))
        self.assertEqual(io,ctx.io)
        self.assertEqual([(f.name,f.width) for f in io.inputs],[('a',8),('b',8)])
        host=build_context(b)
        for f in io.inputs+io.outputs:self.assertIn(f'{f.name}: U{f.width}',host)
        self.assertIn('result_is_z: Bool',host)
    def test_names_widths_and_extra_fields(self):
        b=board();b.components[0].user_label='';b.components[0].kind=60
        b.components[1].word_size=64;b.components[2].kind=70
        io=describe_io(b)
        self.assertEqual((io.inputs[0].name,io.inputs[0].width),('input',1))
        self.assertEqual(io.inputs[1].width,64)
        self.assertEqual(io.outputs[0].extras,('is_z','enabled'))
        b.components[1].word_size=65
        with self.assertRaises(ValueError):describe_io(b)
    def test_normalized_name_conflict(self):
        b=board();b.components[0].user_label='A B';b.components[1].user_label='a_b'
        with self.assertRaises(ValueError):describe_io(b)
    def test_ui_binding_uses_export_id_not_parse_uid(self):
        ui=UILayoutDocument.parse('[table id="values"]\n"a", "b"\n[/table]')
        ctx=build_blueprint_context('main',board(),ui)
        self.assertEqual(ctx.ui_targets['values'].columns,(2,));self.assertEqual(ctx.ui_targets['values'].kind,'table')
    def test_io_binding_changed_width_invalidates_context(self):
        b=board();before=build_blueprint_context('main',b,UILayoutDocument.parse('')).fingerprint
        b.components[1].word_size=16
        self.assertNotEqual(before,build_blueprint_context('main',b,UILayoutDocument.parse('')).fingerprint)

if __name__=='__main__':unittest.main()
