"""Project-wide permanent localization identifiers."""
import json
import re
import secrets

from .metadata import Localized
from .project import atomic_write


ID_PATTERN=re.compile(rb'(?<!\d)31337_\d+(?!\d)')
TEXT_ID_PATTERN=re.compile(r'(?<!\d)31337_\d+(?!\d)')


class LocalizationRegistry:
    def __init__(self,project):
        self.project=project
        self.path=project.root/'.editor/localization-ids.json'
        self.ids={}
        if self.path.is_file():
            try:data=json.loads(self.path.read_text(encoding='utf-8'))
            except (OSError,ValueError) as error:raise ValueError(f'本地化 ID 注册表损坏：{error}') from error
            self.ids={str(key):str(value) for key,value in data.get('ids',{}).items()}
        self._scan()

    def _scan(self):
        for file in self.project.campaign.rglob('*'):
            if not file.is_file():continue
            try:data=file.read_bytes()
            except OSError:continue
            for marker in ID_PATTERN.findall(data):self.ids.setdefault(marker.decode('ascii'),str(file.relative_to(self.project.root)))

    def is_reserved(self,identifier):
        return str(identifier) in self.ids

    def new_id(self,owner):
        self._scan()
        while True:
            identifier=f'31337_{secrets.randbelow(10**14)}'
            if identifier not in self.ids:break
        self.ids[identifier]=str(owner)
        self._save()
        return identifier

    def localize(self,owner,value):
        if isinstance(value,Localized):return value
        return Localized(self.new_id(owner),str(value))

    def remap_level(self,identifier,*,root=None):
        if root is None:root=self.project.campaign/identifier
        for file in root.rglob('*'):
            if not file.is_file() or file.suffix.lower() not in {'.txt','.si','.isa','.asm'}:continue
            data=file.read_bytes();bom=data.startswith(b'\xef\xbb\xbf')
            try:text=data.decode('utf-8-sig')
            except UnicodeDecodeError:continue
            mapping={}
            def replace(match):
                previous=match[0]
                if previous not in mapping:mapping[previous]=self.new_id(f'{identifier}/{file.relative_to(root)}')
                return mapping[previous]
            updated=TEXT_ID_PATTERN.sub(replace,text)
            if updated!=text:
                from .project import atomic_write
                atomic_write(file,(b'\xef\xbb\xbf' if bom else b'')+updated.encode('utf-8'))

    def _save(self):
        atomic_write(self.path,json.dumps({'format':1,'ids':self.ids},ensure_ascii=False,indent=2,sort_keys=True).encode('utf-8'))
