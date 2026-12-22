"""Audit the editor against recovered Simplex frontend cases and native compile.dll."""
import argparse,hashlib,json
from pathlib import Path
from dataclasses import asdict
from tclevel.simplex_syntax import parse_simplex
from tclevel.simplex_printer import print_simplex
from tclevel.logic_graph import program_to_graph,graph_to_program
from tclevel.logic_document import _semantic
from tclevel.simplex import check_source,build_context
from tclevel.codec import CircuitData

def verify(game,report,prelude=None):
 base='def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult {\n%s\nreturn pass\n}\n'
 cases={
  'variables':base%'var x = 2 + 3\nx = x * 2\nset_error(str(x))',
  'branch':base%'if cycle == 0 {\nset_error("first")\n} else {\nset_error("next")\n}',
  'while':base%'var i = 0\nwhile i < 4 {\ni += 1\n}',
  'ui':base%'ui_set_text("target", "text")\nui_set_color("target", 4294967295)\nui_set_hidden("target", false)\nui_set_position("target", 0, 0)',
  'array':base%'var a = [1, 2,]\nset_error(str(a[0]))',
  'unindented_switch':base%'switch cycle\ncase 0 {\nset_error("zero")\n}\ndefault {\nset_error("other")\n}',
  'nested_comment':base%'var a = 1 /* outer /* inner */ done */ + 2',
  'commented_arguments':(base%'set_error(str(add(1, // first\n2 // second\n)))')+'def add(a: Int, b: Int,) Int { return a + b }\n',
  'generic_reference_dot':(base%'var x = 1\ninc($x)\nvar y = identity(x)\nvar z = y.twice()')+'def inc($value: Int) None { value += 1 }\ndef identity(value: @T) @T { return value }\ndot twice(value: Int) Int { return value * 2 }\n',
  'operator_and_index_declarations':'type BpAuditPoint Struct {x: Int,}\nbinary +(a: BpAuditPoint, b: BpAuditPoint) BpAuditPoint { return BpAuditPoint {x: a.x + b.x} }\nunary -(a: BpAuditPoint) BpAuditPoint { return BpAuditPoint {x: -a.x} }\nindex_read (p: BpAuditPoint, i: Int) Int { return p.x }\n'+(base%'var p = BpAuditPoint {x: 1}\nvar q = p + p\nvar n = -p'),
  'static_if':base%'#if false {\nlet never = UnknownType 1\n} else {\nset_error("ok")\n}',
  'bitwise_precedence':(base%'')+'#if (2 | 4 & 1) != 0 {\n__incorrect_precedence()\n}\n',
  'shift_precedence':(base%'')+'#if (1 << 1 + 1) != 3 {\n__incorrect_precedence()\n}\n',
 }
 results=[];host=build_context(CircuitData())
 for name,source in cases.items():
  parsed=parse_simplex(source)
  if not parsed.program or parsed.diagnostics:results.append({'case':name,'status':'parse_error','diagnostics':[asdict(d) for d in parsed.diagnostics]});continue
  graph=program_to_graph(parsed.program);printed=print_simplex(graph_to_program(graph));again=parse_simplex(printed)
  equivalent=again.program is not None and not again.diagnostics and _semantic(parsed.program)==_semantic(again.program)
  result=check_source(printed,host,game)
  results.append({'case':name,'status':result.status if equivalent else 'roundtrip_changed','equivalent':equivalent,'diagnostics':[asdict(d) for d in result.diagnostics]})
  Path(report).parent.mkdir(parents=True,exist_ok=True);(Path(report).parent/('frontend-'+name+'.si')).write_text(printed,encoding='utf-8')
 # Non-vacuous check: the opposite static condition must actually produce a compiler error.
 wrong=check_source((base%'')+'#if (2 | 4 & 1) != 2 {\n__incorrect_precedence()\n}\n',host,game)
 results.append({'case':'precedence_negative_control','status':'ok' if wrong.status=='compile_error' else 'negative_control_failed','native_status':wrong.status})
 index_case=cases['operator_and_index_declarations'].replace('var n = -p','var n = -p\nvar r = p[0]')
 index_result=check_source(index_case,host,game)
 value={'native_limitations':[{'case':'custom_struct_index_call','status':index_result.status,'diagnostics':[asdict(d) for d in index_result.diagnostics]}],'compiler_sha256':hashlib.sha256((Path(game)/'compile.dll').read_bytes()).hexdigest(),'native':results}
 if prelude:
  data=Path(prelude).read_bytes();parsed=parse_simplex(data.decode('utf-8-sig'));graph=program_to_graph(parsed.program) if parsed.program else None
  again=parse_simplex(print_simplex(graph_to_program(graph))) if graph else None
  value['prelude']={'sha256':hashlib.sha256(data).hexdigest(),'statements':len(parsed.program.statements) if parsed.program else 0,'nodes':len(graph.all_nodes()) if graph else 0,'equivalent':bool(again and again.program and not again.diagnostics and _semantic(parsed.program)==_semantic(again.program))}
 Path(report).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(value,ensure_ascii=True));return all(r['status']=='ok' for r in results) and (not prelude or value['prelude']['equivalent'])
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--game',type=Path,required=True);p.add_argument('--report',type=Path,required=True);p.add_argument('--prelude',type=Path);a=p.parse_args();raise SystemExit(0 if verify(a.game,a.report,a.prelude) else 1)
