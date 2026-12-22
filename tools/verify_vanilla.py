"""Load levels in an unpatched disposable game with fresh, isolated profiles."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid


def check(runtime,levels,seconds=6):
    runtime=Path(runtime).resolve();config=json.loads((runtime/'runtime.json').read_text(encoding='utf-8'));game=Path(config['game'])
    results=[]
    for level in levels:
        token=uuid.uuid4().hex[:8];home=runtime/'checks'/f'{level}-{token}';settings=home/'AppData/Roaming/Turing Complete';settings.mkdir(parents=True)
        (settings/'settings.txt').write_text(f'setting_current_level = {level}\nsetting_language = English\nsetting_window_mode = true\nsetting_window_size = 52430000\n',encoding='utf-8')
        names=[p.parent.name for p in (game/'campaign').glob('*/meta.txt')]
        (settings/'levels.txt').write_text(''.join(f'"{name}",true,"Default",\n' for name in names),encoding='utf-8')
        environment=os.environ.copy();environment.update(USERPROFILE=str(home),APPDATA=str(home/'AppData/Roaming'),LOCALAPPDATA=str(home/'AppData/Local'))
        out=home/'stdout.log';err=home/'stderr.log';startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
        with out.open('wb') as stdout,err.open('wb') as stderr:
            process=subprocess.Popen([str(game/'Turing Complete.exe')],cwd=game,env=environment,stdout=stdout,stderr=stderr,startupinfo=startup)
            try:
                try:process.wait(timeout=seconds)
                except subprocess.TimeoutExpired:pass
            finally:
                if process.poll() is None:process.terminate();process.wait(timeout=5)
        text=out.read_text(encoding='utf-8',errors='replace')+'\n'+err.read_text(encoding='utf-8',errors='replace')
        failures=[line for line in text.splitlines() if any(word in line.lower() for word in ['compiler error','compile error','assertiondefect','unhandled exception','ui error','unknown text level property','not used in main campaign','error:'])]
        passed=f'LOADING: campaign/{level}' in text and not failures
        result={'level':level,'passed':passed,'errors':failures,'stdout':str(out),'stderr':str(err)};results.append(result);print(json.dumps(result,ensure_ascii=True),flush=True)
    report={'patched':False,'results':results};(runtime/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');return all(result['passed'] for result in results)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('runtime',type=Path);parser.add_argument('--levels',nargs='+',default=['byte_adder','maze','assembly_programming']);parser.add_argument('--seconds',type=float,default=6);args=parser.parse_args()
    raise SystemExit(0 if check(args.runtime,args.levels,args.seconds) else 1)
