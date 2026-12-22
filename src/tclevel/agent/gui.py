"""Install an opt-in bridge into a running editor window."""
from PySide6.QtCore import QTimer
from .service import AgentService
from .bridge import SessionBridge

def install(window,session_file):
    def opened(project):
        window.load_project(project);return window.model
    def changed(level_id):
        window.refresh_tree();window.refresh_title()
        if window.current_document:
            doc=window.current_document
            # Rebind visible controls to the shared buffer; never reload from disk.
            window.agent_refresh_document(doc)
    service=AgentService(getattr(window,'model',None),opened,changed)
    def call(name,args):
        if not window.flush_pending_properties():
            from .service import AgentError
            raise AgentError('VALIDATION_FAILED','Finish or correct pending property edits in the editor.')
        current=getattr(window,'model',None)
        if current is not service.workspace:
            service.workspace=current;service.session_id=__import__('uuid').uuid4().hex;service.ids={}
        return service.call(name,args)
    bridge=SessionBridge(call,session_file);timer=QTimer(window);timer.setInterval(20);timer.timeout.connect(bridge.drain);timer.start()
    window.agent_bridge=bridge;window.agent_timer=timer
    from PySide6.QtWidgets import QApplication
    QApplication.instance().aboutToQuit.connect(bridge.close)
    window.statusBar().showMessage('Agent MCP session enabled')
    return bridge
