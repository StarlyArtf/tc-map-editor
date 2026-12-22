"""Select the compiler consistently for GUI, exports, agent and isolated worker."""
from pathlib import Path
import sys


def bundled_directory():
    if getattr(sys, 'frozen', False):
        folder = Path(sys.executable).parent / 'compiler'
        if any((folder / name).is_file() for name in ('compile_real.dll','compile.dll')):
            return folder
    return None


def project_compiler(project):
    # Only an explicit user choice overrides a portable installation.
    return str(project.config.get('compiler_game') or bundled_directory()
               or project.config.get('compiler_dir')
               or (Path(project.config['template_source']).parent if project.config.get('template_source') else '')
               or (Path(project.source).parent if project.source else ''))


def compiler_file(directory):
    folder = Path(directory) if directory else bundled_directory()
    if folder is None:
        return None
    # tc-toolkit keeps the native compiler beside its game-only forwarding DLL.
    for name in ('compile_real.dll', 'compile.dll'):
        candidate = folder / name
        if candidate.is_file():
            return candidate.resolve()
    return None
