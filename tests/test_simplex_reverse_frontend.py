"""Reverse-frontend contract cases, from the local 2.1.334 reverse notes."""
import unittest
from tclevel.simplex_syntax import parse_simplex
from tclevel.simplex_printer import print_simplex
from tclevel.logic_graph import program_to_graph,graph_to_program

VALID={
 'nested_comments':'/* outer /* inner */ done */\nvar x = 1\n',
 'inline_comment':'var x = 1 /* keep */ + 2\n',
 'trailing_parameter_comma':'def f(a: Int, b: Int,) Int { return a + b }\n',
 'switch_no_indent':'switch 1\ncase 1 { var x = 2 }\ndefault { var x = 3 }\n',
 'static_if':'#if false {\nlet x = UnknownType 1\n} else {\nlet x = 1\n}\n',
 'binary_overload':'binary +(a: Int, b: Int) Int { return a }\n',
 'compound_overload':'binary +=($a: Str, b: Str) None { a = a + b }\n',
 'unary_overload':'unary -(a: Int) Int { return a }\n',
 'index_read':'index_read (a: Arr[U8], i: Int) U8 { return a[i] }\n',
 'index_write':'index_write ($a: Arr[U8], i: Int, value: U8) None { a[i] = value }\n',
 'nested_function':'def outer(x: Int) Int {\ndef inner(y: Int) Int { return y + 1 }\nreturn inner(x)\n}\n',
 'custom_cast':'let x = Fixed 65536\n',
 'angle_cast':'let x = <Cstring> result\n',
 'array_cast':'let x = [U8] text\n',
 'type_value':'let x = array(<@Type>, 16)\n',
 'external_symbol':"kernel32.'ExitProcess'(code)\n",
 'extern':'extern windows_x64 kernel32\n',
 'call_conv':'call_conv x86_64 my_conv (\narguments: [rcx, rdx],\nreturns: [rax],\nstack_alignment: 16,\n)\n',
 'asm':'def f() None {\nasm x86_64 {\nmov rcx, 0\nloop:\nmov $result, rax\n}\n}\n',
 'multiline_enum':'type State Enum[\nidle,\nbusy\n]\n',
 'nested_array_type':'def f(a: Arr[Arr[U8]]) None {}\n',
}
INVALID={
 'tab':'var x = 1\n\tvar y = 2\n',
 'float':'var x = 1.5\n',
 'uninitialized':'var x\n',
 'annotated_var':'var x: Int = 1\n',
 'generic_call':'let x = identity<Int>(3)\n',
 'for':'for i in 0..4 {}\n',
 'module':'module test\n',
 'compact_minus':'var a = 1\nvar b = a-2\n',
 'semicolon':'var x=1; var y=2\n',
 'next_line_else':'if true {}\nelse {}\n',
}
class ReverseFrontendTests(unittest.TestCase):
 def test_document_positive_cases_roundtrip(self):
  for name,source in VALID.items():
   with self.subTest(name=name):
    result=parse_simplex(source);self.assertEqual(result.diagnostics,[]);self.assertIsNotNone(result.program)
    printed=print_simplex(graph_to_program(program_to_graph(result.program)));self.assertEqual(parse_simplex(printed).diagnostics,[])
 def test_document_negative_cases_are_not_reported_as_valid(self):
  for name,source in INVALID.items():
   with self.subTest(name=name):self.assertTrue(parse_simplex(source).diagnostics)
 def test_native_operator_precedence_matches_reverse_frontend(self):
  parsed=parse_simplex('var x = 2 | 4 & 1\nvar y = 1 << 1 + 1\nvar z = a < b == c\n').program
  x,y,z=[node.children[0] for node in parsed.statements]
  self.assertEqual(x.fields['op'],'&');self.assertEqual(x.children[0].fields['op'],'|')
  self.assertEqual(y.fields['op'],'+');self.assertEqual(y.children[0].fields['op'],'<<')
  self.assertEqual(z.fields['op'],'==');self.assertEqual(z.children[0].fields['op'],'<')
if __name__=='__main__':unittest.main()
