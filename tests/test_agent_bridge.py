import tempfile
import threading
import time
import unittest
from pathlib import Path
from tclevel.agent.bridge import SessionBridge,BridgeClient

class BridgeTests(unittest.TestCase):
    def test_authenticated_call_and_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            file=Path(root)/'session.json';bridge=SessionBridge(lambda n,a:{'tool':n},file)
            try:
                result=[]
                worker=threading.Thread(target=lambda:result.append(BridgeClient(file).call('capabilities',{})))
                worker.start()
                for i in range(100):
                    bridge.drain()
                    if result:break
                    time.sleep(.01)
                worker.join(2);self.assertEqual(result,[{'tool':'capabilities'}])
            finally:bridge.close()
            self.assertFalse(file.exists())
    def test_rejects_wrong_token(self):
        import urllib.request
        import urllib.error
        with tempfile.TemporaryDirectory() as root:
            bridge=SessionBridge(lambda n,a:{},Path(root)/'session.json')
            try:
                request=urllib.request.Request(f'http://127.0.0.1:{bridge.server.server_port}/call',data=b'{}',headers={'Authorization':'Bearer bad'})
                with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request)
                self.assertEqual(error.exception.code,403)
            finally:bridge.close()
