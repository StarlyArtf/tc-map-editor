"""Qt-independent graph documents and diagnostic contracts."""
from dataclasses import dataclass,field,asdict
import hashlib
import json
import math
import re
import uuid

def new_id():return uuid.uuid4().hex

@dataclass
class Node:
    id:str
    kind:str
    properties:dict=field(default_factory=dict)
    x:float=0
    y:float=0
    disabled:bool=False

@dataclass
class Edge:
    id:str
    source:tuple
    target:tuple

@dataclass
class Variable:
    id:str
    name:str
    type:str='Int'

@dataclass
class Graph:
    id:str
    function:str
    entry:str|None=None
    nodes:dict=field(default_factory=dict)
    edges:list=field(default_factory=list)
    variables:dict=field(default_factory=dict)
    view:dict=field(default_factory=dict)

@dataclass
class BlueprintDocument:
    format_version:int=1
    node_version:int=1
    mode:str='blueprint'
    graphs:dict=field(default_factory=dict)
    generation:dict=field(default_factory=dict)

@dataclass
class UnsupportedBlueprint:
    raw_bytes:bytes
    reason:str

@dataclass
class BlueprintDiagnostic:
    code:str
    message:str
    graph_id:str|None=None
    node_id:str|None=None
    port_id:str|None=None
    severity:str='error'

@dataclass
class SourceSpan:
    start_line:int
    start_column:int
    end_line:int
    end_column:int
    graph_id:str
    node_id:str
    port_id:str|None=None

@dataclass
class GenerationResult:
    source:str|None
    diagnostics:list=field(default_factory=list)
    spans:list=field(default_factory=list)
    dependency_fingerprint:str=''

def valid_type(value):return value in {'Int','Bool','Str','Input','Output','TestResult'} or bool(re.fullmatch(r'U(?:[1-9]|[1-5][0-9]|6[0-4])',str(value)))

def validate_structure(doc):
    if doc.mode not in {'blueprint','handwritten'}:raise ValueError('未知逻辑来源。')
    seen=set();functions=set()
    def identity(value):
        if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value) or value in seen:raise ValueError('蓝图 ID 无效或重复。')
        seen.add(value)
    for key,g in doc.graphs.items():
        identity(g.id)
        if key!=g.id or g.function not in {'get_input','check_output'} or g.function in functions:raise ValueError('函数图无效或重复。')
        functions.add(g.function)
        for nid,n in g.nodes.items():
            identity(n.id)
            if nid!=n.id or not isinstance(n.properties,dict):raise ValueError('节点记录无效。')
            if any(type(v) not in {int,float} or not math.isfinite(v) for v in [n.x,n.y]):raise ValueError('节点坐标无效。')
        if g.entry is not None and g.entry not in g.nodes:raise ValueError('函数入口不存在。')
        for edge in g.edges:
            identity(edge.id)
            for endpoint in [edge.source,edge.target]:
                if len(endpoint)!=2 or endpoint[0] not in g.nodes or not isinstance(endpoint[1],str):raise ValueError('连线端点不存在。')
        for vid,v in g.variables.items():
            identity(v.id)
            if vid!=v.id or not valid_type(v.type) or v.type in {'Input','Output','TestResult'}:raise ValueError('局部变量类型无效。')

def dump_blueprint(document):
    if isinstance(document,UnsupportedBlueprint):return document.raw_bytes
    validate_structure(document)
    return json.dumps(asdict(document),ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False).encode('utf-8')

def load_blueprint(data):
    value=json.loads(data.decode('utf-8-sig'))
    if not isinstance(value,dict):raise ValueError('蓝图必须是对象。')
    if value.get('format_version')!=1 or value.get('node_version')!=1:return UnsupportedBlueprint(data,'不支持此蓝图版本，原文件只读保留。')
    from .registry import DEFINITIONS
    graphs={}
    try:
        for key,raw in value.get('graphs',{}).items():
            nodes={nid:Node(**n) for nid,n in raw['nodes'].items()}
            if any(n.kind not in DEFINITIONS for n in nodes.values()):return UnsupportedBlueprint(data,'包含未知节点，原文件只读保留。')
            edges=[Edge(e['id'],tuple(e['source']),tuple(e['target'])) for e in raw['edges']]
            variables={vid:Variable(**v) for vid,v in raw['variables'].items()}
            graphs[key]=Graph(raw['id'],raw['function'],raw['entry'],nodes,edges,variables,raw.get('view',{}))
        doc=BlueprintDocument(value['format_version'],value['node_version'],value.get('mode','blueprint'),graphs,value.get('generation',{}))
        validate_structure(doc);return doc
    except (KeyError,TypeError,AttributeError) as error:raise ValueError('蓝图结构损坏。') from error

def semantic_fingerprint(doc):
    value=asdict(doc);value.pop('generation',None)
    for g in value['graphs'].values():
        g.pop('view',None)
        for node in g['nodes'].values():node.pop('x',None);node.pop('y',None)
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
