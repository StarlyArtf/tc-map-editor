"""Check regular component availability without reading a player's save data."""
from dataclasses import dataclass
import json

from .catalog import ComponentCatalog
from .codec import CircuitData, CodecError, decode_circuit
from .compatibility import compatibility_export_overrides
from .metadata import MetaDocument
from .routing import on_segment


@dataclass(frozen=True)
class ComponentBudgetIssue:
    level_id: str
    title: str

    def __str__(self):
        return f'{self.title}（{self.level_id}）：元件栏未隐藏，但没有可用的基础元件（自身预算和前置解锁均未提供）。'


class ComponentBudgetChecker:
    """Reuse a completed check only while its disk and pending inputs agree."""
    _fields=('title','kind','no_controls','components_available','modify_component_budget',
             'add_components','remove_components','unlocks_components','next_level')
    def __init__(self,project):
        self.project=project;self._key=None;self._issues=();self._metadata={}

    @staticmethod
    def _stamp(path,content=True):
        try:info=path.lstat()
        except FileNotFoundError:return None
        identity=(info.st_dev,info.st_ino,info.st_mode,getattr(info,'st_file_attributes',0),getattr(info,'st_reparse_tag',0))
        return identity+(info.st_mtime_ns,info.st_ctime_ns,info.st_size) if content else identity

    def check(self,overrides=None,force=False):
        overrides=dict(overrides or {});campaign=self.project.campaign
        root_stamp=self._stamp(campaign,False);levels=[];metadata={};files=dict(overrides)
        for folder in sorted(campaign.iterdir()):
            meta=folder/'meta.txt'
            if folder.is_dir() and meta.is_file():
                file_key=(folder.name,'meta.txt')
                input_key=(root_stamp,self._stamp(folder,False),
                           overrides[file_key] if file_key in overrides else self._stamp(meta))
                previous=self._metadata.get(folder.name)
                if not force and previous and previous[0]==input_key:
                    _,fields,raw=previous
                else:
                    raw=overrides[file_key] if file_key in overrides else self.project.read_file(*file_key)
                    parsed=MetaDocument.parse(raw.decode('utf-8-sig'));parsed.validate_fields()
                    fields=tuple(parsed.get(name) for name in self._fields)
                metadata[folder.name]=(input_key,fields,raw);files[file_key]=raw
                levels.append((folder.name,fields))
        self._metadata=metadata
        map_key=('main','circuit.data')
        key=(tuple(levels),overrides[map_key] if map_key in overrides else self._stamp(campaign/'main/circuit.data'),
             json.dumps(self.project.config,sort_keys=True))
        if not force and key==self._key:return list(self._issues)
        issues=component_budget_issues(self.project,files)
        # Failed validation never updates the cache. Export explicitly bypasses it.
        self._key=key;self._issues=tuple(issues)
        return list(self._issues)


class _PrerequisiteInventory:
    """Prove that an entry route already unlocked an allowed regular component.

    AND prerequisites need one provider; every alternative OR/next-level route
    needs a provider. A level's own completion reward cannot help its entry.
    Unsupported/non-monotone map logic does not prove an inherited budget.
    """
    def __init__(self, metadata, board, catalog):
        self.metadata=metadata;self.catalog=catalog;self.parents={};self.inputs={};self.drivers={};self.routes={};self.followers={}
        def root(point):
            self.parents.setdefault(point,point)
            while self.parents[point]!=point:
                self.parents[point]=self.parents[self.parents[point]];point=self.parents[point]
            return point
        def join(a,b):self.parents[root(a)]=root(b)
        wires=[wire for wire in board.wires if wire.points]
        for wire in wires:
            for point in wire.points:join(wire.points[0],point)
        # An interior crossing is not a junction. Endpoints and pins are.
        endpoints={point for wire in wires for point in (wire.points[0],wire.points[-1])}
        pins=[(component,pin) for component in board.components for pin in catalog.pins(component)]
        for point in endpoints|{(pin.x,pin.y) for _,pin in pins}:
            for wire in wires:
                if any(on_segment(point,a,b) for a,b in zip(wire.points,wire.points[1:])):join(point,wire.points[0])
        for component,pin in pins:
            net=root((pin.x,pin.y))
            if pin.direction=='out':self.drivers.setdefault(net,[]).append(component)
            else:self.inputs.setdefault(component.permanent_id,[]).append(net)
        for component in board.components:
            if component.kind in {41,59} and component.user_label in metadata:
                self.routes.setdefault(component.user_label,[]).extend(self.inputs.get(component.permanent_id,[]))
        for identifier,meta in metadata.items():
            target=meta.get('next_level')
            if target in metadata and target!=identifier:self.followers.setdefault(target,[]).append(identifier)
        # Vanilla 2.1.334's sandbox button requires foundry completion, outside
        # the main-map wires (is_button_sandbox_available in the native binary).
        if 'sandbox' in metadata and 'foundry' in metadata:self.followers.setdefault('sandbox',[]).append('foundry')

    def provides(self,identifier,allowed):
        self.target=identifier;self.allowed=allowed;self.memo={}
        return self._before(identifier,set())

    def _completed(self,identifier,seen):
        if identifier==self.target or identifier not in self.metadata:return False
        rewards=self.metadata[identifier].get('unlocks_components',[])
        return bool(self.allowed.intersection(rewards)) or self._before(identifier,seen)

    def _before(self,identifier,seen):
        if identifier in seen:return False
        if identifier in self.memo:return self.memo[identifier]
        seen=seen|{identifier};routes=[]
        for net in self.routes.get(identifier,[]):
            possible,provided=self._net(net,seen,set())
            if possible:routes.append(provided)
        routes.extend(self._completed(parent,seen) for parent in self.followers.get(identifier,[]))
        result=bool(routes) and all(routes);self.memo[identifier]=result
        return result

    def _net(self,net,levels_seen,nets_seen):
        if net in nets_seen:return True,False
        results=[];nets_seen=nets_seen|{net}
        for component in self.drivers.get(net,[]):
            if component.kind in {41,59}:
                results.append((True,self._completed(component.user_label,levels_seen)));continue
            definition=self.catalog.get(component.kind);symbol=definition.symbol if definition else ''
            if symbol=='com_on':results.append((True,False));continue
            if symbol=='com_off':continue
            values=[self._net(source,levels_seen,nets_seen) for source in self.inputs.get(component.permanent_id,[])]
            if symbol in {'com_and_bit','com_and_3_bit'}:
                possible=bool(values) and all(value[0] for value in values)
                results.append((possible,possible and any(value[1] for value in values)))
            elif symbol in {'com_or_bit','com_or_3_bit'}:
                active=[value for value in values if value[0]]
                results.append((bool(active),bool(active) and all(value[1] for value in active)))
            else:results.append((True,False))
        active=[value for value in results if value[0]]
        return bool(active),bool(active) and all(value[1] for value in active)


def component_budget_issues(project,overrides=None):
    """Use pending/export bytes, including the minimal template's derived defaults."""
    files=compatibility_export_overrides(project,overrides or {})
    def read(identifier,relative):
        key=(identifier,relative)
        return files[key] if key in files else project.read_file(identifier,relative)
    metadata={}
    for level in project.levels():
        meta=MetaDocument.parse(read(level.id,'meta.txt').decode('utf-8-sig'));meta.validate_fields();metadata[level.id]=meta
    catalog=ComponentCatalog()
    regular={item.symbol for item in catalog.all() if item.creatable and not item.developer
             and not item.symbol.startswith(('com_cc_','com_custom','com_verilog'))}
    inventory=None;issues=[]
    for identifier,meta in metadata.items():
        if (meta.get('no_controls',False) or identifier in {'foundry','sandbox'}
                or meta.get('kind') in {'foundry','preview_foundry','preview_architecture'}):continue
        explicit=meta.get('components_available')
        budget=dict(explicit) if isinstance(explicit,dict) else {}
        additions=meta.get('add_components',{})
        if isinstance(additions,dict):
            for symbol,value in additions.items():
                if type(value) is int and (value==-1 or value>0):budget[symbol]=value
        adjustments=meta.get('modify_component_budget',{})
        if isinstance(adjustments,dict):budget.update(adjustments)
        removed=meta.get('remove_components',[])
        if isinstance(removed,list):
            for symbol in removed:budget[symbol]=0
        if any(symbol in regular and type(value) is int and (value==-1 or value>0) for symbol,value in budget.items()):continue
        if explicit is None:
            if inventory is None:
                try:board=decode_circuit(read('main','circuit.data'))
                except (FileNotFoundError,CodecError):board=CircuitData()
                inventory=_PrerequisiteInventory(metadata,board,catalog)
            allowed=regular-{symbol for symbol,value in budget.items() if type(value) is not int or value!=-1 and value<=0}
            if inventory.provides(identifier,allowed):continue
        issues.append(ComponentBudgetIssue(identifier,str(meta.get('title',identifier))))
    return issues
