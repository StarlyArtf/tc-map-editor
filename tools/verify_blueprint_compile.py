"""Compile generated blueprints with the installed compiler, never execute them."""
import argparse
import copy
import json
from dataclasses import asdict
from pathlib import Path
from tclevel.codec import CircuitData,Component
from tclevel.ui_layout import UILayoutDocument
from tclevel.simplex import build_context,check_source
from tclevel.blueprint.context import build_blueprint_context
from tclevel.blueprint.templates import make_empty_blueprint,make_adder_blueprint
from tclevel.blueprint.compiler import compile_blueprint
from tclevel.blueprint.model import Node,Edge,new_id,dump_blueprint

def verify(game,report):
    circuit=CircuitData(components=[Component(61,permanent_id=1,user_label='A',word_size=8),Component(61,permanent_id=2,user_label='B',word_size=8),Component(69,permanent_id=3,user_label='Result',word_size=8)])
    ui=UILayoutDocument.parse('[table id="values"]\n"Expected", "0"\n"Actual", "0"\n[/table]')
    ctx=build_blueprint_context('adder',circuit,ui);host=build_context(circuit);results=[]
    docs=[('empty',make_empty_blueprint(ctx)),('adder',make_adder_blueprint(ctx,1,2,3,'values'))]
    escaped=make_empty_blueprint(ctx);g=next(g for g in escaped.graphs.values() if g.function=='check_output')
    text=Node(new_id(),'concat',{'a':'中文 "quote"\n backtick `','b':'\tend'});use=Node(new_id(),'set_error')
    ret=next(n for n in g.nodes.values() if n.kind=='return_result');g.nodes.update({text.id:text,use.id:use})
    g.edges=[Edge(new_id(),(g.entry,'exec'),(use.id,'exec')),Edge(new_id(),(use.id,'exec'),(ret.id,'exec')),Edge(new_id(),(text.id,'value'),(use.id,'text'))]
    docs.append(('escaping_concat',escaped))
    for op in ['+','-','*','/','%','&','|','^','<<','>>','~','==','!=','<','<=','>','>=','and','or','not']:
        doc=make_empty_blueprint(ctx);g=next(g for g in doc.graphs.values() if g.function=='check_output')
        k='boolean' if op in {'and','or','not'} else 'compare' if op in {'==','!=','<','<=','>','>='} else 'bitwise' if op in {'&','|','^','<<','>>','~'} else 'arithmetic'
        value_type='Bool' if k=='boolean' else 'Int';result_type='Bool' if k in {'boolean','compare'} else 'Int'
        expr=Node(new_id(),k,{'type':value_type,'op':op,'a':True if k=='boolean' else 12,'b':False if k=='boolean' else 2})
        text=Node(new_id(),'to_text',{'from_type':result_type});use=Node(new_id(),'set_error')
        ret=next(n for n in g.nodes.values() if n.kind=='return_result');g.nodes.update({n.id:n for n in [expr,text,use]})
        g.edges=[Edge(new_id(),(g.entry,'exec'),(use.id,'exec')),Edge(new_id(),(use.id,'exec'),(ret.id,'exec')),Edge(new_id(),(expr.id,'value'),(text.id,'value')),Edge(new_id(),(text.id,'value'),(use.id,'text'))]
        docs.append((op,doc))
    for typ,value in [('U1',1),('U8',255),('U64',18446744073709551615)]:
        doc=make_empty_blueprint(ctx);g=next(g for g in doc.graphs.values() if g.function=='check_output')
        node=Node(new_id(),'const',{'type':typ,'value':value});conversion=Node(new_id(),'convert',{'from_type':typ,'type':'Int'})
        text=Node(new_id(),'to_text',{'from_type':'Int'});use=Node(new_id(),'set_error');ret=next(n for n in g.nodes.values() if n.kind=='return_result')
        g.nodes.update({n.id:n for n in [node,conversion,text,use]});g.edges=[]
        for a,ap,b,bp in [(g.entry,'exec',use.id,'exec'),(use.id,'exec',ret.id,'exec'),(node.id,'value',conversion.id,'value'),(conversion.id,'value',text.id,'value'),(text.id,'value',use.id,'text')]:g.edges.append(Edge(new_id(),(a,ap),(b,bp)))
        docs.append((typ,doc))
    report=Path(report);report.parent.mkdir(parents=True,exist_ok=True)
    for name,doc in docs:
        generated=compile_blueprint(doc,ctx)
        if generated.source is None:results.append({'name':name,'status':'generation_error','diagnostics':[asdict(d) for d in generated.diagnostics]});continue
        checked=check_source(generated.source,host,game);results.append({'name':name,'status':checked.status,'diagnostics':[asdict(d) for d in checked.diagnostics]})
        if name in {'empty','adder'}:(report.parent/f'blueprint-{name}.si').write_text(generated.source,encoding='utf-8')
        if name=='adder':
            path=Path('tests/fixtures/blueprints/adder.json');path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(dump_blueprint(doc))
            bad=check_source(generated.source.replace('ui_set_text','deliberately_unknown_ui'),host,game)
            line=bad.diagnostics[0].line if bad.diagnostics else 0
            mapped=[asdict(s) for s in generated.spans if s.start_line<=line<=s.end_line]
            results.append({'name':'deliberate_error_mapping','status':'ok' if bad.status=='compile_error' and mapped else 'mapping_failed','compiler_status':bad.status,'mapped':mapped})
    report.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=True));return all(r['status']=='ok' for r in results)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--game',required=True,type=Path);parser.add_argument('--report',required=True,type=Path);args=parser.parse_args()
    raise SystemExit(0 if verify(args.game,args.report) else 1)
