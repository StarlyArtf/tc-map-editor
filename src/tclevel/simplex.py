"""Compile-only Simplex checks with an explicit, generated host type context."""
from dataclasses import dataclass,field
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from .compiler_paths import compiler_file,project_compiler
from .catalog import ComponentCatalog
from .host_context import describe_io,identifier

@dataclass
class Diagnostic:
    message:str
    line:int=1
    file:str='test.si'
    severity:str='error'
@dataclass
class CheckResult:
    status:str
    diagnostics:list=field(default_factory=list)
    context_status:str='typed_host'
    machine_bytes:int=0

def structural_diagnostics(source):
    # Strip strings/comments while preserving line numbers; interpolation is left
    # to the actual compiler, since backtick expressions have their own grammar.
    clean=re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|`[^`]*`',lambda m:'\n'*m.group().count('\n'),source,flags=re.S)
    stack=[];pairs={')':'(',']':'[','}':'{'}
    for line,text in enumerate(clean.splitlines(),1):
        for char in text:
            if char in '([{':stack.append((char,line))
            elif char in pairs:
                if not stack or stack[-1][0]!=pairs[char]:return [Diagnostic('括号不匹配。',line)]
                stack.pop()
    return [Diagnostic('括号没有闭合。',stack[-1][1])] if stack else []


def _prepared_source(source):
    # Native localization extraction preserves line numbers, but not tuple text.
    def localized(match):
        original=match.group();value=match.group(1)
        return value+'\n'*(original.count('\n')-value.count('\n'))
    return re.sub(r'\(\s*\d[\d_]*\s*,\s*(`[^`]*`|"(?:\\.|[^"\\])*")\s*\)',localized,source)


def preflight_source(source,file='test.si',*,syntax=True):
    """Check editor syntax and known loader limits without requiring a DLL.

    Untouched export sources can retain legacy syntax with syntax=False; known
    loader errors in readable scripts still block an explicitly unchecked export.
    """
    from .simplex_syntax import parse_simplex
    from .simplex_runtime import runtime_diagnostics
    parsed=parse_simplex(_prepared_source(source))
    if parsed.diagnostics or not parsed.program:
        if not syntax:return None
        return CheckResult('compile_error',[
            Diagnostic(d.message,d.span.start_line,file) for d in parsed.diagnostics
        ],'editor_syntax')
    issues=runtime_diagnostics(parsed.program)
    if issues:
        return CheckResult('runtime_incompatible' if any(d.severity=='error' for d in issues) else 'ok',[
            Diagnostic(d.message,d.span.start_line,file,d.severity) for d in issues
        ],'runtime_compatibility')
    return None

def build_context(circuit,ui=None):
    catalog=ComponentCatalog();inputs=[];outputs=[];io=describe_io(circuit)
    for fields,group in [(io.inputs,inputs),(io.outputs,outputs)]:
        for f in fields:
            group.append(f'    {f.name}: U{f.width},')
            for extra in f.extras:group.append(f'    {f.name}_{extra}: Bool,')
    symbols=[d.symbol for d in catalog.all() if d.kind]
    host='type TestResult Enum[pass, win, fail]\ntype ComponentType Enum['+', '.join(symbols)+']\n'
    host+='type Input Struct {\n'+'\n'.join(inputs)+'\n}\ntype Output Struct {\n'+'\n'.join(outputs)+'\n}\n'
    # Signatures observed in the game's generated simulation source. Bodies are
    # type-check stubs, deliberately never a simulator or an execution harness.
    host+='var cycle = -1\n'
    for name in ['get_cycle','get_test','get_gate_score','get_delay_score','get_component_count','get_last_time']:
        host+=f'def {name}() Int {{ return 0 }}\n'
    host+='def get_component_count(kind: ComponentType) Int { return 0 }\n'
    for name in ['ui_set_size','ui_set_width','ui_set_color','ui_set_column_header_size','ui_set_row_header_size','ui_set_address_color','ui_set_instruction_color','ui_set_description_color','ui_set_column_header_color','ui_set_row_header_color']:
        host+=f'def {name}(id: Str, value: Int) None {{}}\n'
    host+='def ui_set_hidden(id: Str, value: Bool) None {}\ndef ui_set_position(id: Str, x: Int, y: Int) None {}\n'
    for name in ['ui_set_text','ui_set_image_name']:host+=f'def {name}(id: Str, text: Str) None {{}}\n'
    host+='def ui_set_instruction(index: Int, code: Int, pointer: Int) None {}\ndef set_error(text: Str) None {}\ndef get_event_settings() U16 { return U16 0 }\ndef add_event(event_type: U8, event_data: U24) None {}\ndef add_keyboard_value(down: Bool, key: U8) None {}\n'
    for name in ['get_memory','get_load_port_input']:host+=f'def {name}(label: Str) Int {{ return 0 }}\n'
    host+='def get_screen_connection(label: Str) Str { return "" }\ndef get_screen_settings(label: Str, index: Int) Int { return 0 }\ndef get_output(label: Str, index: Int) Int { return 0 }\n'
    host+='def get_ram_value(label: Str, address: Int, size: @Size) @Size { return 0 }\ndef set_ram_value(label: Str, offset: Int, value: @Type) None {}\n'
    return host

_preamble_cache={}
def run_worker(source,game,timeout=12,_probe=False):
    command=[str(Path(sys.executable).with_name('TCCompilerWorker.exe'))] if getattr(sys,'frozen',False) else [sys.executable,'-m','tclevel.compiler_worker']
    env=os.environ.copy();env['PYTHONPATH']=str(Path(__file__).resolve().parents[1])+os.pathsep+env.get('PYTHONPATH','')
    try:
        result=subprocess.run(command,input=json.dumps({'game':str(game),'source':source}),capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired:return {'status':'timeout','error':'编译检查超时，子进程已停止。'}
    except OSError as error:return {'status':'compiler_unavailable','error':str(error)}
    if result.returncode:return {'status':'compiler_crash','error':f'编译子进程退出：{result.returncode}'}
    for line in reversed(result.stdout.splitlines()):
        if line.startswith('TC_CHECK_RESULT:'):
            try:
                response=json.loads(line.removeprefix('TC_CHECK_RESULT:'))
                clean=re.sub(r'\x1b\[[0-9;]*m','',result.stdout)
                if response.get('status')=='compile_error':
                    actual=clean.split('TC_CHECK_RESULT:',1)[0].strip()
                    actual_lines=re.findall(r'^\((\d+)\)',actual,re.M)
                    if _probe:response['line']=int(actual_lines[0]) if actual_lines else 0
                    elif actual_lines:
                        key=str(Path(game).resolve())
                        if key not in _preamble_cache:
                            calibration=run_worker('editor_diagnostic_line_probe()\n',game,timeout,_probe=True)
                            if calibration.get('line'):_preamble_cache[key]=calibration['line']-1
                        if key in _preamble_cache:response['line']=int(actual_lines[0])-_preamble_cache[key]
                    response['error']=actual or response.get('error','编译失败。')
                return response
            except ValueError:break
    return {'status':'compiler_crash','error':'编译子进程没有返回有效诊断。'}

def check_source(source,context,game,file='test.si',timeout=12,entry=True):
    for number,line in enumerate(source.splitlines(),1):
        if re.match(r'\s*import\b',line):return CheckResult('unsupported',[Diagnostic('当前原版编译器不提供已验证的跨文件 import；其他 .si 可独立编辑检查。',number,file)])
    preflight=preflight_source(source,file)
    if preflight and preflight.status!='ok':return preflight
    library=compiler_file(game)
    if library is None:return CheckResult('compiler_missing',[Diagnostic('请选择包含原版 compile.dll 的游戏目录。',file=file)])
    # Keep generated host types outside the user's simulation scope.
    tail='\n'
    if entry:
        # Native callbacks are optional. Scope guards also avoid mistaking
        # function names inside comments/strings for actual declarations.
        tail+='''var editor_input = Input {}
def editor_require_input(value: Input) Input { return value }
def editor_require_switched(value: Int) None {}
def editor_require_result(value: TestResult) None {}
#if in_scope("get_input") { editor_input = editor_require_input(get_input(0)) }
#if in_scope("get_input_switched") { editor_require_switched(get_input_switched()) }
#if in_scope("check_output_switched") { editor_require_result(check_output_switched(0)) }
#if in_scope("check_output") { editor_require_result(check_output(0, editor_input, Output {})) }
#if in_scope("on_ui_update") { on_ui_update(editor_input, Output {}) }
#if in_scope("on_manual_input") { on_manual_input(0) }
'''
    # The game removes localization tuples before compilation. Preserve all
    # line breaks so DLL diagnostics still address the user's source buffer.
    prepared=_prepared_source(source)
    # Native frontend revisits loop bodies; static declarations inside the
    # check loop otherwise produce spurious 'already declared' diagnostics.
    from .simplex_syntax import parse_simplex
    parsed=parse_simplex(prepared);declarations=[];masked=list(prepared)
    if parsed.program and not parsed.diagnostics:
        for statement in parsed.program.statements:
            if statement.kind not in {'type_decl','extern_decl','call_conv_decl'} or not statement.span:continue
            span=statement.span;fragment=prepared[span.start:span.end]
            declarations.append((fragment,span.start_line))
            for index in range(span.start,span.end):
                if masked[index] not in '\r\n':masked[index]=' '
    prefix_lines=context.splitlines()+[''];line_map=[None]*len(prefix_lines)
    for fragment,start_line in declarations:
        lines=fragment.splitlines();prefix_lines.extend(lines);line_map.extend(start_line+i for i in range(len(lines)))
    prefix_lines.append('editor_check: while true {');line_map.append(None)
    user_lines=''.join(masked).split('\n');line_map.extend(range(1,len(user_lines)+1))
    suffix_lines=(tail+'break editor_check\n}\n').split('\n');line_map.extend([None]*len(suffix_lines))
    checked_source='\n'.join(prefix_lines+user_lines+suffix_lines)
    result=run_worker(checked_source,library.parent,timeout)
    status=result['status'];diagnostics=list(preflight.diagnostics) if preflight else []
    if status!='ok':
        raw_line=result.get('line',0)
        mapped=line_map[raw_line-1] if 0<raw_line<=len(line_map) else None
        line=mapped or 1
        if raw_line and raw_line<=len(prefix_lines) and mapped is None:status='host_unavailable'
        diagnostics.append(Diagnostic(result.get('error','未知编译错误。'),line,file))
    return CheckResult(status,diagnostics,'typed_host',result.get('bytes',0))

def check_script(project,level_id,source,game=None,circuit=None,ui=None,file='test.si',workspace=None):
    from .inherited_io import resolve_io
    from .script_source import resolve_script
    try:
        context=build_context(resolve_io(project,level_id,circuit=circuit,workspace=workspace).circuit,ui)
        source=resolve_script(project,level_id,source,file=file,workspace=workspace).source
    except (ValueError,OSError) as error:return CheckResult('host_unavailable',[Diagnostic(str(error),file=file)],'unavailable')
    game=game or project_compiler(project)
    return check_source(source,context,game,file,entry=file=='test.si')
