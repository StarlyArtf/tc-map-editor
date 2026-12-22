"""The single native I/O naming and width description used by both editors."""
from dataclasses import dataclass,asdict
import re

def identifier(label):return re.sub(r'[^a-z0-9_]','_',label.lower().replace(' ','_'))

@dataclass(frozen=True)
class IOField:
    component_id:int
    direction:str
    name:str
    width:int
    extras:tuple=()

@dataclass
class HostIO:
    inputs:list
    outputs:list

def describe_io(circuit):
    inputs=[];outputs=[];names=[set(),set()]
    input_kinds={60,61,62,63,64,65,106};output_kinds={40,58,68,69,70,73,74,75,77}
    for c in circuit.components:
        if c.kind not in input_kinds|output_kinds:continue
        output=c.kind in output_kinds;name=identifier(c.user_label) or ('output' if output else 'input')
        if not re.fullmatch(r'[a-z_][a-z0-9_]*',name):raise ValueError('输入输出元件需要有效名称：'+c.user_label)
        if name in names[output]:raise ValueError('输入输出名称重复：'+name)
        names[output].add(name)
        width={60:1,63:2,64:3,65:4,40:8,68:1,73:2,74:3,75:4,77:3}.get(c.kind,c.word_size)
        if not 1<=width<=64:raise ValueError('无法确定输入输出位宽：'+name)
        extras=('is_z','enabled') if c.kind==70 else ('is_z',) if output else ('enabled',) if c.kind==62 else ()
        (outputs if output else inputs).append(IOField(c.permanent_id,'out' if output else 'in',name,width,extras))
    return HostIO(inputs,outputs)
