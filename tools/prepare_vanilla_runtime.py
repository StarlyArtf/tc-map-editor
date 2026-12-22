"""Make a disposable, unpatched game copy for format/UI acceptance checks."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tclevel.project import ProjectError


def prepare(game,destination,level='byte_adder',campaign=None):
    game=Path(game).resolve();destination=Path(destination).resolve()
    if destination.exists() or destination==game or game in destination.parents or destination in game.parents:raise ProjectError('测试副本必须使用独立的新目录。')
    destination.mkdir(parents=True);target=destination/'game';target.mkdir();hashes={}
    for name in ['asset','campaign','translations']:
        source=Path(campaign) if name=='campaign' and campaign else game/name
        shutil.copytree(source,target/name)
    for source in game.iterdir():
        if source.is_file() and (source.suffix.lower() in {'.exe','.dll'} or source.name=='interactive-map.txt'):
            shutil.copy2(source,target/source.name)
            hashes[source.name]=hashlib.sha256(source.read_bytes()).hexdigest()
            if hashlib.sha256((target/source.name).read_bytes()).hexdigest()!=hashes[source.name]:raise ProjectError('测试副本二进制哈希不一致。')
    home=destination/'home';settings=home/'AppData/Roaming/Turing Complete';settings.mkdir(parents=True)
    (settings/'settings.txt').write_text(f'setting_current_level = {level}\nsetting_language = English\nsetting_window_mode = true\nsetting_window_size = 52430000\n',encoding='utf-8')
    # Synthetic progress belongs only to this disposable profile; no personal save is read/copied.
    names=[p.parent.name for p in (target/'campaign').glob('*/meta.txt')]
    (settings/'levels.txt').write_text(''.join(f'"{name}",true,"Default",\n' for name in names),encoding='utf-8')
    report={'game':str(target),'home':str(home),'binary_sha256':hashes,'level':level,'patched':False}
    (destination/'runtime.json').write_text(json.dumps(report,indent=2),encoding='utf-8');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--game',type=Path,required=True);parser.add_argument('--destination',type=Path,required=True);parser.add_argument('--level',default='byte_adder');parser.add_argument('--campaign',type=Path);args=parser.parse_args()
    print(json.dumps(prepare(args.game,args.destination,args.level,args.campaign),ensure_ascii=True))
