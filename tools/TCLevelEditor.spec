# PyInstaller picks up MinGW's icuuc.dll from the host PATH, but Qt imports
# Windows' unversioned ICU API. Let Windows resolve its own system component,
# exactly as it does when this app is run from Python on this machine.
from pathlib import Path
import tomllib
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct,
    VarFileInfo, VarStruct,
)

root = Path(SPECPATH).parent
template_root = root / 'src/tclevel/data/templates'
required_templates = (
    'native_campaign/main/meta.txt',
    'native_bootstrap/nand_gate/meta.txt',
    'native_tools/foundry/meta.txt',
)
missing_templates = [name for name in required_templates if not (template_root / name).is_file()]
if missing_templates:
    raise RuntimeError('Bundled game templates are missing: ' + ', '.join(missing_templates))
release_version = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
version_numbers = tuple(int(part) for part in release_version.split('.')) + (0,)

def version_resource(filename, description):
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=version_numbers, prodvers=version_numbers,
                         mask=0x3f, flags=0, OS=0x40004, fileType=1,
                         subtype=0, date=(0, 0)),
        kids=[StringFileInfo([StringTable('040904B0', [
            StringStruct('CompanyName', 'TCLevelTools'),
            StringStruct('FileDescription', description),
            StringStruct('FileVersion', release_version),
            StringStruct('ProductName', 'TCLevelEditor'),
            StringStruct('ProductVersion', release_version),
            StringStruct('OriginalFilename', filename),
        ])]), VarFileInfo([VarStruct('Translation', [0x409, 1200])])],
    )
a = Analysis(
    [str(root / 'run_editor.py')],
    pathex=[str(root / 'src')],
    binaries=[], datas=[(str(root/'src/tclevel/data/components.json'),'tclevel/data'),
                         (str(root/'src/tclevel/data/app-logo.png'),'tclevel/data'),
                         (str(root/'src/tclevel/data/app.ico'),'tclevel/data'),
                         (str(root/'src/tclevel/data/check.xpm'),'tclevel/data'),
                         (str(root/'src/tclevel/data/templates/campaign-files.json'),'tclevel/data/templates'),
                         (str(template_root/'native_campaign'),'tclevel/data/templates/native_campaign'),
                         (str(template_root/'native_bootstrap'),'tclevel/data/templates/native_bootstrap'),
                         (str(template_root/'native_tools'),'tclevel/data/templates/native_tools')], hiddenimports=[], hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=[], noarchive=False, optimize=0,
)
a.binaries = [entry for entry in a.binaries
              if Path(entry[0]).name.lower() not in {'icuuc.dll','icuin.dll','icudt.dll'}]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='TCLevelEditor',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False,
          version=version_resource('TCLevelEditor.exe', 'TC Level Editor'),
          icon=str(root/'src/tclevel/data/app.ico'))
worker_a = Analysis([str(root/'run_compiler_worker.py')],pathex=[str(root/'src')],
    binaries=[],datas=[],hiddenimports=[],hookspath=[],hooksconfig={},runtime_hooks=[],
    excludes=['PySide6'],noarchive=False,optimize=0)
worker_pyz = PYZ(worker_a.pure)
worker_exe = EXE(worker_pyz,worker_a.scripts,[],exclude_binaries=True,name='TCCompilerWorker',
    version=version_resource('TCCompilerWorker.exe', 'TC Simplex Compiler Worker'),
    debug=False,bootloader_ignore_signals=False,strip=False,upx=False,console=True)
agent_a = Analysis([str(root/'run_agent.py')],pathex=[str(root/'src')],
    binaries=[],datas=[],hiddenimports=[],hookspath=[],hooksconfig={},runtime_hooks=[],
    excludes=['PySide6'],noarchive=False,optimize=0)
agent_pyz = PYZ(agent_a.pure)
agent_exe = EXE(agent_pyz,agent_a.scripts,[],exclude_binaries=True,name='TCLevelAgent',
    version=version_resource('TCLevelAgent.exe', 'TC Level Editor MCP Server'),
    debug=False,bootloader_ignore_signals=False,strip=False,upx=False,console=True)
coll = COLLECT(exe,worker_exe,agent_exe,a.binaries,a.datas,worker_a.binaries,worker_a.datas,agent_a.binaries,agent_a.datas,
    strip=False,upx=False,name='TCLevelEditor')
