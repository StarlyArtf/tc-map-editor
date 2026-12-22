"""Strict native circuit codec, based on Stuffe/save_monger 2ef0e5b (CC0).

Read primary v7/v13/v14/v15/v16 boards; preserve unchanged files byte-for-byte.
Edited older boards use the upstream v16 layout, preserving numeric kinds.
"""
from dataclasses import dataclass,field
import copy
import struct


class CodecError(ValueError):pass


MAX_BYTES=64*1024*1024
DIRECTIONS=((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))
OLD_STRINGS={46,87,94,101}


class Reader:
    def __init__(self,data):self.data=data;self.pos=0
    def take(self,size):
        if size<0 or self.pos+size>len(self.data):raise CodecError(f'电路数据在偏移 {self.pos} 被截断。')
        result=self.data[self.pos:self.pos+size];self.pos+=size;return result
    def number(self,fmt):return struct.unpack('<'+fmt,self.take(struct.calcsize('<'+fmt)))[0]
    def text(self):
        data=self.take(self.number('H'))
        # Preserve even non-UTF8 legacy labels on reserialization.
        return data.decode('utf-8',errors='surrogateescape')
    def count(self,fmt='H',minimum=1):
        value=self.number(fmt)
        if value<0 or value>(len(self.data)-self.pos)//minimum:raise CodecError(f'偏移 {self.pos} 处记录数量无效：{value}')
        return value
    def point(self):return self.number('h'),self.number('h')


def decompress_raw(data):
    reader=Reader(data);length=0
    for shift in range(0,35,7):
        value=reader.number('B');length|=(value&127)<<shift
        if value<128:break
    else:raise CodecError('Snappy 长度前缀无效。')
    if length>MAX_BYTES:raise CodecError('电路解压数据过大。')
    output=bytearray()
    while reader.pos<len(data) and len(output)<length:
        tag=reader.number('B');kind=tag&3
        if kind==0:
            size=tag>>2
            if size>=60:size=int.from_bytes(reader.take(size-59),'little')
            size+=1
            if len(output)+size>length:raise CodecError('Snappy 字面量超出声明长度。')
            output.extend(reader.take(size))
        else:
            if kind==1:size=((tag>>2)&7)+4;offset=((tag>>5)<<8)|reader.number('B')
            else:size=(tag>>2)+1;offset=reader.number('H' if kind==2 else 'I')
            if not 0<offset<=len(output):raise CodecError('Snappy 回引偏移无效。')
            if len(output)+size>length:raise CodecError('Snappy 回引超出声明长度。')
            for _ in range(size):output.append(output[-offset])
    if reader.pos!=len(data) or len(output)!=length:raise CodecError('Snappy 数据长度不匹配。')
    return bytes(output)


def compress_raw(data):
    if len(data)>MAX_BYTES:raise CodecError('电路数据过大。')
    output=bytearray();size=len(data)
    while size>=128:output.append((size&127)|128);size>>=7
    output.append(size)
    if data:
        size=len(data)-1
        if size<60:output.append(size<<2)
        else:
            width=(size.bit_length()+7)//8;output.append((59+width)<<2);output.extend(size.to_bytes(width,'little'))
        output.extend(data)
    return bytes(output)


class Writer:
    def __init__(self):self.data=bytearray()
    def number(self,fmt,value):
        try:self.data.extend(struct.pack('<'+fmt,value))
        except (struct.error,OverflowError) as error:raise CodecError(f'字段超出 {fmt} 的原版保存范围：{value}') from error
    def text(self,text):
        data=text.encode('utf-8',errors='surrogateescape');self.number('H',len(data));self.data.extend(data)
    def point(self,point):self.number('h',point[0]);self.number('h',point[1])


@dataclass
class Component:
    kind:int=0
    x:int=0
    y:int=0
    rotation:int=0
    permanent_id:int=0
    user_label:str=''
    custom_string:str=''
    settings:list=field(default_factory=list)
    buffer_size:int=0
    ui_order:int=0
    word_size:int=1
    is_immutable:bool=False
    cost_gate:int=0
    cost_delay:int=0
    little_endian:bool=True
    init_data:int=0
    linked:list=field(default_factory=list)
    selected_programs:list=field(default_factory=list)
    custom_id:int=0
    custom_word_sizes:list=field(default_factory=list)
    legacy:dict=field(default_factory=dict)


@dataclass
class Wire:
    color:int=0
    comment:str=''
    points:list=field(default_factory=list)


@dataclass
class CircuitData:
    version:int=16
    header:dict=field(default_factory=dict)
    components:list=field(default_factory=list)
    wires:list=field(default_factory=list)
    original:bytes=b''
    snapshot:object=None

    def signature(self):return self.header,self.components,self.wires


def _component(reader,version):
    c=Component(kind=reader.number('H'));c.x,c.y=reader.point();c.rotation=reader.number('B')
    c.permanent_id=reader.number('q')
    if version>=15:c.user_label=reader.text();c.custom_string=reader.text()
    elif c.kind in OLD_STRINGS:c.custom_string=reader.text()
    else:c.user_label=reader.text()
    c.settings=[reader.number('Q') for _ in range(reader.count(minimum=8))]
    c.buffer_size=reader.number('q');c.ui_order=reader.number('h');c.word_size=reader.number('q')
    if version==7:
        c.legacy['linked_id']=reader.number('q')
        if c.kind==78:
            c.custom_id=reader.number('q');c.custom_word_sizes=[(reader.number('q'),reader.number('q')) for _ in range(reader.count(minimum=16))]
            c.legacy['linked_word_sizes']=[(reader.number('q'),reader.number('q')) for _ in range(reader.count(minimum=16))]
        elif c.kind in {50,82,83,88,90,91}:
            c.selected_programs=[(reader.text(),reader.text()) for _ in range(reader.count(minimum=4))]
            c.linked=[(reader.number('q'),reader.number('q'),reader.text(),0,0) for _ in range(reader.count(minimum=18))]
    else:
        c.is_immutable=bool(reader.number('B'))
        if version>=14:c.cost_gate=reader.number('q');c.cost_delay=reader.number('q')
        c.little_endian=bool(reader.number('B'));c.init_data=reader.number('B')
        c.linked=[(reader.number('q'),reader.number('q'),reader.text(),reader.number('q'),reader.number('q')) for _ in range(reader.count(minimum=34))]
        c.selected_programs=[(reader.text(),reader.text()) for _ in range(reader.count(minimum=4))]
        if c.kind==78:
            c.custom_id=reader.number('q');c.custom_word_sizes=[(reader.number('q'),reader.number('q')) for _ in range(reader.count(minimum=16))]
    return c


def decode_circuit(payload):
    if not payload:raise CodecError('电路文件为空。')
    version=payload[0]
    if version not in {7,12,13,14,15,16}:raise CodecError(f'尚不支持电路版本 v{version}；原始文件保留。')
    reader=Reader(decompress_raw(payload[1:]));header={}
    for name,fmt in [('custom_id','q'),('reserved','I'),('gate','q'),('delay','q'),('menu_visible','B'),('clock_speed','Q')]:header[name]=reader.number(fmt)
    header['dependencies']=[reader.number('q') for _ in range(reader.count(minimum=8))]
    header['description']=reader.text()
    if version==7:header['legacy_point']=reader.point()
    header['sync']=reader.number('B');header['architecture_score']=reader.number('H')
    header['player_data']=reader.take(reader.number('H'));header['legacy_description']=reader.text()
    if version>=13 and header['custom_id']!=0:header['design']=reader.take(512)
    components=[_component(reader,version) for _ in range(reader.count('q',minimum=15))]
    wires=[]
    for _ in range(reader.count('q',minimum=7)):
        wire=Wire(color=reader.number('B'),comment=reader.text(),points=[reader.point()])
        segment=reader.number('B' if version<=12 else 'H')
        if version<=12 and segment==32:wire.points.append(reader.point())
        else:
            while True:
                length=segment&(31 if version<=12 else 8191)
                if length==0:break
                direction=DIRECTIONS[segment>>(5 if version<=12 else 13)];x,y=wire.points[-1]
                wire.points.append((x+direction[0]*length,y+direction[1]*length))
                segment=reader.number('B' if version<=12 else 'H')
        if version<16:wire.points.reverse()
        wires.append(wire)
    if reader.pos!=len(reader.data):raise CodecError(f'电路末尾存在 {len(reader.data)-reader.pos} 字节未识别数据；拒绝不完整解析。')
    circuit=CircuitData(version,header,components,wires,bytes(payload));circuit.snapshot=copy.deepcopy(circuit.signature());return circuit


def encode_circuit(circuit):
    if circuit.original and circuit.signature()==circuit.snapshot:return circuit.original
    writer=Writer();header=circuit.header
    for name,fmt,default in [('custom_id','q',0),('reserved','I',0),('gate','q',0),('delay','q',0),('menu_visible','B',1),('clock_speed','Q',10000000)]:writer.number(fmt,header.get(name,default))
    values=header.get('dependencies',[]);writer.number('H',len(values))
    for value in values:writer.number('q',value)
    writer.text(header.get('description',''));writer.number('B',header.get('sync',0));writer.number('H',header.get('architecture_score',0))
    player=header.get('player_data',b'');writer.number('H',len(player));writer.data.extend(player);writer.text(header.get('legacy_description',''))
    if header.get('custom_id',0):
        design=header.get('design',b'\0'*512)
        if len(design)!=512:raise CodecError('自定义元件图像必须为 512 字节。')
        writer.data.extend(design)
    writer.number('q',len(circuit.components))
    for c in circuit.components:
        writer.number('H',c.kind);writer.point((c.x,c.y));writer.number('B',c.rotation);writer.number('q',c.permanent_id)
        writer.text(c.user_label);writer.text(c.custom_string);writer.number('H',len(c.settings))
        for value in c.settings:writer.number('Q',value)
        for fmt,value in [('q',c.buffer_size),('h',c.ui_order),('q',c.word_size),('B',int(c.is_immutable)),('q',c.cost_gate),('q',c.cost_delay),('B',int(c.little_endian)),('B',c.init_data)]:writer.number(fmt,value)
        writer.number('H',len(c.linked))
        for permanent_id,inner_id,name,offset,bits in c.linked:
            writer.number('q',permanent_id);writer.number('q',inner_id);writer.text(name);writer.number('q',offset);writer.number('q',bits)
        writer.number('H',len(c.selected_programs))
        for key,value in c.selected_programs:writer.text(key);writer.text(value)
        if c.kind==78:
            writer.number('q',c.custom_id);writer.number('H',len(c.custom_word_sizes))
            for permanent_id,bits in c.custom_word_sizes:writer.number('q',permanent_id);writer.number('q',bits)
    writer.number('q',len(circuit.wires))
    for wire in circuit.wires:
        if not wire.points:raise CodecError('导线缺少起点。')
        writer.number('B',wire.color);writer.text(wire.comment);writer.point(wire.points[0])
        for a,b in zip(wire.points,wire.points[1:]):
            dx,dy=b[0]-a[0],b[1]-a[1]
            if dx and dy and abs(dx)!=abs(dy):raise CodecError('原版导线只支持水平、垂直或 45 度线段。')
            direction=((dx>0)-(dx<0),(dy>0)-(dy<0));length=max(abs(dx),abs(dy))
            if not length:continue
            if not all(-32768<=v<=32767 for v in b):raise CodecError('导线端点超出原版坐标范围。')
            index=DIRECTIONS.index(direction)
            while length:
                size=min(length,8191);writer.number('H',(index<<13)|size);length-=size
        writer.number('H',0)
    return b'\x10'+compress_raw(bytes(writer.data))
