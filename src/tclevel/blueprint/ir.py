"""Typed structured code; every instruction retains its graph origin."""
from dataclasses import dataclass,field

@dataclass(frozen=True)
class Origin:
    graph_id:str
    node_id:str
    port_id:str|None=None

@dataclass
class Expression:
    op:str
    type:str
    args:tuple=()
    value:object=None
    origin:Origin|None=None

@dataclass
class Block:
    statements:list=field(default_factory=list)

@dataclass
class Declare:
    name:str
    type:str
    value:Expression|None
    origin:Origin

@dataclass
class Assign:
    name:str
    value:Expression
    origin:Origin

@dataclass
class If:
    condition:Expression
    then_block:Block
    else_block:Block
    origin:Origin

@dataclass
class Return:
    value:Expression
    origin:Origin

@dataclass
class CallStatement:
    name:str
    args:tuple
    origin:Origin

@dataclass
class Function:
    name:str
    body:Block
    origin:Origin

@dataclass
class Program:
    functions:list

@dataclass
class AnalysisResult:
    program:Program|None
    diagnostics:list
    dependency_fingerprint:str
