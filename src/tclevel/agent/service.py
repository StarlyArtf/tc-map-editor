"""Transport-independent commands operating on the editor Workspace."""
import copy
import hashlib
import json
import uuid
from dataclasses import asdict
from pathlib import Path
from ..metadata import MetaDocument, Localized, Symbol, display_value
from ..project import Project
from ..workspace import Workspace

class AgentError(ValueError):
    def __init__(self, code, message):
        super().__init__(message); self.code = code

SPEAKERS = ('mentor_centered','mentor_left','mentor_smile','info_centered','info_left')
FIELDS = {'title','kind','hint_kind','size','background','tests','cycle_past_fail','no_score','optional',
          'no_panel','no_controls','no_state_ui','immutable_isa','max_gate','max_delay',
          'unlocks_components','unlocks_pages','unlocks_levels','next_levels','next_level','copy_solution_to_level',
          'copy_solution_to_foundry','shared_data_folder','components_available','modify_component_budget'}
MUTATIONS = {'level.create','level.copy','level.update','script.update','dialogue.patch','project.save','project.export','level.undo'}

def is_text_entry(value):
    return isinstance(value,tuple) and len(value)==2 and str(value[0]) in SPEAKERS and isinstance(value[1],(str,Localized))


class AgentService:
    def __init__(self, workspace=None, open_project=None, changed=None):
        self.workspace=workspace; self.open_project=open_project; self.changed=changed
        self.session_id=uuid.uuid4().hex; self.ids={}; self.counter=0

    def revision(self):
        h=hashlib.sha256()
        h.update(self.session_id.encode()); h.update(str(self.counter).encode())
        if self.workspace:
            from ..project import reject_links
            reject_links(self.workspace.project.root)
            for path in sorted(self.workspace.project.root.rglob('*')):
                if path.is_file():
                    h.update(path.relative_to(self.workspace.project.root).as_posix().encode()); h.update(path.read_bytes())
            for key,doc in sorted({**self.workspace.documents,**{'shared:'+k:v for k,v in self.workspace.shared_documents.items()}}.items()):
                h.update(key.encode())
                for name,text in sorted(doc.texts.items()):h.update(name.encode());h.update(text.bytes())
                if getattr(doc,'_logic',None) and doc._logic.blueprint:
                    from ..blueprint.model import dump_blueprint
                    h.update(dump_blueprint(doc._logic.blueprint))
                if getattr(doc,'_unified_logic',None) and doc._unified_logic.graph:h.update(doc._unified_logic.graph.dump_bytes())
                if getattr(doc,'circuit',None):
                    from ..codec import encode_circuit
                    h.update(encode_circuit(doc.circuit.data))
        return h.hexdigest()

    def call(self, name, args):
        from .protocol import validate
        validate(name,args)
        if name=='capabilities':return {'protocol_version':'1.0','tools':list(TOOL_SCHEMAS),'speakers':list(SPEAKERS),'metadata_fields':sorted(FIELDS),'dialogue_sections':['opening','completion'],'session_id':self.session_id,'revision':self.revision()}
        if name=='project.create':
            if args['expected_revision']!=self.revision():raise AgentError('REVISION_CONFLICT','State changed; read capabilities again.')
            if self.workspace and self.workspace.dirty:raise AgentError('UNSAVED_CHANGES','Save pending edits before creating another project.')
            source=Path(args['source']) if 'source' in args else None
            if source is not None and (source/'campaign/main/meta.txt').is_file():source=source/'campaign'
            try:project=Project.create(source,Path(args['destination'])) if source is not None else Project.create_original(Path(args['destination']))
            except (ValueError,OSError) as error:raise AgentError('VALIDATION_FAILED','Cannot import campaign; verify source, new destination and permissions.') from error
            self.workspace=self.open_project(project) if self.open_project else Workspace(project)
            self.session_id=uuid.uuid4().hex;self.ids={}
            return {'created':True,'name':project.name,'session_id':self.session_id,'revision':self.revision()}
        if name=='project.open':
            if self.workspace and self.workspace.dirty:raise AgentError('UNSAVED_CHANGES','Save pending edits before opening another project.')
            try:project=Project.open(Path(args['manifest']))
            except (ValueError,OSError) as error:raise AgentError('INVALID_ARGUMENT','Cannot open the selected project.') from error
            self.workspace=self.open_project(project) if self.open_project else Workspace(project)
            self.session_id=uuid.uuid4().hex;self.ids={}
            return {'session_id':self.session_id,'revision':self.revision()}
        if name not in TOOL_SCHEMAS:raise AgentError('UNSUPPORTED_OPERATION','Unknown tool.')
        if not self.workspace:raise AgentError('PROJECT_NOT_OPEN','Open a project first.')
        if name in MUTATIONS:
            if args.get('expected_revision')!=self.revision():raise AgentError('REVISION_CONFLICT','State changed; read again before writing.')
            for doc in [*self.workspace.documents.values(),*self.workspace.shared_documents.values()]:
                for text in doc.texts.values():
                    disk=text.path.read_bytes() if text.path.exists() else b''
                    if disk!=text.original:raise AgentError('EXTERNAL_FILE_CONFLICT','A project file changed outside this session.')
        try:
            result=self._dispatch(name,args)
        except AgentError:raise
        except (ValueError,KeyError,TypeError,OSError) as error:
            raise AgentError('VALIDATION_FAILED','Operation failed: '+type(error).__name__+'. Check arguments and project state.') from error
        if name in MUTATIONS:
            self.counter+=1
            if self.changed:self.changed(args.get('level_id'))
        result['revision']=self.revision();result['session_id']=self.session_id
        return result

    def _doc(self, args):
        key=args['level_id'];self.workspace.project.level_path(key)
        return self.workspace.document(key)

    def _dispatch(self,name,a):
        w=self.workspace;p=w.project
        if name=='level.list':return {'levels':[{'level_id':x.id,'title':str(w.document(x.id).title),'dirty':w.document(x.id).dirty} for x in p.levels()]}
        if name=='level.create':
            p.create_level(a['level_id'],a['title'],a.get('kind','combinational'));return {'created':a['level_id'],'persisted':True}
        if name=='level.copy':
            if w.dirty:raise AgentError('UNSAVED_CHANGES','Save edits before copying a level.')
            p.copy_level(a['source_id'],a['level_id']);return {'created':a['level_id'],'persisted':True}
        if name=='project.save':
            saved=[]
            try:
                documents=[*w.documents.values(),*w.shared_documents.values()]
                for doc in documents:
                    prepare=getattr(doc,'prepare_save',None)
                    if prepare:prepare()
                for doc in documents:doc.check_save_conflicts()
                for doc in documents:
                    if doc.dirty:doc.save();saved.append(doc.id)
            except Exception as error:raise AgentError('SAVE_FAILED','Save failed; completed levels: '+', '.join(saved)) from error
            return {'saved':saved,'atomic':False}
        if name=='project.export':
            from ..blueprint.export import prepare_blueprint_export
            from ..exporting import export_campaign
            from ..compiler_paths import compiler_file,project_compiler
            game=a.get('game') or project_compiler(p)
            if compiler_file(game) is None:raise AgentError('COMPILER_MISSING','Configure the original game compiler before exporting.')
            from ..simplex import check_script
            for info in p.levels():
                item=w.document(info.id)
                result=check_script(p,info.id,item.text_document('test.si').text,game=game,circuit=item.circuit.data if item.circuit else None,workspace=w)
                if result.status!='ok':raise AgentError('VALIDATION_FAILED','Compile check failed for '+info.id+': '+result.status)
            plan=prepare_blueprint_export(w,game,allow_unchecked=False)
            plan.assert_current(w)
            export_campaign(p,Path(a['destination']),overrides=plan.overrides,before_publish=lambda:plan.assert_current(w))
            return {'exported':True,'compiled':plan.checked,'runtime_verified':False}
        doc=self._doc(a)
        if name.startswith('dialogue.') and doc.metadata_error:raise AgentError('VALIDATION_FAILED','Repair metadata before editing dialogue.')
        if name=='level.read':
            if doc.metadata_error:raise AgentError('VALIDATION_FAILED','Level metadata cannot be parsed.')
            from ..host_context import describe_io
            return {'level_id':doc.id,'metadata':{k:display_value(doc.metadata.get_raw(k)) for k in doc.metadata.entries if k not in {'dialogue','post_mortem'}},'ports':asdict(describe_io(doc.circuit.data)) if doc.circuit else None,'dirty':doc.dirty}
        if name=='level.update':
            patch=a['patch']
            if not isinstance(patch,dict) or set(patch)-FIELDS:raise AgentError('INVALID_ARGUMENT','Unknown metadata field.')
            meta=MetaDocument.parse(doc.text_document('meta.txt').text)
            from ..catalog import ComponentCatalog
            component_symbols={x.symbol for x in ComponentCatalog().all()}
            for k,v in patch.items():
                if k in {'components_available','modify_component_budget'} and isinstance(v,dict) and (set(v)-component_symbols):raise AgentError('INVALID_ARGUMENT','Unknown component symbol.')
                if k=='unlocks_components' and (not isinstance(v,list) or any(not isinstance(x,str) or x not in component_symbols for x in v)):raise AgentError('INVALID_ARGUMENT','Unknown unlock component.')
                if k in {'copy_solution_to_level','unlocks_levels','next_levels'}:
                    if not isinstance(v,list) or any(not isinstance(x,str) for x in v):raise AgentError('INVALID_ARGUMENT','Expected level IDs.')
                    for target in v:p.level_path(target)
                if k=='next_level':p.level_path(v)
                if k in {'components_available','modify_component_budget'} and isinstance(v,dict):
                    from ..metadata import NativeMap
                    v=NativeMap({Symbol(key):value for key,value in v.items()})
                if k=='unlocks_components':v=[Symbol(x) for x in v]
                meta.set(k,v)
            meta.validate_fields()
            for key in {'size','tests','background','cycle_past_fail','max_gate','max_delay'} & set(patch):
                if patch[key]<0:raise AgentError('INVALID_ARGUMENT','Numeric limits must not be negative.')
            if 'title' in patch and not isinstance(patch['title'],str):raise AgentError('INVALID_ARGUMENT','Title must be text.')
            if meta.get('kind') not in {'misc','combinational','sequential','architecture','foundry','isa_test'}:raise AgentError('INVALID_ARGUMENT','Unknown level kind.')
            doc.text_document('meta.txt').set_text(meta.render());doc.refresh_metadata();return {'updated':sorted(patch)}
        if name=='level.undo':
            target=a.get('target','metadata')
            if target not in {'metadata','script'}:raise AgentError('INVALID_ARGUMENT','Unknown undo target.')
            doc.text_document('meta.txt' if target=='metadata' else 'test.si').undo();doc.refresh_metadata();self.ids={};return {'undone':True}
        if name=='script.read':
            from ..script_source import resolve_script
            source=resolve_script(p,doc.id,workspace=w)
            return {'text':source.source,'managed':doc.logic.mode=='blueprint','shared':source.shared,'origin':source.origin}
        if name=='script.update':
            from ..script_source import resolve_script
            if resolve_script(p,doc.id,workspace=w).shared:raise AgentError('SCRIPT_SOURCE_SHARED','Shared scripts are read-only through this level; edit the owning resource in the editor.')
            if doc.logic.mode=='blueprint':raise AgentError('SCRIPT_SOURCE_MANAGED','Convert to handwritten script in the editor first.')
            if not isinstance(a['text'],str):raise AgentError('INVALID_ARGUMENT','Script text must be a string.')
            doc.text_document('test.si').set_text(a['text']);return {'updated':True}
        if name=='level.check':
            from ..simplex import check_script
            result=check_script(p,doc.id,doc.text_document('test.si').text,game=a.get('game'),circuit=doc.circuit.data if doc.circuit else None,workspace=w)
            return {'status':result.status,'coverage':result.context_status,'diagnostics':[asdict(d) for d in result.diagnostics],'runtime_verified':False}
        if name.startswith('dialogue.'):
            section={'opening':'dialogue','completion':'post_mortem'}.get(a.get('section'))
            if not section:raise AgentError('INVALID_ARGUMENT','Unknown dialogue section.')
            meta=MetaDocument.parse(doc.text_document('meta.txt').text);values=meta.get_raw(section,[])
            key=(doc.id,section);digest=repr(values)
            old=self.ids.get(key)
            if not old or old[0]!=digest:old=(digest,[uuid.uuid4().hex for _ in values]);self.ids[key]=old
            ids=list(old[1])
            if name=='dialogue.read':
                entries=[]
                for id,value in zip(ids,values):
                    if is_text_entry(value):
                        entries.append({'entry_id':id,'type':'text','speaker':str(value[0]),'text':display_value(value[1]),'localized':isinstance(value[1],Localized)})
                    else:entries.append({'entry_id':id,'type':'action','readonly':True})
                return {'entries':entries}
            operations=a['operations']
            if not isinstance(operations,list):raise AgentError('INVALID_ARGUMENT','Operations must be a list.')
            values=copy.deepcopy(values)
            for op in operations:
                if not isinstance(op,dict) or set(op)-{'op','entry_id','text','speaker','before'}:raise AgentError('INVALID_ARGUMENT','Invalid dialogue operation fields.')
                kind=op.get('op')
                if kind=='insert' and 'text' not in op or kind in {'update','remove','move'} and not isinstance(op.get('entry_id'),str):raise AgentError('INVALID_ARGUMENT','Missing text or entry_id.')
                if kind not in {'insert','update','remove','move'}:raise AgentError('INVALID_ARGUMENT','Unknown dialogue operation.')
                if kind=='insert':
                    speaker=op.get('speaker','mentor_centered');text=op['text']
                    if speaker not in SPEAKERS or not isinstance(text,str):raise AgentError('INVALID_ARGUMENT','Invalid dialogue text or speaker.')
                    before=op.get('before');index=ids.index(before) if before else len(ids)
                    text=Localized('31337_'+str(uuid.uuid4().int % (10**14)),text)
                    values.insert(index,(Symbol(speaker),text));ids.insert(index,uuid.uuid4().hex);continue
                index=ids.index(op['entry_id']);value=values[index]
                if kind=='update':
                    if not is_text_entry(value):raise AgentError('UNSUPPORTED_OPERATION','Action entries are read-only.')
                    speaker=op.get('speaker',str(value[0]));text=op.get('text',display_value(value[1]))
                    if speaker not in SPEAKERS or not isinstance(text,str):raise AgentError('INVALID_ARGUMENT','Invalid text or speaker.')
                    if isinstance(value[1],Localized):
                        def occurrences(item):
                            if isinstance(item,Localized):return int(item.key==value[1].key)
                            if isinstance(item,(list,tuple)):return sum(occurrences(x) for x in item)
                            if isinstance(item,dict):return sum(occurrences(x) for x in item.values())
                            return 0
                        count=0
                        for info in p.levels():
                            other=w.document(info.id)
                            if other.metadata_error:raise AgentError('LOCALIZATION_CONFLICT','Cannot verify localization references in invalid metadata.')
                            count+=sum(occurrences(other.metadata.get_raw(field)) for field in other.metadata.entries)
                        if count>1:raise AgentError('LOCALIZATION_CONFLICT','Shared localized entry requires manual review.')
                        text=Localized(value[1].key,text)
                    values[index]=(Symbol(speaker),text)
                else:
                    if not is_text_entry(value):raise AgentError('UNSUPPORTED_OPERATION','Action entries are read-only.')
                    entry_id=ids.pop(index);value=values.pop(index)
                    if kind=='move':
                        before=op.get('before');index=ids.index(before) if before else len(ids);ids.insert(index,entry_id);values.insert(index,value)
            meta.set(section,values);meta.validate_fields();doc.text_document('meta.txt').set_text(meta.render());doc.refresh_metadata();self.ids[key]=(repr(values),ids)
            return {'updated':True,'entries':len(values)}
        raise AgentError('UNSUPPORTED_OPERATION','Unknown operation.')

# Schemas are also used by MCP clients for tool discovery.
def schema(properties=None,required=()):
    return {'type':'object','properties':properties or {},'required':list(required),'additionalProperties':False}
S={'type':'string'}
TOOL_SCHEMAS={
 'project.create':schema({'source':S,'destination':S,'expected_revision':S},['destination','expected_revision']),
 'capabilities':schema(), 'project.open':schema({'manifest':S},['manifest']),
 'level.list':schema(), 'level.read':schema({'level_id':S},['level_id']),
 'level.create':schema({'level_id':S,'title':S,'kind':S,'expected_revision':S},['level_id','title','expected_revision']),
 'level.copy':schema({'source_id':S,'level_id':S,'expected_revision':S},['source_id','level_id','expected_revision']),
 'level.update':schema({'level_id':S,'patch':{'type':'object'},'expected_revision':S},['level_id','patch','expected_revision']),
 'script.read':schema({'level_id':S},['level_id']),
 'script.update':schema({'level_id':S,'text':S,'expected_revision':S},['level_id','text','expected_revision']),
 'dialogue.read':schema({'level_id':S,'section':{'enum':['opening','completion']}},['level_id','section']),
 'dialogue.patch':schema({'level_id':S,'section':{'enum':['opening','completion']},'operations':{'type':'array','items':{'type':'object'}},'expected_revision':S},['level_id','section','operations','expected_revision']),
 'level.check':schema({'level_id':S,'game':S},['level_id']),
 'level.undo':schema({'level_id':S,'target':{'enum':['metadata','script']},'expected_revision':S},['level_id','expected_revision']),
 'project.save':schema({'expected_revision':S},['expected_revision']),
 'project.export':schema({'destination':S,'game':S,'expected_revision':S},['destination','expected_revision'])}

TOOL_SCHEMAS['dialogue.patch']['properties']['operations']['items'] = {
    'type':'object', 'properties': {
        'op': {'enum':['insert','update','remove','move']},
        'entry_id': {'type':'string'}, 'text': {'type':'string'},
        'speaker': {'type':'string','enum':list(SPEAKERS)},
        'before': {'type':'string'}
    }, 'required':['op'], 'additionalProperties':False
}
