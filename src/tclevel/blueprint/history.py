"""One undo record per complete authoring gesture."""
from contextlib import contextmanager
import copy

class BlueprintHistory:
    def __init__(self,document):self.document=document;self.past=[];self.future=[];self.depth=0;self.revision=0
    def restore(self,snapshot):
        generation=copy.deepcopy(self.document.generation);mode=self.document.mode
        self.document.__dict__.clear();self.document.__dict__.update(copy.deepcopy(snapshot.__dict__))
        self.document.generation=generation;self.document.mode=mode;self.revision+=1
    @contextmanager
    def transaction(self,label):
        before=copy.deepcopy(self.document);self.depth+=1
        try:yield
        except BaseException:self.restore(before);raise
        else:
            if self.depth==1 and before!=self.document:self.past.append((label,before));self.future.clear();self.revision+=1
        finally:self.depth-=1
    def apply(self,label,mutation):
        before=copy.deepcopy(self.document)
        with self.transaction(label):mutation()
        return before!=self.document
    def undo(self):
        if self.past:
            label,previous=self.past.pop();self.future.append((label,copy.deepcopy(self.document)));self.restore(previous)
    def redo(self):
        if self.future:
            label,next_doc=self.future.pop();self.past.append((label,copy.deepcopy(self.document)));self.restore(next_doc)
