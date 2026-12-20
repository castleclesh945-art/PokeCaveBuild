"""Read and click the selected Win32 client without taking foreground focus."""
import ctypes
from ctypes import wintypes
import time

import cv2
import numpy as np
import win32api
import win32con
import win32gui
import win32ui


def client_size(hwnd):
    if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        raise RuntimeError("Deixe a janela do OTP aberta e sem minimizar.")
    _, _, width, height = win32gui.GetClientRect(hwnd)
    return width, height


def capture_minimap(hwnd, roi, expected_size, *, require_contrast=True):
    width, height = client_size(hwnd)
    if (width, height) != expected_size:
        raise RuntimeError("Use o mesmo tamanho de janela da Hunt.")
    x, y, w, h = roi
    dc = win32gui.GetDC(hwnd)
    source = memory = bitmap = previous = None
    try:
        source = win32ui.CreateDCFromHandle(dc)
        memory = source.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source, width, height)
        previous = memory.SelectObject(bitmap)
        render = ctypes.windll.user32.PrintWindow
        render.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
        render.restype = wintypes.BOOL
        # PW_CLIENTONLY | PW_RENDERFULLCONTENT
        if not render(hwnd, memory.GetSafeHdc(), 3):
            return None
        pixels = np.frombuffer(bitmap.GetBitmapBits(True), dtype=np.uint8)
        frame = pixels.reshape(height, width, 4)[y:y+h, x:x+w]
        minimap = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
        return minimap if not require_contrast or minimap.std() >= 5 else None
    finally:
        if previous is not None:
            memory.SelectObject(previous)
        if memory is not None:
            memory.DeleteDC()
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        win32gui.ReleaseDC(hwnd, dc)


class WindowMinimap:
    """Keep a Windows Graphics Capture session attached to one window."""
    def __init__(self, hwnd, roi, expected_size, *, modern=False, require_contrast=True):
        self.hwnd = hwnd
        self.roi = roi
        self.expected_size = expected_size
        self.require_contrast = require_contrast
        self.latest = None
        self.control = None
        self.next_fallback = 0
        if not modern:
            return
        try:
            from windows_capture import WindowsCapture
            capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=False)

            @capture.event
            def on_frame_arrived(frame, capture_control):
                image = self.crop_client(frame.frame_buffer)
                self.latest = (time.monotonic(), image) if image is not None else None

            @capture.event
            def on_closed():
                self.latest = None

            self.control = capture.start_free_threaded()
            self.next_fallback = time.monotonic() + .3
        except (ImportError, OSError, RuntimeError):
            self.control = None

    def crop_client(self, pixels):
        height, width = pixels.shape[:2]
        client_x, client_y = win32gui.ClientToScreen(self.hwnd, (0, 0))
        window_bounds = win32gui.GetWindowRect(self.hwnd)
        extended = wintypes.RECT()
        dwm = ctypes.windll.dwmapi.DwmGetWindowAttribute
        dwm.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwm.restype = ctypes.c_long
        # DWMWA_EXTENDED_FRAME_BOUNDS
        result = dwm(self.hwnd, 9, ctypes.byref(extended), ctypes.sizeof(extended))
        bounds = [(extended.left, extended.top, extended.right, extended.bottom)] if result == 0 else []
        bounds.append(window_bounds)
        client_w, client_h = self.expected_size
        bounds.append((client_x, client_y, client_x + client_w, client_y + client_h))
        for left, top, right, bottom in bounds:
            if (right - left, bottom - top) != (width, height):
                continue
            x, y, w, h = self.roi
            x += client_x - left
            y += client_y - top
            if 0 <= x <= width - w and 0 <= y <= height - h:
                frame = cv2.cvtColor(pixels[y:y+h, x:x+w], cv2.COLOR_BGRA2GRAY)
                return frame if not self.require_contrast or frame.std() >= 5 else None
        return None

    def read(self):
        if client_size(self.hwnd) != self.expected_size:
            raise RuntimeError("Use o mesmo tamanho de janela da Hunt.")
        now = time.monotonic()
        latest = self.latest
        if latest is not None and now - latest[0] < 1.2:
            return latest[1]
        if now < self.next_fallback:
            time.sleep(self.next_fallback - now)
            latest = self.latest
            if latest is not None and time.monotonic() - latest[0] < 1.2:
                return latest[1]
        frame = capture_minimap(self.hwnd, self.roi, self.expected_size, require_contrast=self.require_contrast)
        self.next_fallback = time.monotonic() + (.55 if frame is None else .18)
        return frame

    def close(self):
        if self.control is not None and not self.control.is_finished():
            self.control.stop()


def click_minimap(hwnd, x, y, expected_size):
    width, height = client_size(hwnd)
    if (width, height) != expected_size or not (0 <= x < width and 0 <= y < height):
        raise RuntimeError("A janela mudou antes do clique.")
    coords = x | (y << 16)
    win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, coords)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, coords)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, coords)


def send_key(hwnd, vk, pressed):
    if not win32gui.IsWindow(hwnd):
        raise RuntimeError("A janela do OTP foi fechada.")
    scan = win32api.MapVirtualKey(vk, 4)
    flags = 1 | ((scan & 0xff) << 16)
    if scan >> 8 == 0xe0:
        flags |= 1 << 24
    if not pressed:
        flags |= (1 << 30) | (1 << 31)
    win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN if pressed else win32con.WM_KEYUP, vk, flags)
