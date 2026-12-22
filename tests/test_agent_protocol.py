import io
import json
import unittest
from tclevel.agent.protocol import serve
from tclevel.agent.service import AgentService

class ProtocolTests(unittest.TestCase):
    def exchange(self,messages):
        output=io.StringIO();serve(AgentService().call,io.StringIO(''.join(json.dumps(m)+'\n' for m in messages)),output)
        return [json.loads(x) for x in output.getvalue().splitlines()]
    def test_handshake_discovery_and_call(self):
        messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18'}},{'jsonrpc':'2.0','method':'notifications/initialized'}, {'jsonrpc':'2.0','id':2,'method':'tools/list'},{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'capabilities','arguments':{}}}]
        result=self.exchange(messages)
        self.assertEqual(len(result),3);self.assertEqual(result[0]['result']['protocolVersion'],'2025-06-18')
        self.assertIn('dialogue.patch',[x['name'] for x in result[1]['result']['tools']])
        self.assertFalse(result[2]['result']['isError'])
    def test_invalid_args_are_tool_errors(self):
        result=self.exchange([{'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'level.read','arguments':{'surprise':1}}}])
        self.assertTrue(result[0]['result']['isError'])
    def test_bad_json_does_not_break_server(self):
        out=io.StringIO();serve(AgentService().call,io.StringIO('bad\n'+json.dumps({'jsonrpc':'2.0','id':2,'method':'ping'})+'\n'),out)
        result=[json.loads(x) for x in out.getvalue().splitlines()];self.assertEqual(result[0]['error']['code'],-32700);self.assertEqual(result[1]['id'],2)
