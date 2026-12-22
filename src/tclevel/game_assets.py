"""Locate locally installed game resources without copying or bundling them."""
import os
from pathlib import Path
import re


def installed_game_directories():
    configured=os.environ.get('TC_GAME_DIR') or os.environ.get('TC_TEST_GAME')
    if configured:
        yield Path(configured).expanduser()
    libraries=[]
    if os.name=='nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam') as key:
                libraries.append(Path(winreg.QueryValueEx(key,'SteamPath')[0]))
        except OSError:pass
    program_files=os.environ.get('PROGRAMFILES(X86)')
    if program_files:libraries.append(Path(program_files)/'Steam')
    for root in list(libraries):
        try:
            text=(root/'steamapps/libraryfolders.vdf').read_text(encoding='utf-8-sig')
            values=re.findall(r'"path"\s+"((?:\\.|[^"\\])*)"',text)
            libraries.extend(Path(value.replace('\\\\','\\')) for value in values)
        except (OSError,UnicodeError):continue
    seen=set()
    for library in libraries:
        game=library/'steamapps/common/Turing Complete'
        if game in seen:continue
        seen.add(game)
        yield game


TEMPLATES = Path(__file__).parent / 'data/templates'


def installed_campaign():
    return next((game / 'campaign' for game in installed_game_directories()
                 if (game / 'campaign/main/meta.txt').is_file()), None)


def campaign_source(selected=None):
    from .project import ProjectError
    if selected is not None:
        root = Path(selected)
        if (root / 'campaign/main/meta.txt').is_file():
            root = root / 'campaign'
    else:
        root = TEMPLATES / 'native_campaign'
        if not (root / 'main/meta.txt').is_file():
            root = installed_campaign()
    if root is None or not (root / 'main/meta.txt').is_file():
        raise ProjectError('未找到原版关卡。请选择游戏安装目录或其中的 campaign 文件夹。')
    return root.resolve()
