"""One-request compiler subprocess. Never invokes the generated code."""
import ctypes as C
import json
import os
from pathlib import Path
import sys
from .compiler_paths import compiler_file

class NimString(C.Structure):
    _fields_=[('length',C.c_int64),('data',C.c_void_p)]
class Result(C.Structure):
    _fields_=[('length',C.c_int64),('data',C.c_void_p),('line',C.c_int32),('error',NimString)]

def compile_only(game,text):
    library_path=compiler_file(game)
    if library_path is None:return {'status':'compiler_missing','error':'没有找到原版 compile.dll。'}
    if os.name!='nt':return {'status':'compiler_unavailable','error':'原版编译器需要 Windows。'}
    directory=os.add_dll_directory(str(library_path.parent))
    try:
        library=C.CDLL(str(library_path))
        encoded=text.encode('utf-8');payload=C.create_string_buffer(8+len(encoded)+1)
        C.c_uint64.from_buffer(payload).value=(1<<62)|len(encoded)
        C.memmove(C.addressof(payload)+8,encoded,len(encoded))
        source=NimString(len(encoded),C.addressof(payload));result=Result()
        library.compile.argtypes=[C.POINTER(Result),C.POINTER(NimString),C.c_bool];library.compile.restype=None
        library.compile(C.byref(result),C.byref(source),False)
        if not 0<=result.error.length<=1024*1024:return {'status':'compiler_crash','error':'编译器返回异常诊断长度。'}
        error=C.string_at(result.error.data+8,result.error.length).decode('utf-8',errors='replace') if result.error.data else ''
        return {'status':'compile_error' if error else 'ok','error':error,'line':result.line,'bytes':result.length}
    finally:directory.close()

def main():
    try:
        request=json.load(sys.stdin)
        if len(request['source'])>8*1024*1024:raise ValueError('脚本超过检查大小限制。')
        response=compile_only(request['game'],request['source'])
        C.CDLL('msvcrt').fflush(None)
    except Exception as error:response={'status':'compiler_unavailable','error':str(error)}
    print('TC_CHECK_RESULT:'+json.dumps(response,ensure_ascii=True),flush=True)
    return 0

if __name__=='__main__':sys.exit(main())
