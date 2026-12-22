import ctypes
import os
import unittest
from unittest.mock import Mock, patch
from tclevel.ui import windows_frame


@unittest.skipUnless(os.name=='nt','Windows native frame integration')
class WindowsFrameTests(unittest.TestCase):
    def test_resize_style_does_not_reintroduce_caption_and_preserves_flags(self):
        api=Mock();api.GetWindowLongPtrW.return_value=0x800b0000
        window=Mock();window.winId.return_value=12345678901
        with patch.object(windows_frame.QGuiApplication,'platformName',return_value='windows'), patch.object(windows_frame,'windows_api',return_value=api):
            self.assertTrue(windows_frame.enable_windows_resize(window))
        applied=api.SetWindowLongPtrW.call_args.args[2]
        self.assertTrue(applied&0x40000);self.assertFalse(applied&0xc00000)
        self.assertEqual(applied&~0x40000,0x800b0000)
        self.assertEqual(api.SetWindowLongPtrW.call_args.args[0],12345678901)
    def test_rounding_requests_windows_11_round_preference(self):
        api=Mock();api.DwmSetWindowAttribute.return_value=0
        window=Mock();window.winId.return_value=12345678901
        with patch.object(windows_frame.QGuiApplication,'platformName',return_value='windows'), patch.object(windows_frame,'dwm_api',return_value=api):
            self.assertTrue(windows_frame.enable_windows_rounding(window))
        hwnd,attribute,pointer,size=api.DwmSetWindowAttribute.call_args.args
        self.assertEqual((hwnd,attribute,pointer._obj.value,size),(12345678901,33,2,ctypes.sizeof(ctypes.c_int)))
    def test_rounding_failure_leaves_window_usable(self):
        api=Mock();api.DwmSetWindowAttribute.return_value=-1
        window=Mock();window.winId.return_value=123
        with patch.object(windows_frame.QGuiApplication,'platformName',return_value='windows'), patch.object(windows_frame,'dwm_api',return_value=api):
            self.assertFalse(windows_frame.enable_windows_rounding(window))

    def test_maximized_client_area_uses_current_monitor_work_area(self):
        from ctypes import wintypes as W
        rect=W.RECT(-8,-8,2568,1448);message=W.MSG();message.message=0x83;message.wParam=1;message.lParam=ctypes.addressof(rect);message.hWnd=123
        api=Mock();api.IsZoomed.return_value=True;api.MonitorFromWindow.return_value=99
        def monitor_info(_,pointer):
            info=pointer._obj;info.rcWork=W.RECT(-1920,40,0,1080);return True
        api.GetMonitorInfoW.side_effect=monitor_info
        with patch.object(windows_frame,'windows_api',return_value=api):
            self.assertEqual(windows_frame.native_frame_message(ctypes.addressof(message)),(True,0))
        self.assertEqual((rect.left,rect.top,rect.right,rect.bottom),(-1920,40,0,1080))

    def test_other_native_messages_are_delegated(self):
        from ctypes import wintypes as W
        message=W.MSG();message.message=0x5
        with patch.object(windows_frame,'windows_api') as api:
            self.assertIsNone(windows_frame.native_frame_message(ctypes.addressof(message)));api.assert_not_called()

    def test_native_edges_and_caption_on_negative_coordinate_monitor(self):
        from ctypes import wintypes as W
        api=Mock();api.IsZoomed.return_value=False
        def bounds(_,pointer):
            rect=pointer._obj;rect.left,rect.top,rect.right,rect.bottom=-1920,0,-420,1000;return True
        api.GetWindowRect.side_effect=bounds
        window=Mock();window.devicePixelRatioF.return_value=2;window.is_caption_area.return_value=False
        def client_origin(_,pointer):
            pointer._obj.x,pointer._obj.y=-1920,0;return True
        api.ClientToScreen.side_effect=client_origin
        message=W.MSG();message.message=0x84;message.hWnd=123
        with patch.object(windows_frame,'windows_api',return_value=api):
            message.lParam=(-1918&0xffff)|(300<<16)
            self.assertEqual(windows_frame.native_frame_message(ctypes.addressof(message),window),(True,10))
            message.lParam=(-1800&0xffff)|(20<<16);window.is_caption_area.return_value=True
            self.assertEqual(windows_frame.native_frame_message(ctypes.addressof(message),window),(True,2))
            self.assertEqual(window.is_caption_area.call_args.args[0].toTuple(),(60,10))
            window.is_caption_area.return_value=False
            self.assertIsNone(windows_frame.native_frame_message(ctypes.addressof(message),window))

    def test_maximized_native_hit_test_disables_edge_resize(self):
        from ctypes import wintypes as W
        api=Mock();api.IsZoomed.return_value=True
        def bounds(_,pointer):
            rect=pointer._obj;rect.left,rect.top,rect.right,rect.bottom=0,0,1920,1080;return True
        api.GetWindowRect.side_effect=bounds
        window=Mock();window.devicePixelRatioF.return_value=1;window.is_caption_area.return_value=False
        message=W.MSG();message.message=0x84;message.hWnd=123;message.lParam=1|(500<<16)
        with patch.object(windows_frame,'windows_api',return_value=api):
            self.assertIsNone(windows_frame.native_frame_message(ctypes.addressof(message),window))

    def test_caption_hit_uses_client_origin_after_maximize(self):
        from ctypes import wintypes as W
        api=Mock();api.IsZoomed.return_value=True
        def bounds(_,pointer):
            rect=pointer._obj;rect.left,rect.top,rect.right,rect.bottom=-8,-8,1928,1088;return True
        api.GetWindowRect.side_effect=bounds
        def client_origin(_,pointer):
            pointer._obj.x,pointer._obj.y=0,0;return True
        api.ClientToScreen.side_effect=client_origin
        window=Mock();window.devicePixelRatioF.return_value=1;window.is_caption_area.side_effect=lambda p:p.toTuple()==(200,20)
        message=W.MSG();message.message=0x84;message.hWnd=123;message.lParam=200|(20<<16)
        with patch.object(windows_frame,'windows_api',return_value=api):
            self.assertEqual(windows_frame.native_frame_message(ctypes.addressof(message),window),(True,2))

    def test_maximum_outer_window_matches_work_area_without_blank_frame(self):
        from ctypes import wintypes as W
        class MinMax(ctypes.Structure):
            _fields_=[('reserved',W.POINT),('maximum',W.POINT),('position',W.POINT),('minimum_track',W.POINT),('maximum_track',W.POINT)]
        data=MinMax();message=W.MSG();message.message=0x24;message.hWnd=123;message.lParam=ctypes.addressof(data)
        api=Mock();api.MonitorFromWindow.return_value=99
        def info(_,pointer):
            pointer._obj.rcMonitor=W.RECT(-1920,0,0,1080);pointer._obj.rcWork=W.RECT(-1920,40,0,1080);return True
        api.GetMonitorInfoW.side_effect=info
        window=Mock();window.devicePixelRatioF.return_value=1.5
        from PySide6.QtCore import QSize
        window.minimumSize.return_value=QSize(860,560);window.maximumSize.return_value=QSize(16777215,16777215)
        with patch.object(windows_frame,'windows_api',return_value=api):
            self.assertEqual(windows_frame.native_frame_message(ctypes.addressof(message),window),(True,0))
        self.assertEqual((data.maximum.x,data.maximum.y,data.position.x,data.position.y),(1920,1040,0,40))
        self.assertEqual((data.minimum_track.x,data.minimum_track.y),(1290,840))
