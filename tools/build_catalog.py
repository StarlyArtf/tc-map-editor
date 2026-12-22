"""Freeze native prototype measurements as standalone data (no SDK dependency)."""
import argparse
import hashlib
import json
from pathlib import Path
import re

def build(enum_file,prototype_file):
    names={int(value):name for name,value in re.findall(r'^\s*(com_\w+)\s*=\s*(\d+)',enum_file.read_text(encoding='utf-8'),re.M)}
    components=[]
    for line in prototype_file.read_text(encoding='utf-8').splitlines():
        match=re.match(r'^0x([0-9a-fA-F]+) name="([^"]*)"',line)
        if not match:continue
        kind=int(match[1],16);pins=[]
        for direction,index,x,y,width in re.findall(r'(in|out|hidden)(\d+)=\((-?\d+),(-?\d+),w(\d+)\)',line):
            pins.append({'direction':'in' if direction=='hidden' else direction,'index':int(index),'x':int(x),'y':int(y),'width':int(width),'hidden':direction=='hidden'})
        name=names.get(kind,f'com_unknown_{kind}')
        components.append({'kind':kind,'symbol':name,'name':match[2] or name,'pins':pins,
                           'developer':kind in {40,41,58,59,*range(60,78),79,80,81,95,96},
                           'creatable':bool(kind and 'deleted' not in name and kind!=78)})
    return {'format':1,'game_version':'2.1.334','game_exe_sha256':'8875da0e88cc878cb0fce30cfb63d20c5500cae341608af4d786649b88c8eb21',
            'source':'Native built-in prototype measurements; enum from save_monger@2ef0e5b. Pin offsets measured from the vanilla prototype table. Body graphics are schematic.',
            'snapshot_sha256':hashlib.sha256(prototype_file.read_bytes()).hexdigest(),'components':sorted(components,key=lambda c:c['kind'])}

def update_344(data):
    """Apply the measured 2.1.344 changes to the original 2.1.334 snapshot."""
    if data['game_version'] != '2.1.334':
        raise ValueError('Expected 2.1.334 baseline')
    entries={item['kind']:item for item in data['components']}
    # Retain geometry for old maps while excluding retired nodes from creation.
    entries[41].update(symbol='com_deleted_4',name='Legacy Level And Delay',creatable=False)
    entries[42].update(symbol='com_mux_word',name='Mux (word)')
    entries[66].update(symbol='com_mux_bit',name='Mux (bit)',developer=False,creatable=True,
                       pins=[dict(pin,width=1) for pin in entries[42]['pins']])
    # Native pin records in 2.1.344, ordered by signal index.
    pins=[]
    for direction,records in [('in',[(-25,-2,1),(-26,-1,1),(-26,0,16)]),
                              ('out',[(25,-2,1),(26,-1,8),(26,0,24)])]:
        for index,(x,y,width) in enumerate(records):
            pins.append(dict(direction=direction,index=index,x=x,y=y,width=width,hidden=False))
    entries[93].update(symbol='com_input_event',name='Input events',pins=pins)
    data.update(game_version='2.1.344',
                game_exe_sha256='f88d6f070e07dcb9db1d73b5e0519184d0b69613891e65af319d099430a8cb3e',
                source='2.1.334 prototype snapshot and save_monger@2ef0e5b, updated with 2.1.344 native enum and pin records.')
    return data

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--enum',required=True,type=Path);parser.add_argument('--prototypes',required=True,type=Path);parser.add_argument('--output',required=True,type=Path);args=parser.parse_args()
    result=update_344(build(args.enum,args.prototypes));args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(len(result['components']))
