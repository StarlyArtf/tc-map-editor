"""Read-only verification of native campaign formats; no game file writes."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from tclevel.codec import decode_circuit,encode_circuit
from tclevel.metadata import MetaDocument


def verify(root):
    root=Path(root);versions=Counter();errors=[];metadata_count=0;hashes={}
    for file in root.glob('*/circuit.data'):
        data=file.read_bytes();hashes[str(file)]=hashlib.sha256(data).hexdigest()
        try:
            circuit=decode_circuit(data)
            if encode_circuit(circuit)!=data:raise ValueError('未编辑文件发生变化')
            versions[circuit.version]+=1
        except ValueError as error:errors.append({'file':str(file),'error':str(error)})
    for file in root.glob('*/meta.txt'):
        data=file.read_bytes();hashes[str(file)]=hashlib.sha256(data).hexdigest()
        try:
            text=data.decode('utf-8-sig');document=MetaDocument.parse(text)
            document.validate_fields()
            if document.render()!=text:raise ValueError('元数据往返不一致')
            metadata_count+=1
        except ValueError as error:errors.append({'file':str(file),'error':str(error)})
    unchanged=all(hashlib.sha256(Path(file).read_bytes()).hexdigest()==value for file,value in hashes.items())
    return {'circuits':sum(versions.values()),'versions':dict(versions),'metadata':metadata_count,'source_unchanged':unchanged,'errors':errors}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('campaign',type=Path);parser.add_argument('--report',type=Path);args=parser.parse_args()
    report=verify(args.campaign);text=json.dumps(report,ensure_ascii=False,indent=2)
    if args.report:args.report.write_text(text,encoding='utf-8')
    print(text);raise SystemExit(1 if report['errors'] or not report['source_unchanged'] else 0)
