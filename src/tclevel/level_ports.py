"""Native level ports that can be converted to foundry pins on completion."""

SINGLE_PORT_KINDS=frozenset((60,61,68,69,106,58))
FOUNDRY_PORT_KINDS=frozenset((106,58))
FOUNDRY_KIND_MAP={60:106,61:106,68:58,69:58}
ORDINARY_PORT_KINDS=frozenset((40,60,61,62,63,64,65,68,69,70,73,74,75,77))
PORT_NAMES={60:'关卡输入（1位）',61:'关卡输入',68:'关卡输出（1位）',69:'关卡输出',
            106:'关卡输入',58:'关卡输出'}


def port_display_name(definition):
    return PORT_NAMES.get(definition.kind,definition.name)


def foundry_port_issues(board,metadata):
    if not metadata.get('copy_solution_to_foundry'):return []
    result=[]
    for c in board.components:
        if c.kind not in ORDINARY_PORT_KINDS:continue
        name=c.user_label or str(c.permanent_id)
        result.append(f'工坊元件端口 {name} 无法自动配置为元件接口；请改用单引脚的“关卡输入／输出”总线端口，并重新连接对应信号。')
    return result


def prepare_foundry_overrides(project,overrides=None):
    """Sync native port types to effective export metadata, without source writes."""
    from .codec import CodecError,decode_circuit,encode_circuit
    from .metadata import MetaDocument
    from .circuit import CircuitDocument
    files=dict(overrides or {})
    def read(identifier,relative):
        key=(identifier,relative)
        return files[key] if key in files else project.read_file(identifier,relative)
    for level in project.levels():
        metadata=MetaDocument.parse(read(level.id,'meta.txt').decode('utf-8-sig'))
        enabled=bool(metadata.get('copy_solution_to_foundry'))
        try:data=decode_circuit(read(level.id,'circuit.data'))
        except FileNotFoundError:continue
        except CodecError:
            # Unknown boards in unrelated ordinary levels are opaque data.
            # Preserve them rather than turning interface cleanup into a new
            # format requirement for campaign-wide snapshot exports.
            if enabled:raise
            continue
        kinds=FOUNDRY_KIND_MAP if enabled else FOUNDRY_PORT_KINDS
        if not any(c.kind in kinds for c in data.components):continue
        document=CircuitDocument(data);document.port_conversion_enabled=enabled
        document.normalize_foundry_ports();files[level.id,'circuit.data']=encode_circuit(document.data)
    return files
