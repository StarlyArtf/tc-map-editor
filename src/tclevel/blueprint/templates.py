"""Ordinary editable graph templates, never special compiler paths."""
import uuid
from .model import BlueprintDocument,Graph,Node,Edge

class Builder:
    def __init__(self,graph):self.g=graph;self.index=0
    def node(self,kind,**props):
        self.index+=1;identity=uuid.uuid5(uuid.NAMESPACE_URL,f'tclevel/{self.g.function}/{self.index}').hex
        n=Node(identity,kind,props,x=((self.index-1)%5)*260,y=((self.index-1)//5)*180);self.g.nodes[n.id]=n;return n
    def wire(self,a,port,b,target):
        edge=Edge(uuid.uuid5(uuid.NAMESPACE_URL,f'{a.id}/{port}/{b.id}/{target}').hex,(a.id,port),(b.id,target));self.g.edges.append(edge)
    def value(self,kind,**props):return self.node(kind,**props)

def make_empty_blueprint(context):
    document=BlueprintDocument()
    for function in ['get_input','check_output']:
        g=Graph(uuid.uuid5(uuid.NAMESPACE_URL,function).hex,function);document.graphs[g.id]=g;b=Builder(g)
        entry=b.node('entry_input' if function=='get_input' else 'entry_check');g.entry=entry.id
        ret=b.node('return_input' if function=='get_input' else 'return_result',**({} if function=='get_input' else {'result':'pass'}));b.wire(entry,'exec',ret,'exec')
        if function=='get_input':
            for f in context.io.inputs:b.wire(b.node('const',type=f'U{f.width}',value=0),'value',ret,f.name)
    return document

def make_adder_blueprint(context,input_a_id,input_b_id,output_id,table_id):
    fields=[context.field(i,'in') for i in [input_a_id,input_b_id]];out=context.field(output_id,'out')
    if any(f.width!=8 for f in fields+[out]):raise ValueError('加法模板需要两个 U8 输入和一个 U8 输出。')
    target=context.ui_targets.get(table_id)
    if not target or target.kind!='table' or len(target.columns)<2 or min(target.columns[:2])<2:raise ValueError('加法模板需要至少两行两列的表格。')
    doc=BlueprintDocument()
    for function in ['get_input','check_output']:
        g=Graph(uuid.uuid5(uuid.NAMESPACE_URL,function).hex,function);doc.graphs[g.id]=g;b=Builder(g)
        entry=b.node('entry_input' if function=='get_input' else 'entry_check');g.entry=entry.id
        cycle=b.node('cycle')
        if function=='get_input':
            ret=b.node('return_input');b.wire(entry,'exec',ret,'exec')
            for f,values in zip(fields,[(0,12,255),(0,34,1)]):
                default=b.node('const',type='U8',value=values[2])
                for index in [1,0]:
                    compare=b.node('compare',type='Int',op='==',b=index);b.wire(cycle,'value',compare,'a')
                    choose=b.node('select',type='U8',true=values[index]);b.wire(compare,'value',choose,'condition');b.wire(default,'value',choose,'false');default=choose
                b.wire(default,'value',ret,f.name)
            for f in context.io.inputs:
                if f not in fields:b.wire(b.node('const',type=f'U{f.width}',value=0),'value',ret,f.name)
        else:
            reads=[b.node('input_field',binding={'component_id':f.component_id,'direction':'in','width':8}) for f in fields]
            expected=b.node('arithmetic',type='U8',op='+');b.wire(reads[0],'value',expected,'a');b.wire(reads[1],'value',expected,'b')
            actual=b.node('output_field',binding={'component_id':out.component_id,'direction':'out','width':8})
            hidden=b.node('output_is_z',binding={'component_id':out.component_id,'direction':'out','width':8})
            mismatch=b.node('compare',type='U8',op='!=');b.wire(expected,'value',mismatch,'a');b.wire(actual,'value',mismatch,'b')
            bad=b.node('boolean',op='or');b.wire(mismatch,'value',bad,'a');b.wire(hidden,'value',bad,'b')
            previous=entry
            for row,value in enumerate([expected,actual]):
                text=b.node('to_text',from_type='U8');b.wire(value,'value',text,'value')
                if row==1:
                    display=b.node('select',type='Str',true='[Z]');b.wire(hidden,'value',display,'condition');b.wire(text,'value',display,'false');text=display
                ui=b.node('ui_text',binding={'export_id':table_id,'kind':'table','row':row,'column':1});b.wire(text,'value',ui,'text');b.wire(previous,'exec',ui,'exec');previous=ui
            branch=b.node('branch');b.wire(previous,'exec',branch,'exec');b.wire(bad,'value',branch,'condition')
            error=b.node('set_error',text='Output differs from expected value.');fail=b.node('return_result',result='fail')
            b.wire(branch,'true',error,'exec');b.wire(error,'exec',fail,'exec')
            last=b.node('compare',type='Int',op='>=',b=2);b.wire(cycle,'value',last,'a')
            finish=b.node('branch');b.wire(branch,'false',finish,'exec');b.wire(last,'value',finish,'condition')
            b.wire(finish,'true',b.node('return_result',result='win'),'exec');b.wire(finish,'false',b.node('return_result',result='pass'),'exec')
    return doc
