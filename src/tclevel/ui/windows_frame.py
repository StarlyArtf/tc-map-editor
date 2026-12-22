"""Keep Windows sizing support while the application draws its own frame."""
import ctypes
import sys
from functools import lru_cache
from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication


@lru_cache(maxsize=1)
def windows_api():
    from ctypes import wintypes as W
    api=ctypes.WinDLL('user32',use_last_error=True)
    signatures={
        'GetWindowLongPtrW':([W.HWND,ctypes.c_int],ctypes.c_ssize_t),
        'SetWindowLongPtrW':([W.HWND,ctypes.c_int,ctypes.c_ssize_t],ctypes.c_ssize_t),
        'SetWindowPos':([W.HWND,W.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,W.UINT],W.BOOL),
        'IsZoomed':([W.HWND],W.BOOL),
        'GetWindowRect':([W.HWND,ctypes.POINTER(W.RECT)],W.BOOL),
        'ClientToScreen':([W.HWND,ctypes.POINTER(W.POINT)],W.BOOL),
        'MonitorFromWindow':([W.HWND,W.DWORD],W.HMONITOR),
        'GetMonitorInfoW':([W.HMONITOR,ctypes.c_void_p],W.BOOL),
    }
    for name,(args,result) in signatures.items():
        function=getattr(api,name);function.argtypes=args;function.restype=result
    return api


@lru_cache(maxsize=1)
def dwm_api():
    from ctypes import wintypes as W
    api=ctypes.WinDLL('dwmapi',use_last_error=True)
    api.DwmSetWindowAttribute.argtypes=[W.HWND,W.DWORD,ctypes.c_void_p,W.DWORD]
    api.DwmSetWindowAttribute.restype=ctypes.c_long
    return api


def enable_windows_resize(window):
    if sys.platform!='win32' or QGuiApplication.platformName()!='windows':return False
    api=windows_api();hwnd=int(window.winId());style=api.GetWindowLongPtrW(hwnd,-16)
    # FramelessWindowHint drops WS_THICKFRAME. Without it SC_SIZE is ignored,
    # even though QWindow.startSystemResize() reports success on Windows.
    if not style&0x00040000:
        api.SetWindowLongPtrW(hwnd,-16,style|0x00040000)
        api.SetWindowPos(hwnd,None,0,0,0,0,0x0020|0x0001|0x0002|0x0004|0x0010)
    return True


def enable_windows_rounding(window):
    if sys.platform!='win32' or QGuiApplication.platformName()!='windows':return False
    try:api=dwm_api()
    except (AttributeError,OSError):return False
    preference=ctypes.c_int(2)  # DWMWCP_ROUND: system-defined rounded corners.
    result=api.DwmSetWindowAttribute(int(window.winId()),33,ctypes.byref(preference),ctypes.sizeof(preference))
    return result==0


def monitor_info(api,hwnd):
    from ctypes import wintypes as W
    class MonitorInfo(ctypes.Structure):
        _fields_=[('cbSize',W.DWORD),('rcMonitor',W.RECT),('rcWork',W.RECT),('dwFlags',W.DWORD)]
    info=MonitorInfo();info.cbSize=ctypes.sizeof(info)
    monitor=api.MonitorFromWindow(hwnd,2)
    return info if api.GetMonitorInfoW(monitor,ctypes.byref(info)) else None


def native_frame_message(message,window=None):
    if sys.platform!='win32':return None
    from ctypes import wintypes as W
    msg=W.MSG.from_address(int(message))
    if msg.message==0x0024 and window is not None:  # WM_GETMINMAXINFO
        info=monitor_info(windows_api(),msg.hWnd)
        if info is None:return None
        class MinMaxInfo(ctypes.Structure):
            _fields_=[('reserved',W.POINT),('maximum',W.POINT),('position',W.POINT),('minimum_track',W.POINT),('maximum_track',W.POINT)]
        data=MinMaxInfo.from_address(msg.lParam);ratio=window.devicePixelRatioF()
        data.maximum.x,data.maximum.y=info.rcWork.right-info.rcWork.left,info.rcWork.bottom-info.rcWork.top
        data.position.x,data.position.y=info.rcWork.left-info.rcMonitor.left,info.rcWork.top-info.rcMonitor.top
        minimum,maximum=window.minimumSize(),window.maximumSize()
        data.minimum_track.x,data.minimum_track.y=round(minimum.width()*ratio),round(minimum.height()*ratio)
        data.maximum_track.x,data.maximum_track.y=round(maximum.width()*ratio),round(maximum.height()*ratio)
        return True,0
    if msg.message==0x0084 and window is not None:  # WM_NCHITTEST
        api=windows_api();bounds=W.RECT()
        if not api.GetWindowRect(msg.hWnd,ctypes.byref(bounds)):return None
        x,y=ctypes.c_short(msg.lParam&0xffff).value,ctypes.c_short((msg.lParam>>16)&0xffff).value
        if not (bounds.left<=x<bounds.right and bounds.top<=y<bounds.bottom):return None
        ratio=window.devicePixelRatioF();margin=round(5*ratio)
        if not api.IsZoomed(msg.hWnd):
            left,right=x<bounds.left+margin,x>=bounds.right-margin
            top,bottom=y<bounds.top+margin,y>=bounds.bottom-margin
            hit=13 if top and left else 14 if top and right else 16 if bottom and left else 17 if bottom and right else 10 if left else 11 if right else 12 if top else 15 if bottom else None
            if hit is not None:return True,hit
        origin=W.POINT()
        if not api.ClientToScreen(msg.hWnd,ctypes.byref(origin)):return None
        local=QPoint(round((x-origin.x)/ratio),round((y-origin.y)/ratio))
        if window.is_caption_area(local):return True,2  # HTCAPTION
        return None
    if msg.message!=0x0083 or not msg.wParam:return None  # WM_NCCALCSIZE
    api=windows_api()
    if api.IsZoomed(msg.hWnd):
        info=monitor_info(api,msg.hWnd)
        if info is not None:
            # rgrc[0] is the first field in NCCALCSIZE_PARAMS. Use the monitor's
            # physical work area so taskbars and mixed-DPI screens stay correct.
            rect=W.RECT.from_address(msg.lParam)
            rect.left,rect.top,rect.right,rect.bottom=info.rcWork.left,info.rcWork.top,info.rcWork.right,info.rcWork.bottom
    return True,0
