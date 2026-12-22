"""Create a self-contained editor example; never touch a game installation."""
import argparse
from pathlib import Path
from tclevel.project import Project
from tclevel.workspace import Workspace
from tclevel.metadata import Localized
from tclevel.circuit import CircuitDocument
from tclevel.exporting import apply_unlock_rule
from tclevel.blueprint.templates import make_adder_blueprint

def create(output,variant='correct'):
    project=Project.create_blank(output);project.create_level('blueprint_adder','Blueprint Adder');ws=Workspace(project);level=ws.document('blueprint_adder')
    level.set_metadata('title',Localized('31337_90000000000005','Blueprint Adder'));level.set_metadata('tests',3);level.set_metadata('no_score',True)
    level.text_document('ui.txt').set_text('[text id="title" text="Blueprint: 8-bit addition" size=28 x=0 y=-105]\n[table id="values" size=30 x=0 y=0]\n"Expected", "0"\n"Actual", "0"\n[/table]\n')
    board=level.circuit
    a=board.add(61,-12,-6,user_label='A',word_size=8,settings=[0],is_immutable=True,ui_order=0)
    b=board.add(61,-12,6,user_label='B',word_size=8,settings=[0],is_immutable=True,ui_order=1)
    out=board.add(69,12,0,user_label='Result',word_size=8,settings=[0],is_immutable=True,ui_order=2)
    adder=board.add(30,0,0,word_size=8);off=board.add(1,0,-8)
    board.connect((a.permanent_id,'out',0),(adder.permanent_id,'in',0));board.connect((b.permanent_id,'out',0),(adder.permanent_id,'in',1))
    board.connect((off.permanent_id,'out',0),(adder.permanent_id,'in',2))
    if variant!='starter':board.connect(((a if variant=='wrong' else adder).permanent_id,'out',0),(out.permanent_id,'in',0))
    logic=level.logic;logic.enable_blueprint(make_adder_blueprint(logic.context(),a.permanent_id,b.permanent_id,out.permanent_id,'values'),confirmed=True)
    main=ws.document('main');apply_unlock_rule(main.circuit,'blueprint_adder','always');ws.save_all()
    return project

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True,type=Path);parser.add_argument('--circuit',choices=['correct','wrong','starter'],default='correct');args=parser.parse_args()
    result=create(args.output,args.circuit);print(result.manifest)
