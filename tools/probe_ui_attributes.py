"""Ask an isolated vanilla game which static ui.txt attributes it accepts."""
import argparse
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tclevel.metadata import format_value,Symbol
from verify_vanilla import check


def probe(runtime,ruler):
    runtime=Path(runtime).resolve();config=json.loads((runtime/'runtime.json').read_text(encoding='utf-8'));game=Path(config['game'])
    if 'tc-map-editor' not in str(runtime) or not (runtime/'runtime.json').is_file() or config.get('patched') is not False:raise ValueError('仅允许使用本工具创建的独立原版测试副本。')
    candidates={
        'text':{'x':0,'y':0,'size':33,'text':'probe','hidden':True,'h_align':Symbol('left'),'v_align':Symbol('top'),'font':'bold','color':0x45ff45ff,'width':300,'spacing_x':4},
        'image':{'x':0,'y':0,'file':'editor-attribute-probe.png','hidden':True,'h_align':Symbol('left'),'v_align':Symbol('top'),'size':33,'width':120,'height':60,'font':'bold','color':0x45ff45ff},
        'table':{'x':0,'y':0,'size':27,'hidden':True,'h_align':Symbol('left'),'v_align':Symbol('top'),'font':'bold','color':0x45ff45ff,'spacing_x':4,'spacing_y':4,'full_history':True,'_0':'[F]','_1':'[T]','_z':'[Z]','color_row_header':0x45ff45ff,'color_column_header':'#45ff45','size_row_header':27,'size_column_header':27},
        'disassembly_text_description':{'x':0,'y':0,'size':33,'hidden':True,'h_align':Symbol('left'),'v_align':Symbol('top'),'font':'bold','color':0x45ff45ff,'width':300,'default_text':'probe'},
    }
    levels=[p.parent for p in sorted((game/'campaign').glob('*/meta.txt')) if p.parent.name!='main'];cases=[];backups={};images=[]
    try:
        index=0
        for kind,attributes in candidates.items():
            for key,value in attributes.items():
                folder=levels[index];index+=1;file=folder/'ui.txt';backups[file]=file.read_bytes() if file.exists() else None
                attrs={'id':'editor_attribute_probe'}
                if kind=='text':attrs['text']='probe'
                elif kind=='image':attrs['file']='editor-attribute-probe.png'
                elif kind=='disassembly_text_description':attrs.update(default_text='probe',width=300)
                attrs[key]=value
                source='['+kind+' '+' '.join(name if name=='full_history' and data is True else f'{name}={format_value(data)}' for name,data in attrs.items())+']\n'
                if kind=='table':source+='"a", "b"\n[/table]\n'
                file.write_text(source,encoding='utf-8');image=folder/'editor-attribute-probe.png'
                if image.exists():raise ValueError('测试资源已存在。')
                image.write_bytes(Path(ruler).read_bytes());images.append(image)
                cases.append({'level':folder.name,'kind':kind,'attribute':key,'value':value})
        check(runtime,['main'],seconds=4)
        report=json.loads((runtime/'verification.json').read_text(encoding='utf-8'));logs=''
        for result in report['results']:logs+=Path(result['stdout']).read_text(encoding='utf-8',errors='replace')+'\n'+Path(result['stderr']).read_text(encoding='utf-8',errors='replace')
        for case in cases:
            lines=[line for line in logs.splitlines() if 'UI error' in line and re.search(r'[\\/]'+re.escape(case['level'])+r':',line)]
            case['accepted']=not lines;case['errors']=lines
        result={'cases':cases,'accepted':{kind:[case['attribute'] for case in cases if case['kind']==kind and case['accepted']] for kind in candidates}}
        (runtime/'ui-attributes.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');return result
    finally:
        for file,data in backups.items():
            if data is None:file.unlink(missing_ok=True)
            else:file.write_bytes(data)
        for image in images:image.unlink(missing_ok=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('runtime',type=Path);parser.add_argument('--ruler',required=True,type=Path);args=parser.parse_args()
    result=probe(args.runtime,args.ruler);print(json.dumps(result['accepted'],ensure_ascii=True,indent=2))

