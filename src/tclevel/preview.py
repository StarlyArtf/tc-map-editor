"""Editable preview documents; deliberately separate from game-format files."""
from __future__ import annotations
import copy
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class PreviewLevel:
    id: str
    title: str
    category: str = '组合逻辑'
    description: str = '搭建符合输入与输出要求的电路。'
    size: int = 64
    background: int = 5
    no_score: bool = False
    nodes: list = field(default_factory=list)
    edges: list = field(default_factory=list)
    ui: list = field(default_factory=list)
    script: str = ''
    files: dict = field(default_factory=dict)
    kind: str = ''

    def __post_init__(self):
        if not self.kind:
            match=re.search(r'^kind\s*=\s*(\w+)',self.files.get('meta.txt',''),re.M)
            self.kind=match[1] if match else ('misc' if self.id=='main' else 'combinational')

    def ui_source(self):
        lines = []
        for w in self.ui:
            args = [f'id={json.dumps(w["id"], ensure_ascii=False)}']
            for key in ['text', 'file', 'default_text']:
                if key in w:
                    args.append(f'{key}={json.dumps(w[key], ensure_ascii=False)}')
            for key in ['size', 'x', 'y', 'width', 'spacing_y']:
                if key in w:
                    args.append(f'{key}={w[key]}')
            if w.get('hidden'):
                args.append('hidden=true')
            lines.append(f'[{w["kind"]} {" ".join(args)}]')
            if w['kind'] == 'table':
                lines.extend(', '.join(json.dumps(str(v), ensure_ascii=False) for v in row) for row in w.get('rows', []))
                lines.append('[/table]')
            lines.append('')
        return '\n'.join(lines)


def circuit_nodes():
    return [
        dict(id='a', title='A', subtitle='8 位输入', kind='input', x=20, y=55, w=112, h=68),
        dict(id='b', title='B', subtitle='8 位输入', kind='input', x=20, y=225, w=112, h=68),
        dict(id='carry', title='Carry in', subtitle='1 位输入', kind='input', x=220, y=340, w=112, h=68),
        dict(id='adder', title='ADD', subtitle='8 位加法器', kind='gate', x=300, y=135, w=154, h=102),
        dict(id='sum', title='Sum', subtitle='8 位输出', kind='output', x=620, y=90, w=112, h=68),
        dict(id='out', title='Carry out', subtitle='1 位输出', kind='output', x=620, y=260, w=112, h=68),
    ]


DEMO_SCRIPT = '''// 字节加法器 · 示例测试脚本
// 本页面可编辑；原版编译检查尚未接入。

def get_input(cycle: Int) Input {
    let a = U8 random(256)
    let b = U8 random(256)
    let carry = U1 random(2)
    ui_set_text("table[0][1]", `{a}`)
    ui_set_text("table[1][1]", `{b}`)
    return Input { a: a, b: b, carry_in: carry }
}

def check_output(cycle: Int, input: Input,
                 output: Output) TestResult {
    let expected = Int input.a + Int input.b
                 + Int input.carry_in
    if Int output.sum != (expected & 255) {
        set_error("加法结果与预期不一致")
        return fail
    }
    return pass
}
'''


@dataclass
class PreviewProject:
    name: str
    levels: list[PreviewLevel]
    active_level: str = 'main'
    source: str = ''
    views: dict = field(default_factory=dict)
    path: str = ''

    @classmethod
    def example(cls):
        data = [('introduction', '初次连接', '入门'), ('nand_gate', 'NAND 门', '逻辑门'),
                ('not_gate', 'NOT 门', '逻辑门'), ('and_gate', 'AND 门', '逻辑门'),
                ('or_gate', 'OR 门', '逻辑门'), ('xor_gate', 'XOR 门', '逻辑门'),
                ('bit_adder', '半加器', '运算'), ('byte_adder', '字节加法器', '运算'),
                ('counter', '计数器', '时序逻辑'), ('maze', '迷宫', '程序设计')]
        main = PreviewLevel('main', '关卡选择', '地图', '编辑关卡节点与解锁关系。', 700, 8, True)
        positions = [(0,120), (240,120), (480,120), (720,0), (720,240),
                     (480,360), (240,360), (0,360), (0,560), (240,560)]
        for (identifier, title, category), (x, y) in zip(data, positions):
            main.nodes.append(dict(id=identifier, title=title, subtitle=identifier, kind='level',
                                   x=x, y=y, w=178, h=88, category=category))
        main.edges = [('introduction', 'nand_gate'), ('nand_gate', 'not_gate'), ('not_gate', 'and_gate'),
                      ('not_gate', 'or_gate'), ('and_gate', 'xor_gate'), ('or_gate', 'xor_gate'),
                      ('xor_gate', 'bit_adder'), ('bit_adder', 'byte_adder'),
                      ('byte_adder', 'counter'), ('byte_adder', 'maze')]
        levels = [main]
        for identifier, title, category in data:
            ui = [dict(id='table', kind='table', x=36, y=30, size=22, spacing_y=8,
                       rows=[['输入 A', '128', '1000 0000'], ['输入 B', '64', '0100 0000'],
                             ['进位输入', '0', '0'], ['预期输出', '192', '1100 0000'],
                             ['当前输出', '…', '等待运行']]),
                  dict(id='formula', kind='text', x=36, y=246, size=20, text='A + B + Carry in = Sum')]
            levels.append(PreviewLevel(identifier, title, category,
                '将两个 8 位输入相加，并正确处理进位。\n\n当结果超过 255 时，输出进位信号。',
                nodes=circuit_nodes(), edges=[('a', 'adder'), ('b', 'adder'), ('carry', 'adder'),
                                              ('adder', 'sum'), ('adder', 'out')], ui=ui,
                script=DEMO_SCRIPT, files={'label.txt':'{\n  `A`: "输入 A",\n  `B`: "输入 B",\n}\n',
                                         'meta.txt':'kind = combinational\nsize = 64\nbackground = 5\n',
                                         'hint_0.txt':'试着把加法器连接到两个输入。'}))
            levels[-1].kind={'counter':'sequential','maze':'architecture'}.get(identifier,'combinational')
            levels[-1].files['meta.txt']=f'kind = {levels[-1].kind}\nsize = 64\nbackground = 5\n'
        return cls('我的关卡工程', levels)

    @classmethod
    def scan(cls, root: Path):
        """Read directory/text only; circuit graphics remain labeled examples."""
        if not root.is_dir():
            raise ValueError('请选择存在的关卡根目录。')
        project = cls.example()
        levels = []
        for path in sorted(root.iterdir()):
            if not path.is_dir() or not (path / 'meta.txt').is_file():
                continue
            text = (path / 'meta.txt').read_text(encoding='utf-8-sig', errors='replace')
            title = re.search(r'^title\s*=.*?[`"](.+?)[`"]', text, re.M)
            template = copy.deepcopy(project.level('main' if path.name == 'main' else 'byte_adder'))
            template.id = path.name
            template.title = title[1] if title else path.name
            kind=re.search(r'^kind\s*=\s*(\w+)',text,re.M)
            template.kind=kind[1] if kind else 'combinational'
            template.files = {p.name: p.read_text(encoding='utf-8-sig', errors='replace')
                              for p in path.iterdir() if p.is_file() and p.suffix in ('.txt', '.si', '.asm', '.isa')}
            template.script = template.files.get('test.si', '')
            levels.append(template)
        if not levels:
            raise ValueError('该目录中没有找到包含 meta.txt 的关卡文件夹。')
        return cls(root.parent.name + ' · 预览工程', levels,
                   'main' if any(l.id == 'main' for l in levels) else levels[0].id, str(root))

    def level(self, identifier):
        return next(level for level in self.levels if level.id == identifier)

    def validate_id(self, identifier):
        if not re.fullmatch(r'[a-z][a-z0-9_]*', identifier):
            raise ValueError('关卡 ID 使用小写字母开头，只能包含小写字母、数字和下划线。')
        if any(l.id == identifier for l in self.levels):
            raise ValueError('工程中已存在这个关卡 ID。')

    def duplicate_level(self, source_id, new_id):
        self.validate_id(new_id)
        level = copy.deepcopy(self.level(source_id))
        level.id = new_id
        level.title += ' 副本'
        self.levels.append(level)
        return level

    def create_level(self, identifier, title):
        level = self.duplicate_level('byte_adder' if any(l.id == 'byte_adder' for l in self.levels) else self.levels[-1].id, identifier)
        level.title = title
        level.nodes = []
        level.edges = []
        level.ui = []
        return level

    def remove_level(self, identifier):
        if identifier == 'main':
            raise ValueError('关卡选择地图 main 不能删除。')
        if len(self.levels) <= 1:
            raise ValueError('预览工程至少需要保留一个关卡。')
        self.levels = [l for l in self.levels if l.id != identifier]
        for level in self.levels:
            removed = {n['id'] for n in level.nodes if n['id'] == identifier and n['kind'] == 'level'}
            level.nodes = [n for n in level.nodes if n['id'] not in removed]
            level.edges = [e for e in level.edges if not removed.intersection(e)]

    def save(self, path):
        path = Path(path).resolve()
        temp = path.with_suffix(path.suffix + '.tmp')
        if self.source:
            source = Path(self.source).resolve()
            if path.is_relative_to(source) or temp.resolve().is_relative_to(source):
                raise ValueError('请将预览工程保存到原始关卡目录之外，例如“文档”文件夹。')
        payload = asdict(self)
        payload['format'] = 'tc-interface-preview-v1'
        payload['path'] = str(path)
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(path)
        self.path = str(path)

    @classmethod
    def load(cls, path):
        payload = json.loads(Path(path).read_text(encoding='utf-8'))
        if payload.pop('format', '') != 'tc-interface-preview-v1':
            raise ValueError('这不是界面预览工程文件。')
        payload['levels'] = [PreviewLevel(**data) for data in payload['levels']]
        payload['path'] = str(path)
        return cls(**payload)
