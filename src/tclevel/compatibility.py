"""Vanilla bootstrap and original tool levels with blank-project defaults."""
from pathlib import Path
from .codec import CircuitData,Component,Wire,encode_circuit,decode_circuit
from .metadata import MetaDocument,Localized,Symbol,NativeMap

LEGACY_TEMPLATE_ID='vanilla-2.1.334-minimal-v1'
PREVIOUS_TEMPLATE_ID='vanilla-2.1.334-minimal-v2'
V3_TEMPLATE_ID='vanilla-2.1.334-minimal-v3'
TEMPLATE_ID='vanilla-2.1.344-minimal-v4'
TOOL_TEMPLATES=frozenset((PREVIOUS_TEMPLATE_ID,V3_TEMPLATE_ID,TEMPLATE_ID))
SUPPORTED_TEMPLATES=frozenset((LEGACY_TEMPLATE_ID,*TOOL_TEMPLATES))
BOOTSTRAP_LEVELS=('main','introduction','nand_gate','not_gate')
REQUIRED_LEVELS=(*BOOTSTRAP_LEVELS,'foundry','sandbox')
EMPTY_TEST='def get_input(cycle: Int) Input { return Input {} }\n\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return win }\n'
MAP_TEST=EMPTY_TEST.replace('return win','return pass')
MENU_BUDGET_KINDS=frozenset(('combinational','sequential','architecture','misc'))


def basic_component_budget():
    # Vanilla's single-category menu flattens Custom but does not rebase folder
    # paths. Keep a regular category even with an existing multi-folder library.
    return NativeMap({Symbol('com_off'):-1,Symbol('com_on'):-1})


def default_component_budget(project,identifier,meta):
    """Missing-budget export defaults, also used for the editor's preview."""
    config=project.config.get('compatibility',{})
    if identifier=='main' or not isinstance(config,dict) or config.get('template') not in SUPPORTED_TEMPLATES:return None
    if config.get('template') in {V3_TEMPLATE_ID,TEMPLATE_ID} and identifier in REQUIRED_LEVELS:return None
    tool_foundry=config.get('template') in TOOL_TEMPLATES and identifier=='foundry' and meta.get('kind')=='foundry'
    if ((meta.get('kind') not in MENU_BUDGET_KINDS and not tool_foundry) or meta.get('no_controls',False)
            or meta.get('components_available') is not None or meta.get('modify_component_budget') is not None):return None
    return basic_component_budget()


def compatibility_export_overrides(project,overrides):
    """Repair unconfigured minimal-template exports without writing the project."""
    result=dict(overrides)
    config=project.config.get('compatibility',{})
    if not isinstance(config,dict) or config.get('template') not in SUPPORTED_TEMPLATES:return result
    for level in project.levels():
        key=(level.id,'meta.txt')
        raw=result[key] if key in result else project.read_file(*key)
        meta=MetaDocument.parse(raw.decode('utf-8-sig'));meta.validate_fields()
        defaults=default_component_budget(project,level.id,meta)
        if defaults is None:continue
        meta.set('modify_component_budget',defaults)
        result[key]=meta.render().encode('utf-8')
    return result

def minimal_campaign_files(source=None):
    files={}
    def level(name,fields,board,script):
        meta=MetaDocument.parse('')
        for key,value in fields.items():meta.set(key,value)
        files[f'{name}/meta.txt']=meta.render().encode('utf-8')
        files[f'{name}/circuit.data']=encode_circuit(board)
        files[f'{name}/test.si']=script.encode('utf-8')
    def node(identity,label,y):return Component(kind=59,x=-1,y=y,rotation=3,permanent_id=identity,user_label=label,settings=[1],word_size=8,cost_gate=-1)
    # Returning from a tool with no map node can use the native origin camera.
    # Keep the compact bootstrap chain visible there as well.
    main=CircuitData(components=[node(1,'introduction',9),node(2,'nand_gate',0),node(3,'not_gate',-9),Component(kind=2,x=-1,y=15,rotation=3,permanent_id=4,word_size=1,cost_gate=-1)],
        wires=[Wire(points=[(-1,13),(-1,14)]),Wire(points=[(-1,4),(-1,5)]),Wire(points=[(-1,-5),(-1,-4)])])
    level('main',{'kind':Symbol('misc'),'size':700,'no_score':True,'no_panel':True,'no_controls':True,'no_state_ui':True,'background':8,'title':Localized('31337_90000000000001','关卡选择')},main,MAP_TEST)
    import json
    from .game_assets import TEMPLATES,campaign_source
    from .project import ProjectError,within,reject_links
    for package in ('native_bootstrap','native_tools'):
        base=TEMPLATES/package
        names=json.loads((base/'manifest.json').read_bytes())['sha256']
        if source is not None or not all((base/name).is_file() for name in names):
            base=campaign_source(source)
        for name in names:
            file=within(base/name,base)
            reject_links(base/Path(name).parts[0])
            if not file.is_file():raise ProjectError(f'原版关卡缺少 {name}，请检查游戏版本。')
            files[name]=file.read_bytes()
    # Preserve the original tutorial, then activate the existing native tools.
    third=MetaDocument.parse(files['not_gate/meta.txt'].decode('utf-8'))
    third.set('next_level','foundry')
    files['not_gate/meta.txt']=third.render().encode('utf-8')
    # Completing the workshop should not grant the original campaign's probes.
    foundry=MetaDocument.parse(files['foundry/meta.txt'].decode('utf-8'))
    foundry.set('unlocks_components',[])
    files['foundry/meta.txt']=foundry.render().encode('utf-8')
    # Explicit empty adjustments retain inherited NAND and suppress ON/OFF repair.
    for identifier in ('foundry','sandbox'):
        meta=MetaDocument.parse(files[f'{identifier}/meta.txt'].decode('utf-8'))
        meta.set('modify_component_budget',NativeMap())
        files[f'{identifier}/meta.txt']=meta.render().encode('utf-8')
    return files

def compatibility_issues(project,read=None):
    read=read or project.read_file
    config=project.config.get('compatibility',{})
    if not isinstance(config,dict) or config.get('template') not in SUPPORTED_TEMPLATES:return []
    required=REQUIRED_LEVELS if config.get('template') in TOOL_TEMPLATES else BOOTSTRAP_LEVELS
    ids={l.id for l in project.levels()};issues=[]
    for name in required:
        if name not in ids:issues.append(f'原版兼容模板缺少入口：{name}')
    if issues:return issues
    main=decode_circuit(read('main','circuit.data'))
    mapped={c.user_label for c in main.components if c.kind in {41,59}}
    for name in BOOTSTRAP_LEVELS[1:]:
        if name not in mapped:issues.append(f'原版兼容地图缺少关卡节点：{name}')
    meta=MetaDocument.parse(read('not_gate','meta.txt').decode('utf-8-sig'))
    meta.validate_fields()
    if 'level_map' not in meta.get('unlocks_special',[]):issues.append('原版兼容入口 not_gate 必须保留 unlocks_special 中的 level_map。')
    if config.get('template') not in {V3_TEMPLATE_ID,TEMPLATE_ID} and meta.get('complete_on_load') is not True:issues.append('原版兼容入口 not_gate 必须保留 complete_on_load = true，以免空白电路卡在原版强制教学中。')
    if config.get('template') in TOOL_TEMPLATES:
        reachable=set()
        for identifier in mapped:
            while identifier in ids and identifier not in reachable:
                reachable.add(identifier)
                next_meta=MetaDocument.parse(read(identifier,'meta.txt').decode('utf-8-sig'));next_meta.validate_fields()
                identifier=next_meta.get('next_level')
        if 'foundry' not in reachable:
            issues.append('工坊 foundry 未显示在地图中时，需通过已映射关卡的 next_level 衔接 foundry（默认 not_gate → foundry），以激活游戏自带的工坊和沙盒入口。')
        for name,kind in (('foundry','foundry'),('sandbox','architecture')):
            tool=MetaDocument.parse(read(name,'meta.txt').decode('utf-8-sig'));tool.validate_fields()
            if tool.get('kind')!=kind:issues.append(f'原版兼容工具 {name} 必须保留 kind = {kind}。')
            if name=='foundry' and tool.get('complete_on_load') is not True:issues.append('原版兼容工坊 foundry 必须保留 complete_on_load = true，以解锁沙盒入口。')
    return issues
