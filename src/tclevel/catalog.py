"""Versioned built-in geometry data; no loader or running game is needed."""
from dataclasses import dataclass
import json
import sys
from pathlib import Path
from itertools import chain
from .game_assets import installed_game_directories


def rotate(x,y,rotation):
    return ((x,y),(-y,x),(-x,-y),(y,-x))[rotation&3]


def discover_component_sprites(source='',compiler_dir=''):
    roots=[]
    if compiler_dir:roots.append(Path(compiler_dir))
    if source:
        source=Path(source);roots.extend([source,*list(source.parents)[:4]])
    if getattr(sys,'frozen',False):
        application=Path(sys.executable).parent
        roots.extend([application/'assets',application/'asset'])
    seen=set()
    for root in chain(roots,installed_game_directories()):
        for relative in (Path('asset/component_sprites'),Path('component_sprites')):
            candidate=(root/relative).resolve()
            if candidate in seen:continue
            seen.add(candidate)
            try:
                if any(candidate.glob('*.png')):return candidate
            except OSError:continue
    return None


@dataclass(frozen=True)
class Pin:
    component_id:int
    direction:str
    index:int
    x:int
    y:int
    width:int|None
    hidden:bool=False


@dataclass
class ComponentDefinition:
    kind:int
    symbol:str
    name:str
    pins:list
    developer:bool=False
    creatable:bool=True


class ComponentCatalog:
    def __init__(self,path=None):
        self.path=Path(path) if path else Path(__file__).parent/'data/components.json'
        self.data=json.loads(self.path.read_text(encoding='utf-8'))
        self.definitions={item['kind']:ComponentDefinition(**item) for item in self.data['components']}
    def all(self):return list(self.definitions.values())
    def get(self,kind):return self.definitions.get(kind)
    def pins(self,component):
        definition=self.get(component.kind)
        if not definition:return []
        result=[]
        for record in definition.pins:
            x,y=rotate(record['x'],record['y'],component.rotation)
            width=record['width']
            if width>=0x7fffffffffffff00:
                # Native auto sentinels are not fixed widths. Leave unresolved;
                # word-size inference and split/concat ratios must not be guessed.
                width=None
            result.append(Pin(component.permanent_id,record['direction'],record['index'],component.x+x,component.y+y,width,record.get('hidden',False)))
        return result
