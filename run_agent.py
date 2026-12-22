"""Packaged console entry point for MCP stdio."""
import argparse
from pathlib import Path
import sys
if not getattr(sys,'frozen',False):sys.path.insert(0,str(Path(__file__).resolve().parent/'src'))

def main():
    from tclevel.runtime_paths import configure_temp
    configure_temp()
    parser=argparse.ArgumentParser(description='TC Level Editor MCP stdio server')
    mode=parser.add_mutually_exclusive_group();mode.add_argument('--connect',type=Path,help='Connect to the session file created by the GUI');mode.add_argument('--project',type=Path,help='Open an independent headless project session')
    args=parser.parse_args()
    if hasattr(sys.stdin,'reconfigure'):sys.stdin.reconfigure(encoding='utf-8')
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    from tclevel.agent.protocol import serve
    if args.connect:
        from tclevel.agent.bridge import BridgeClient
        serve(BridgeClient(args.connect).call)
    else:
        from tclevel.agent.service import AgentService
        service=AgentService()
        if args.project:service.call('project.open',{'manifest':str(args.project)})
        serve(service.call)
    return 0

if __name__=='__main__':raise SystemExit(main())
