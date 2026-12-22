"""Authenticated loopback bridge; queued calls execute on the owning Qt thread."""
import concurrent.futures
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import secrets
import threading
import http.client
from .service import AgentError

class SessionBridge:
    def __init__(self,call,session_file):
        self.call=call;self.pending=queue.Queue();self.token=secrets.token_urlsafe(32);self.file=Path(session_file)
        if self.file.exists():raise ValueError('Session file already exists; choose another file or remove a stale session.')
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_POST(self):
                if self.path!='/call' or self.headers.get('Origin') or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+owner.token):
                    self.send_error(403);return
                try:
                    size=int(self.headers.get('Content-Length',0))
                    if not 0<size<=4*1024*1024:self.send_error(413);return
                    data=json.loads(self.rfile.read(size));future=concurrent.futures.Future();owner.pending.put((data,future))
                    try:value=future.result(timeout=180)
                    except concurrent.futures.TimeoutError:
                        cancelled=future.cancel();value={'error':{'code':'TIMEOUT','message':'Request cancelled before execution.' if cancelled else 'Operation may still finish; read current state before retrying.'}}
                    payload=json.dumps(value,ensure_ascii=False).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
                except (ValueError,TypeError):self.send_error(400)
                except (BrokenPipeError,ConnectionResetError):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.file.parent.mkdir(parents=True,exist_ok=True)
        try:
            with self.file.open('x',encoding='utf-8') as stream:json.dump({'port':self.server.server_port,'token':self.token},stream)
        except Exception:self.close();raise
    def drain(self):
        for _ in range(8):
            try:data,future=self.pending.get_nowait()
            except queue.Empty:break
            if not future.set_running_or_notify_cancel():continue
            try:
                from .protocol import validate
                validate(data.get('name'),data.get('arguments',{}))
                value={'result':self.call(data['name'],data.get('arguments',{}))}
            except AgentError as error:value={'error':{'code':error.code,'message':str(error)}}
            except Exception:value={'error':{'code':'INTERNAL_ERROR','message':'Operation failed; inspect editor state.'}}
            future.set_result(value)
    def close(self):
        if hasattr(self,'server'):self.server.shutdown();self.server.server_close()
        if self.file.exists():
            try:
                if json.loads(self.file.read_text())['token']==self.token:self.file.unlink()
            except (OSError,ValueError,KeyError):pass

class BridgeClient:
    def __init__(self,path):
        data=json.loads(Path(path).read_text(encoding='utf-8'));self.port=data['port'];self.token=data['token']
        if type(self.port)!=int or not 1<=self.port<=65535 or not isinstance(self.token,str):raise ValueError('Invalid session file.')
    def call(self,name,args):
        connection=http.client.HTTPConnection('127.0.0.1',self.port,timeout=185)
        try:
            connection.request('POST','/call',body=json.dumps({'name':name,'arguments':args}).encode('utf-8'),headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
            response=connection.getresponse()
            if response.status!=200:raise AgentError('CONNECTION_REJECTED','Editor rejected the session request.')
            result=json.loads(response.read(4*1024*1024).decode('utf-8'))
        except AgentError:raise
        except Exception as error:raise AgentError('CONNECTION_FAILED','Cannot reach editor session ('+type(error).__name__+'). Reopen editor and reconnect.') from error
        finally:connection.close()
        if 'error' in result:raise AgentError(result['error']['code'],result['error']['message'])
        return result['result']
