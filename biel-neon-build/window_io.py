import ctypes
import time
from ctypes import wintypes
import numpy as np

def capture_window(target):
    import win32gui, win32ui, win32con
    hwnd=target._hWnd
    if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        raise RuntimeError("Janela inválida ou minimizada")
    left,top,right,bottom=win32gui.GetWindowRect(hwnd)
    w,h=right-left,bottom-top
    if min(w,h)<100 or w*h>20000000:
        raise RuntimeError("Dimensões inválidas")
    dc=win32gui.GetWindowDC(hwnd)
    src=mem=bmp=None
    try:
        src=win32ui.CreateDCFromHandle(dc)
        mem=src.CreateCompatibleDC()
        bmp=win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(src,w,h)
        mem.SelectObject(bmp)
        fn=ctypes.windll.user32.PrintWindow
        fn.argtypes=[wintypes.HWND,wintypes.HDC,wintypes.UINT]
        fn.restype=wintypes.BOOL
        if not fn(hwnd,mem.GetSafeHdc(),2):
            raise RuntimeError("Cliente não aceita captura de janela")
        frame=np.frombuffer(bmp.GetBitmapBits(True),dtype=np.uint8).reshape(h,w,4).copy()
        if np.std(frame[::8,::8,:3])<5:
            raise RuntimeError("Captura vazia ou sem contraste")
        return frame
    finally:
        if mem:mem.DeleteDC()
        if bmp:win32gui.DeleteObject(bmp.GetHandle())
        if src:src.DeleteDC()
        win32gui.ReleaseDC(hwnd,dc)

def press_window(target,direction):
    import win32gui,win32con,win32api
    hwnd=target._hWnd
    if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        raise RuntimeError("Janela indisponível")
    vk={"left":0x25,"up":0x26,"right":0x27,"down":0x28,"home":0x24,"pageup":0x21,"end":0x23,"pagedown":0x22}[direction]
    scan=win32api.MapVirtualKey(vk,0)
    param=1|(scan<<16)|(1<<24)
    win32gui.PostMessage(hwnd,win32con.WM_KEYDOWN,vk,param)
    try:
        time.sleep(.065)
    finally:
        win32gui.PostMessage(hwnd,win32con.WM_KEYUP,vk,param|(1<<30)|(1<<31))
