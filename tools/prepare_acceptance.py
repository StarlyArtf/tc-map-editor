"""Exercise the editor's actual import/edit/export path against a native copy."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tclevel.project import Project
from tclevel.metadata import MetaDocument
from tclevel.codec import decode_circuit,encode_circuit
from tclevel.circuit import CircuitDocument
from tclevel.ui_layout import UILayoutDocument
from tclevel.exporting import apply_unlock_rule,export_campaign
from prepare_vanilla_runtime import prepare


def create(game,destination,ruler):
    destination=Path(destination).resolve()
    if destination.exists():raise ValueError('验收目录必须不存在。')
    destination.mkdir(parents=True)
    project=Project.create(Path(game)/'campaign',destination/'project')
    meta=MetaDocument.parse(project.read_file('byte_adder','meta.txt').decode('utf-8-sig'))
    meta.set('title','Editor vanilla check');meta.remove('dialogue');meta.remove('post_mortem');project.write_file('byte_adder','meta.txt',meta.render().encode('utf-8'))
    circuit=CircuitDocument(decode_circuit(project.read_file('byte_adder','circuit.data')))
    a=circuit.add(2,-6,0);b=circuit.add(4,0,0);circuit.connect((a.permanent_id,'out',0),(b.permanent_id,'in',0));circuit.move([b.permanent_id],3,2);circuit.rotate([b.permanent_id]);project.write_file('byte_adder','circuit.data',encode_circuit(circuit.data))
    layout=UILayoutDocument.parse(project.read_file('byte_adder','ui.txt').decode('utf-8-sig'))
    layout.update_cell(layout.widgets[0].uid,0,1,'123')
    layout.add_widget('text',{'id':'editor_marker','text':'[b]Editor native UI[/b]','color':0x45ff45ff,'v_align':'top','x':400,'y':0,'size':33})
    layout.add_widget('image',{'id':'editor_image','file':'editor-ruler.png','x':-500,'y':0})
    project.write_file('byte_adder','ui.txt',layout.render().encode('utf-8'));project.write_file('byte_adder','editor-ruler.png',Path(ruler).read_bytes())
    project.create_level('editor_native_probe','Native editor new level')
    project.write_file('editor_native_probe','test.si',b'def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n')
    main=CircuitDocument(decode_circuit(project.read_file('main','circuit.data')));apply_unlock_rule(main,'editor_native_probe','always');project.write_file('main','circuit.data',encode_circuit(main.data))
    output=export_campaign(project,destination/'campaign');prepare(game,destination/'runtime','byte_adder',output)
    report={'project':str(project.manifest),'runtime':str(destination/'runtime'),'byte_adder_version':project.read_file('byte_adder','circuit.data')[0],'main_version':project.read_file('main','circuit.data')[0]}
    (destination/'acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--game',required=True,type=Path);parser.add_argument('--destination',required=True,type=Path);parser.add_argument('--ruler',required=True,type=Path);args=parser.parse_args()
    print(json.dumps(create(args.game,args.destination,args.ruler),ensure_ascii=True))
