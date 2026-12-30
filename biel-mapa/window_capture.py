"""Read and click the selected Win32 client without taking foreground focus."""
import ctypes
from ctypes import wintypes
from threading import Lock
import time

import cv2
import numpy as np
import win32api
import win32con
import win32gui
import win32ui
from pywintypes import error as Win32Error
from PIL import ImageGrab


def client_size(hwnd):
    if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        raise RuntimeError("Deixe a janela do OTP aberta e sem minimizar.")
    _, _, width, height = win32gui.GetClientRect(hwnd)
    return width, height


_capture_lock = Lock()
_capture_key = None
_capture_frame = None
_capture_until = 0.0


def bitblt_client(hwnd, size):
    width, height = size
    dc = source = memory = bitmap = previous = None
    try:
        dc = win32gui.GetDC(hwnd)
        if not dc:
            return None
        source = win32ui.CreateDCFromHandle(dc)
        memory = source.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source, width, height)
        previous = memory.SelectObject(bitmap)
        memory.BitBlt((0, 0), size, source, (0, 0), win32con.SRCCOPY)
        pixels = np.frombuffer(bitmap.GetBitmapBits(True), dtype=np.uint8)
        if pixels.size != width * height * 4:
            return None
        frame = cv2.cvtColor(pixels.reshape(height, width, 4), cv2.COLOR_BGRA2GRAY)
        return frame if frame.min() != frame.max() else None
    except (Win32Error, win32ui.error):
        return None
    finally:
        if previous is not None:
            memory.SelectObject(previous)
        if memory is not None:
            memory.DeleteDC()
        if bitmap is not None and bitmap.GetHandle():
            win32gui.DeleteObject(bitmap.GetHandle())
        if dc:
            win32gui.ReleaseDC(hwnd, dc)


def shared_client_frame(hwnd, size):
    global _capture_key, _capture_frame, _capture_until
    key = hwnd, size
    with _capture_lock:
        if key != _capture_key or time.monotonic() >= _capture_until:
            _capture_frame = bitblt_client(hwnd, size)
            _capture_key = key
            _capture_until = time.monotonic() + .08
        return _capture_frame


def visible_bounds(hwnd, roi):
    x, y, width, height = roi
    left, top = win32gui.ClientToScreen(hwnd, (x, y))
    right, bottom = left + width, top + height
    bounds = left, top, right, bottom
    monitor = win32api.MonitorFromRect(bounds, win32con.MONITOR_DEFAULTTONULL)
    if not monitor:
        return None
    ml, mt, mr, mb = win32api.GetMonitorInfo(monitor)["Monitor"]
    if not (ml <= left < right <= mr and mt <= top < bottom <= mb):
        return None

    # Reject overlapping windows above the target before reading desktop pixels.
    above = win32gui.GetWindow(hwnd, win32con.GW_HWNDPREV)
    while above:
        if win32gui.IsWindowVisible(above) and not win32gui.IsIconic(above):
            wl, wt, wr, wb = win32gui.GetWindowRect(above)
            if wl < right and wr > left and wt < bottom and wb > top:
                return None
        above = win32gui.GetWindow(above, win32con.GW_HWNDPREV)
    return bounds


class WindowMinimap:
    """Read a Win32 client via BitBlt or optional Windows Graphics Capture."""
    def __init__(self, hwnd, roi, expected_size, *, modern=False, require_contrast=True):
        self.hwnd = hwnd
        self.roi = roi
        self.expected_size = expected_size
        self.require_contrast = require_contrast
        self.latest = None
        self.control = None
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
                return frame if self.usable(frame) else None
        return None

    def read(self):
        if client_size(self.hwnd) != self.expected_size:
            raise RuntimeError("Use o mesmo tamanho de janela da Hunt.")
        latest = self.latest
        if latest is not None and time.monotonic() - latest[0] < .35:
            return latest[1]

        client = shared_client_frame(self.hwnd, self.expected_size)
        if client is not None:
            x, y, w, h = self.roi
            frame = client[y:y+h, x:x+w]
            if frame.shape == (h, w) and self.usable(frame):
                return frame

        bounds = visible_bounds(self.hwnd, self.roi)
        if bounds is None:
            return None
        image = ImageGrab.grab(bbox=bounds, all_screens=True)
        if visible_bounds(self.hwnd, self.roi) != bounds:
            return None
        frame = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)
        return frame if self.usable(frame) else None

    def usable(self, frame):
        return frame.size > 0 and (not self.require_contrast or frame.std() >= 5)

    def close(self):
        if self.control is not None and not self.control.is_finished():
            self.control.stop()


def click_minimap(hwnd, x, y, expected_size, *, right=False, move_pointer=True):
    width, height = client_size(hwnd)
    if (width, height) != expected_size or not (0 <= x < width and 0 <= y < height):
        raise RuntimeError("A janela mudou antes do clique.")
    coords = x | (y << 16)
    if move_pointer:
        win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, coords)
    down, up, flag = ((win32con.WM_RBUTTONDOWN, win32con.WM_RBUTTONUP, win32con.MK_RBUTTON)
                      if right else (win32con.WM_LBUTTONDOWN, win32con.WM_LBUTTONUP, win32con.MK_LBUTTON))
    win32gui.PostMessage(hwnd, down, flag, coords)
    win32gui.PostMessage(hwnd, up, 0, coords)


def drag_client(hwnd, source, destination, expected_size):
    width, height = client_size(hwnd)
    if (width, height) != expected_size or any(
        not (0 <= x < width and 0 <= y < height) for x, y in (source, destination)
    ):
        raise RuntimeError("A janela mudou antes de mover o loot.")
    start = source[0] | (source[1] << 16)
    end = destination[0] | (destination[1] << 16)
    middle_x = (source[0] + destination[0]) // 2
    middle_y = (source[1] + destination[1]) // 2
    middle = middle_x | (middle_y << 16)
    win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, 0, start)
    win32gui.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, start)
    release_at = start
    try:
        time.sleep(.06)
        for position in (middle, end):
            win32gui.PostMessage(hwnd, win32con.WM_MOUSEMOVE, win32con.MK_LBUTTON, position)
            release_at = position
            time.sleep(.05)
    finally:
        win32gui.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, release_at)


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
