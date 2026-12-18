"""Read and click the selected Win32 client without taking foreground focus."""
import ctypes
from ctypes import wintypes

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


def capture_minimap(hwnd, roi, expected_size):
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
            raise RuntimeError("O OTP recusou a captura em segundo plano.")
        pixels = np.frombuffer(bitmap.GetBitmapBits(True), dtype=np.uint8)
        frame = pixels.reshape(height, width, 4)[y:y+h, x:x+w]
        minimap = cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)
        return minimap if minimap.std() >= 5 else None
    finally:
        if previous is not None:
            memory.SelectObject(previous)
        if memory is not None:
            memory.DeleteDC()
        if bitmap is not None:
            win32gui.DeleteObject(bitmap.GetHandle())
        win32gui.ReleaseDC(hwnd, dc)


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
