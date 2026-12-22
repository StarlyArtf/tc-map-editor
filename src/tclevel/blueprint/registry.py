"""Closed node vocabulary; properties never contain executable source."""
from dataclasses import dataclass

@dataclass(frozen=True)
class NodeDefinition:
    kind:str
    title:str
    category:str
    effect:bool=False

_rows=[
 ('entry_input','获取测试输入','入口',True),('entry_check','检查测试输出','入口',True),
 ('return_input','返回输入','返回',True),('return_result','返回测试结果','返回',True),
 ('const','常量','数据'),('cycle','周期编号','数据'),('input_field','读取输入','数据'),
 ('output_field','读取输出','数据'),('output_is_z','输出为高阻','数据'),
 ('arithmetic','算术运算','运算'),('compare','比较','运算'),('boolean','布尔逻辑','运算'),
 ('bitwise','位运算','运算'),('convert','类型转换','运算'),('select','条件选值','运算'),
 ('branch','条件分支','流程',True),('merge','分支合流','流程',True),
 ('local_declare','声明局部变量','变量',True),('local_read','读取局部变量','变量'),('local_set','设置局部变量','变量',True),
 ('to_text','转为文本','文本'),('concat','拼接文本','文本'),('set_error','设置错误信息','测试',True),
 ('ui_text','设置文本 / 单元格','UI',True),('ui_color','设置颜色','UI',True),
 ('ui_hidden','设置可见性','UI',True),('ui_position','设置位置','UI',True),
 ('comment','注释框','组织'),('reroute','连线转接','组织')]
DEFINITIONS={row[0]:NodeDefinition(*row) for row in _rows}
def node_definition(kind):
    if kind not in DEFINITIONS:raise ValueError('未知蓝图节点。')
    return DEFINITIONS[kind]
