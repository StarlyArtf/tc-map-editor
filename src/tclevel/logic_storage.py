"""Safe project-side cache for generic logic graph layout."""
from pathlib import Path

from .project import ProjectError,atomic_write,reject_links,validate_id,within
from .logic_graph import load_graph_document


class LogicGraphStore:
    def __init__(self,project):self.project=project

    def folder(self,level_id):
        validate_id(level_id)
        root=self.project.root;path=root/'.editor/logic'/level_id
        for item in [root/'.editor',root/'.editor/logic',path]:
            if item.exists() or item.is_symlink():reject_links(item)
        return within(path,root)

    def path(self,level_id):return self.folder(level_id)/'graph.json'

    def load(self,level_id):
        path=self.path(level_id)
        return load_graph_document(path.read_bytes()) if path.is_file() else None

    def save(self,level_id,document):
        path=self.path(level_id);path.parent.mkdir(parents=True,exist_ok=True)
        atomic_write(path,document.dump_bytes())

