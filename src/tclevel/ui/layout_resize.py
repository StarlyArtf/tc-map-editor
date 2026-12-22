"""Persist proportional sizing through attributes accepted by the vanilla game."""
import hashlib
import math
from PySide6.QtCore import Qt,QByteArray,QBuffer,QIODevice
from PySide6.QtGui import QImage
from ..project import atomic_write


def scaled_attributes(widget,factor,level,resources,workspace=None):
    if not math.isfinite(factor) or factor<=0:raise ValueError('缩放比例必须大于零。')
    if widget.kind=='image':
        current_ref=widget.get('file','');current_path=resources.image_path(current_ref)
        current=QImage(str(current_path)) if current_path else QImage()
        if current.isNull():raise ValueError('请先导入有效图片，再调整图片大小。')
        records=workspace.views.get('ui_image_originals',{}).get(level.id,{}) if workspace else {}
        original_ref=records.get(current_ref,current_ref)
        original_path=resources.image_path(original_ref) if isinstance(original_ref,str) else None
        original=QImage(str(original_path)) if original_path else QImage()
        if original.isNull():original_ref,original_path,original=current_ref,current_path,current
        width=max(1,round(current.width()*factor));height=max(1,round(width*original.height()/original.width()))
        if (width,height)==(current.width(),current.height()):return {},None
        if max(width,height)>8192 or width*height>32000000:raise ValueError('图片缩放结果不能超过 8192 像素或 3200 万总像素。')
        digest=hashlib.sha256(original_path.read_bytes()).hexdigest()[:20]
        relative=f'images/scaled/{digest}_{width}x{height}.png';target=level.project.file_path(level.id,relative)
        if not target.exists():
            image=original.scaled(width,height,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
            payload=QByteArray();buffer=QBuffer(payload);buffer.open(QIODevice.WriteOnly)
            if not image.save(buffer,'PNG'):raise ValueError('无法生成缩放后的 PNG 图片。')
            buffer.close();atomic_write(target,bytes(payload))
        return {'file':relative},(relative,original_ref)
    old_size=float(widget.get('size',33));size=max(1,min(100000,round(old_size*factor)))
    factor=size/max(1,old_size);attrs={'size':size}
    if widget.kind=='table':
        for key,default in [('spacing_x',18),('spacing_y',0)]:attrs[key]=round(widget.get(key,default)*factor)
        if 'size_row_header' in widget.attrs:attrs['size_row_header']=max(1,round(widget.get('size_row_header')*factor))
    elif widget.kind=='disassembly_text_description':attrs['width']=max(1,round(widget.get('width',1000)*factor))
    if any(abs(value)>100000 for value in attrs.values()):raise ValueError('缩放结果超出当前支持的尺寸范围。')
    defaults={'size':33,'spacing_x':18,'spacing_y':0,'width':1000,'size_row_header':widget.get('size',33)}
    if all(widget.get(key,defaults[key])==value for key,value in attrs.items()):return {},None
    return attrs,None
