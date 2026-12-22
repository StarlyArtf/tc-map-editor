"""Drive packaged executables through stdio and the GUI bridge."""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tclevel.project import Project

class RPC:
    def __init__(self,command,env):
        self.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.queue=queue.Queue();self.id=0
        def read():
            for line in self.process.stdout:self.queue.put(line)
        threading.Thread(target=read,daemon=True).start()
    def request(self,method,params=None):
        self.id+=1;self.process.stdin.write(json.dumps({'jsonrpc':'2.0','id':self.id,'method':method,'params':params or {}})+'\n');self.process.stdin.flush()
        try:r=json.loads(self.queue.get(timeout=45))
        except queue.Empty:raise RuntimeError('Packaged protocol response timed out')
        if 'error' in r:raise RuntimeError(str(r['error']))
        return r['result']
    def call(self,name,**args):
        result=self.request('tools/call',{'name':name,'arguments':args})
        if result.get('isError'):raise RuntimeError(str(result))
        return result['structuredContent']
    def close(self):
        self.process.stdin.close()
        try:self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:self.process.terminate();self.process.wait(10)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('package',type=Path);parser.add_argument('--game',type=Path);args=parser.parse_args()
    package=args.package.resolve();env={**os.environ,'QT_QPA_PLATFORM':'offscreen'};env.pop('PYTHONPATH',None)
    with tempfile.TemporaryDirectory(prefix='tclevel-agent-packaged-') as temporary:
        root=Path(temporary);source=root/'source';(source/'main').mkdir(parents=True)
        (source/'main/meta.txt').write_text('kind = misc\nno_controls = true\ntitle = "Main"\n',encoding='utf-8')
        (source/'main/test.si').write_text('def get_input(cycle: Int) Input { return Input {} }\ndef check_output(cycle: Int, input: Input, output: Output) TestResult { return pass }\n',encoding='utf-8')
        project=Project.create(source,root/'project')
        rpc=RPC([str(package/'TCLevelAgent.exe'),'--project',str(project.manifest)],env)
        try:
            assert rpc.request('initialize',{'protocolVersion':'2025-06-18'})['protocolVersion']=='2025-06-18'
            assert len(rpc.request('tools/list')['tools'])>=15
            state=rpc.call('level.read',level_id='main')
            state=rpc.call('level.create',level_id='sample',title='Sample',expected_revision=state['revision'])
            state=rpc.call('level.update',level_id='sample',patch={'components_available':{'com_nand_bit':-1}},expected_revision=state['revision'])
            state=rpc.call('dialogue.patch',level_id='sample',section='opening',operations=[{'op':'insert','text':'中文 packaged dialogue [T]'}],expected_revision=state['revision'])
            assert rpc.call('dialogue.read',level_id='sample',section='opening')['entries'][0]['text'].startswith('中文')
            state=rpc.call('level.check',level_id='sample',**({'game':str(args.game)} if args.game else {}));assert state['status']=='ok',state
            state=rpc.call('project.save',expected_revision=state['revision'])
            result=rpc.call('project.export',destination=str(root/'export'),**({'game':str(args.game)} if args.game else {}),expected_revision=state['revision'])
            assert result['exported'] and result['compiled'] and not result['runtime_verified']
        finally:rpc.close()
        print('PASS packaged stdio: handshake, discovery, metadata, dialogue, original compiler, save, export')
        session=root/'session.json'
        gui=subprocess.Popen([str(package/'TCLevelEditor.exe'),'--project',str(project.manifest),'--agent-session',str(session)],env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for _ in range(200):
                if session.is_file():break
                if gui.poll() is not None:raise RuntimeError('Packaged GUI exited before creating session')
                time.sleep(.1)
            if not session.is_file():raise RuntimeError('Packaged GUI session timeout')
            from tclevel.agent.bridge import BridgeClient
            try:BridgeClient(session).call('level.read',{'level_id':'sample'})
            except Exception as error:print('Bridge diagnostic:',repr(error.__cause__));raise
            rpc=RPC([str(package/'TCLevelAgent.exe'),'--connect',str(session)],env)
            try:
                rpc.request('initialize',{'protocolVersion':'2025-06-18'})
                state=rpc.call('level.read',level_id='sample')
                state=rpc.call('level.update',level_id='sample',patch={'title':'GUI bridge title'},expected_revision=state['revision'])
                assert rpc.call('level.read',level_id='sample')['metadata']['title']=='GUI bridge title'
                state=rpc.call('level.undo',level_id='sample',expected_revision=state['revision'])
                assert rpc.call('level.read',level_id='sample')['metadata']['title']=='Sample'
                rpc.call('project.save',expected_revision=state['revision'])
            finally:rpc.close()
            print('PASS packaged GUI bridge: connect, shared metadata edit, undo, save')
        finally:gui.terminate();gui.wait(10)
    return 0

if __name__=='__main__':raise SystemExit(main())
