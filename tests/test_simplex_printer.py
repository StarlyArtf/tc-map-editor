import unittest
from pathlib import Path

from tclevel.simplex_printer import print_simplex
from tclevel.simplex_syntax import parse_simplex


FIXTURE=Path(__file__).parent/'simplex_fixtures'/'complex_logic.si'


def semantic(node):
    if node is None:return None
    if hasattr(node,'statements'):
        return ('program',tuple(semantic(child) for child in node.statements),node.trailing_comments)
    return (node.kind,node.fields,tuple(semantic(child) for child in node.children),tuple(node.roles))


class SimplexPrinterTests(unittest.TestCase):
    def test_prints_canonical_simple_function(self):
        source='def f(value:Int)Int{\n var x=value+1\n if x>2{return x}else{return 0}\n}\n'
        program=parse_simplex(source).program
        self.assertEqual(print_simplex(program),'''def f(value: Int) Int {
    var x = value + 1
    if x > 2 {
        return x
    } else {
        return 0
    }
}
''')

    def test_complex_fixture_round_trips_semantically(self):
        first=parse_simplex(FIXTURE.read_text(encoding='utf-8'))
        self.assertEqual(first.diagnostics,[])
        rendered=print_simplex(first.program)
        second=parse_simplex(rendered)
        self.assertEqual(second.diagnostics,[])
        self.assertEqual(semantic(second.program),semantic(first.program))

    def test_printing_is_deterministic(self):
        program=parse_simplex(FIXTURE.read_text(encoding='utf-8')).program
        self.assertEqual(print_simplex(program),print_simplex(program))

    def test_comments_and_trailing_comma_forms_survive(self):
        source='// head\nvar values = Arr[U8] [1, 2,]\n'
        program=parse_simplex(source).program
        rendered=print_simplex(program)
        self.assertIn('// head',rendered)
        reparsed=parse_simplex(rendered)
        self.assertEqual(reparsed.diagnostics,[])

    def test_indexed_assignment_keeps_its_index(self):
        source='while h < 6 {\n    registers[h] = 0\n    h += 1\n}\n'
        rendered=print_simplex(parse_simplex(source).program)
        self.assertIn('registers[h] = 0',rendered)

    def test_unary_minus_keeps_a_separator_for_native_type_inference(self):
        source='let x_px = - 13 * 24 + x * 24\n'
        rendered=print_simplex(parse_simplex(source).program)
        self.assertIn('- 13 * 24',rendered)


if __name__=='__main__':
    unittest.main()
