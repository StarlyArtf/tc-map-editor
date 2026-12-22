import os
from pathlib import Path
import tempfile
from game_fixture import GAME
import unittest
from tclevel.simplex import build_context,check_source,structural_diagnostics
from tclevel.codec import CircuitData,Component


class SimplexTests(unittest.TestCase):
    def test_comments_and_strings_do_not_trigger_brackets(self):
        self.assertEqual(structural_diagnostics('// {\nvar s = "["\n/* } */\n'),[])
        self.assertEqual(structural_diagnostics('def a() None {\n')[0].line,1)

    def test_context_uses_real_labels_widths_and_output_z(self):
        context=build_context(CircuitData(components=[Component(61,user_label='Carry in',word_size=8),Component(69,user_label='Result',word_size=16)]))
        self.assertIn('carry_in: U8',context);self.assertIn('result_is_z: Bool',context)

    def test_missing_compiler_is_not_syntax_success(self):
        result=check_source('def f() None {}','',Path('not-a-game'))
        self.assertEqual(result.status,'compiler_missing')

    @unittest.skipUnless((GAME/'compile.dll').exists(),'original compiler unavailable')
    def test_user_type_declaration_is_not_redeclared_by_check_loop(self):
        context=build_context(CircuitData())
        source='type BlueprintCheckType Struct {value: Int,}\ndef get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult {\nvar v = BlueprintCheckType {value: 1}\nreturn pass\n}\n'
        self.assertEqual(check_source(source,context,GAME).status,'ok')
        bad=check_source(source.replace('value: Int','value: MissingType'),context,GAME)
        self.assertEqual(bad.status,'compile_error');self.assertEqual(bad.diagnostics[0].line,1)

    @unittest.skipUnless((GAME/'compile.dll').exists(),'original compiler unavailable')
    def test_original_compiler_and_error_mapping(self):
        context=build_context(CircuitData())
        text='def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n'
        result=check_source(text,context,GAME)
        self.assertEqual(result.status,'ok',result)
        bad=check_source(text+'\nundefined_symbol()\n',context,GAME)
        self.assertEqual(bad.status,'compile_error',bad);self.assertEqual(bad.diagnostics[0].line,4)
        inside=check_source(text.replace('return pass','return no_such_value'),context,GAME)
        self.assertEqual(inside.status,'compile_error',inside)

    @unittest.skipUnless((GAME/'compile.dll').exists(),'original compiler unavailable')
    def test_original_tool_scripts_with_mixed_sandbox_entry_functions(self):
        root=Path(__file__).resolve().parents[1]/'src/tclevel/data/templates/native_tools'
        if not (root/'foundry/test.si').is_file():root=GAME/'campaign'
        for name in ('foundry','sandbox'):
            with self.subTest(level=name):
                result=check_source((root/name/'test.si').read_text(encoding='utf-8-sig'),build_context(CircuitData()),GAME)
                self.assertEqual(result.status,'ok',result)

    @unittest.skipUnless((GAME/'compile.dll').exists(),'original compiler unavailable')
    def test_native_combination_sequential_architecture_and_switched(self):
        from tclevel.codec import decode_circuit
        for name in ['byte_adder','second_tick','overture_1_registers','symphony_alu','rng',*(['symphony_8b_input_events'] if (GAME/'campaign/symphony_8b_input_events/test.si').is_file() else [])]:
            with self.subTest(level=name):
                folder=GAME/'campaign'/name
                context=build_context(decode_circuit((folder/'circuit.data').read_bytes()))
                result=check_source((folder/'test.si').read_text(encoding='utf-8-sig'),context,GAME)
                self.assertEqual(result.status,'ok',result)

