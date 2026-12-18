import ctypes
from itertools import repeat
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

import cv2
import numpy as np
import win32gui
from PIL import ImageGrab
from pynput import keyboard, mouse

from hunt import load_hunt, save_hunt
from visual import follow_destination, landmarks, locate, locate_marker


HOTKEYS = {keyboard.Key.f7: "mark", keyboard.Key.f8: "record", keyboard.Key.f9: "play", keyboard.Key.f10: "stop"}


class App:
    def __init__(self, root):
        self.root = root
        self.target = None
        self.roi = None
        self.marker = None
        self.marker_image = None
        self.map_client_size = None
        self.actions = []
        self.recording = False
        self.last_event = 0
        self.keys = set()
        self.commands = queue.SimpleQueue()
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker = None
        self.busy = False
        self.window = tk.StringVar()
        self.repeat_route = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Selecione a janela do jogo com o minimapa aberto.")
        root.title("Biel Hazzard — Mapa")
        root.geometry("550x435")
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        self.windows = ttk.Combobox(frame, textvariable=self.window, state="readonly")
        self.windows.pack(fill="x")
        for name, action in (
            ("Atualizar janelas", self.refresh),
            ("Selecionar minimapa", self.configure_map),
            ("Gravar / encerrar gravação · F8", self.record),
            ("Marcar destino no mapa · F7", self.mark),
            ("Ir ao último destino", self.go_to_last_destination),
            ("Salvar Hunt", self.save_route),
            ("Carregar Hunt", self.load_route),
            ("Rodar Hunt · F9", self.play),
            ("Parar · F10", self.stop),
        ):
            ttk.Button(frame, text=name, command=lambda fn=action: self.run_command(fn)).pack(fill="x", pady=2)
        ttk.Checkbutton(frame, text="Repetir rota", variable=self.repeat_route).pack(anchor="w", pady=3)
        ttk.Label(frame, textvariable=self.status, wraplength=510).pack(fill="x", pady=6)
        self.keyboard = keyboard.Listener(on_press=self.key_down, on_release=self.key_up)
        self.mouse = mouse.Listener(on_click=self.mouse_event, on_scroll=self.mouse_scroll)
        self.keyboard.start()
        self.mouse.start()
        self.refresh()
        self.poll()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def run_command(self, action):
        if self.busy:
            return
        try:
            action()
        except Exception as exc:
            self.status.set(str(exc))

    def refresh(self):
        windows = {}

        def add(handle, _):
            title = win32gui.GetWindowText(handle)
            if title and win32gui.IsWindowVisible(handle) and title != self.root.title():
                windows[f"{title} [{handle}]"] = handle

        win32gui.EnumWindows(add, None)
        self.handles = windows
        self.windows["values"] = list(windows)
        if self.window.get() not in windows:
            self.window.set(next(iter(windows), ""))

    def select(self):
        target = self.handles.get(self.window.get())
        if not target or not win32gui.IsWindow(target):
            raise ValueError("Selecione a janela do jogo.")
        if self.target != target:
            if self.target is not None and self.actions:
                raise ValueError("Selecione a janela usada para gravar esta rota.")
            if self.target is not None:
                self.roi = None
            self.target = target

    def foreground(self):
        return bool(self.target and win32gui.GetForegroundWindow() == self.target)

    def focus(self):
        if self.foreground():
            return
        self.root.iconify()
        self.root.update_idletasks()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if self.foreground():
                return
            try:
                win32gui.SetForegroundWindow(self.target)
            except Exception:
                pass
            time.sleep(.07)
        self.root.deiconify()
        raise RuntimeError("Clique na janela do OTP e aperte F7 ou F9 dentro do jogo.")

    def client_bounds(self):
        _, _, width, height = win32gui.GetClientRect(self.target)
        x, y = win32gui.ClientToScreen(self.target, (0, 0))
        return x, y, width, height

    def capture(self, roi=None):
        deadline = time.monotonic() + .8
        while not self.foreground():
            if time.monotonic() >= deadline:
                raise RuntimeError("Clique na janela do OTP e tente novamente com o mapa aberto.")
            time.sleep(.04)
        x, y, width, height = self.client_bounds()
        if roi:
            left, top, w, h = roi
            if (width, height) != self.map_client_size or left+w > width or top+h > height:
                raise ValueError("Use o mesmo tamanho de janela que usou para marcar os destinos.")
            x, y, width, height = x+left, y+top, w, h
        image = ImageGrab.grab(bbox=(x, y, x+width, y+height), all_screens=True)
        if not self.foreground():
            raise RuntimeError("A captura foi interrompida por outra janela. Volte ao OTP e tente novamente.")
        return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)

    def choose_point(self, frame, title):
        point = []
        cv2.namedWindow(title, cv2.WINDOW_AUTOSIZE)

        def clicked(event, x, y, *_):
            if event == cv2.EVENT_LBUTTONUP:
                point[:] = (x, y)

        cv2.imshow(title, frame)
        cv2.setMouseCallback(title, clicked)
        try:
            while cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) >= 1:
                if cv2.waitKey(25) == 27:
                    return None
                if point:
                    return tuple(point)
        finally:
            cv2.destroyAllWindows()
        return None

    def configure_map(self):
        if self.recording or self.worker:
            return
        self.select()
        try:
            self.focus()
            frame = self.capture()
            has_destinations = any(kind == "map" for kind, _, _ in self.actions)
            if has_destinations:
                roi = self.roi
            else:
                title = "Selecione o interior do minimapa e pressione Enter"
                cv2.namedWindow(title, cv2.WINDOW_NORMAL)
                try:
                    roi = tuple(map(int, cv2.selectROI(title, frame, False, False)))
                finally:
                    cv2.destroyAllWindows()
            x, y, width, height = roi
            if min(width, height) < 56:
                raise ValueError("Selecione uma área maior do minimapa.")
            marker = self.choose_point(frame[y:y+height, x:x+width], "Clique na cruz do personagem")
            if marker and 4 <= marker[0] < width-4 and 4 <= marker[1] < height-4:
                geometry = (roi, marker, frame.shape[::-1])
                if has_destinations and geometry[2] != self.map_client_size:
                    raise ValueError("Use a área de minimapa da Hunt atual para preservar os destinos.")
                mx, my = marker
                minimap = frame[y:y+height, x:x+width]
                template = minimap[my-4:my+5, mx-4:mx+5].copy()
                if template.std() < 12 or locate_marker(minimap, template) != marker:
                    raise ValueError("Clique no centro da cruz do personagem, com o minimapa visível.")
                self.roi, self.marker, self.map_client_size = geometry
                self.marker_image = template
                self.status.set("Minimapa selecionado. Marque um destino ou grave seus comandos.")
        finally:
            self.root.deiconify()

    def mark(self):
        if self.worker:
            return
        self.select()
        if self.roi is None:
            raise ValueError("Selecione o minimapa primeiro.")
        self.busy = True
        try:
            self.focus()
            frame = self.capture(self.roi)
            point = self.choose_point(frame, "Clique no destino fixo")
            if point is None:
                return
            player = locate_marker(frame, self.marker_image) if self.marker_image is not None else self.marker
            if player is None:
                raise ValueError("A cruz do personagem não está visível no minimapa.")
            patches = landmarks(frame, player)
            if locate(frame, patches, point, player) != point:
                raise ValueError("Aproxime o zoom do minimapa até o terreno ficar distinguível.")
            with self.lock:
                self.actions.extend(("input", 0, ("key", key, False)) for key in self.keys)
                self.keys.clear()
                self.actions.append(("map", patches, point))
                self.last_event = time.monotonic()
            count = sum(kind == "map" for kind, _, _ in self.actions)
            self.status.set(f"Destino {count} marcado. Marque o próximo ou teste só este ponto.")
        finally:
            self.busy = False
            if self.recording:
                self.focus()
            else:
                self.root.deiconify()

    def save_route(self):
        if self.worker or self.recording:
            return
        if not any(kind == "map" for kind, _, _ in self.actions):
            raise ValueError("Marque pelo menos um destino antes de salvar.")
        self.busy = True
        try:
            filename = filedialog.asksaveasfilename(parent=self.root, defaultextension=".hunt",
                                                    filetypes=[("Hunt do Biel Hazzard", "*.hunt")])
            if filename:
                count = save_hunt(Path(filename), self.roi, self.marker,
                                  self.map_client_size, self.actions, self.marker_image)
                self.status.set(f"Hunt salva com {count} destinos em ordem.")
        finally:
            self.busy = False

    def load_route(self):
        if self.worker or self.recording:
            return
        self.busy = True
        try:
            filename = filedialog.askopenfilename(parent=self.root,
                                                   filetypes=[("Hunt do Biel Hazzard", "*.hunt")])
            if not filename:
                return
            roi, marker, client_size, actions, marker_image = load_hunt(Path(filename), include_marker=True)
            if self.actions and not messagebox.askyesno(
                "Carregar Hunt", "Substituir a rota que está aberta?", parent=self.root
            ):
                return
            self.roi, self.marker, self.map_client_size = roi, marker, client_size
            self.marker_image = marker_image
            self.actions = actions
            self.target = None
            if marker_image is None:
                self.status.set(f"Hunt carregada com {len(actions)} destinos. Use Selecionar minimapa para atualizar a cruz.")
            else:
                self.status.set(f"Hunt carregada com {len(actions)} destinos. Selecione o jogo e clique em Rodar Hunt.")
        finally:
            self.busy = False

    def record(self):
        if self.worker:
            return
        if self.recording:
            with self.lock:
                self.recording = False
                self.actions.extend(("input", 0, ("key", key, False)) for key in self.keys)
                self.keys.clear()
            self.root.deiconify()
            self.status.set(f"Gravação encerrada. {len(self.actions)} ações.")
            return
        if self.actions and not messagebox.askyesno("Gravar", "Substituir a gravação e os destinos atuais?"):
            return
        self.select()
        self.focus()
        with self.lock:
            self.actions.clear()
            self.last_event = time.monotonic()
            self.recording = True

    def store_input(self, data):
        with self.lock:
            if self.recording and not self.busy and self.foreground():
                if data[0] == "key":
                    if data[2]:
                        self.keys.add(data[1])
                    else:
                        self.keys.discard(data[1])
                now = time.monotonic()
                self.actions.append(("input", now-self.last_event, data))
                self.last_event = now

    def key_down(self, key):
        if key not in HOTKEYS:
            self.store_input(("key", key, True))

    def key_up(self, key):
        if key in HOTKEYS:
            self.commands.put(HOTKEYS[key])
        else:
            self.store_input(("key", key, False))

    def mouse_event(self, x, y, button, pressed):
        if self.recording and self.foreground():
            left, top, width, height = self.client_bounds()
            if 0 <= x-left < width and 0 <= y-top < height:
                self.store_input(("click", (x-left, y-top), button, pressed))

    def mouse_scroll(self, x, y, dx, dy):
        if self.recording and self.foreground():
            left, top, width, height = self.client_bounds()
            if 0 <= x-left < width and 0 <= y-top < height:
                self.store_input(("scroll", (x-left, y-top), dx, dy))

    def navigate(self, patches, point, pointer):
        def click(destination):
            if not self.foreground():
                raise RuntimeError("O OTP perdeu o foco antes do clique.")
            left, top, _, _ = self.client_bounds()
            x, y = destination
            pointer.position = (left + self.roi[0] + x, top + self.roi[1] + y)
            if self.foreground() and not self.cancel.is_set():
                pointer.click(mouse.Button.left)
            elif not self.cancel.is_set():
                raise RuntimeError("O OTP perdeu o foco antes do clique.")

        follow_destination(lambda: self.capture(self.roi), click, self.cancel,
                           patches, point, self.marker, marker_image=self.marker_image)

    def go_to_last_destination(self):
        if self.recording or self.worker:
            return
        destination = next((action for action in reversed(self.actions) if action[0] == "map"), None)
        if destination is None:
            raise ValueError("Marque um destino antes de testar.")
        self.start_replay((destination,), looping=False, single_destination=True)

    def play(self):
        if self.recording or self.worker:
            return
        if not self.actions:
            raise ValueError("Grave comandos ou marque um destino primeiro.")
        self.start_replay(tuple(self.actions), looping=self.repeat_route.get())

    def start_replay(self, actions, looping, single_destination=False):
        self.select()
        self.focus()
        self.cancel.clear()
        self.worker = threading.Thread(
            target=self.replay, args=(actions, looping, single_destination), daemon=True
        )
        self.worker.start()

    def replay(self, actions, looping=False, single_destination=False):
        keys = set()
        buttons = set()
        kb, pointer = keyboard.Controller(), mouse.Controller()
        total_destinations = sum(kind == "map" for kind, _, _ in actions)
        destination_number = 0
        status = "Último destino alcançado." if single_destination else "Rota concluída."
        try:
            for lap in repeat(actions) if looping else (actions,):
                if self.cancel.is_set():
                    break
                destination_number = 0
                for kind, arg, value in lap:
                    if self.cancel.is_set():
                        break
                    if kind == "map":
                        destination_number += 1
                        progress = ("Teste do último destino" if single_destination else
                                    f"Destino {destination_number} de {total_destinations}")
                        self.commands.put(("progress", progress))
                        try:
                            self.navigate(arg, value, pointer)
                        except RuntimeError as error:
                            raise RuntimeError(f"{progress}: {error}") from error
                        continue
                    if self.cancel.wait(arg):
                        break
                    if not self.foreground():
                        raise RuntimeError("Execução interrompida: a janela do jogo perdeu o foco.")
                    event, item, *data = value
                    if event == "key":
                        (pressed,) = data
                        (kb.press if pressed else kb.release)(item)
                        (keys.add if pressed else keys.discard)(item)
                    else:
                        x, y, width, height = self.client_bounds()
                        if not (0 <= item[0] < width and 0 <= item[1] < height):
                            raise RuntimeError("O tamanho da janela mudou desde a gravação.")
                        pointer.position = x+item[0], y+item[1]
                        if event == "scroll":
                            pointer.scroll(*data)
                        else:
                            button, pressed = data
                            (pointer.press if pressed else pointer.release)(button)
                            (buttons.add if pressed else buttons.discard)(button)
                for key in keys:
                    kb.release(key)
                keys.clear()
                for button in buttons:
                    pointer.release(button)
                buttons.clear()
        except Exception as exc:
            status = str(exc)
        finally:
            for key in keys:
                kb.release(key)
            for button in buttons:
                pointer.release(button)
            if self.cancel.is_set():
                status = (f"Execução parada no destino {destination_number} de {total_destinations}."
                          if destination_number else "Execução parada.")
            self.commands.put(("done", status))

    def poll(self):
        while not self.commands.empty():
            command = self.commands.get()
            if isinstance(command, tuple):
                if command[0] == "done":
                    self.worker = None
                    self.root.deiconify()
                self.status.set(command[1])
            else:
                self.run_command(getattr(self, command))
        self.root.after(40, self.poll)

    def stop(self):
        if self.recording:
            self.record()
        self.cancel.set()

    def close(self):
        self.cancel.set()
        if self.worker:
            self.root.after(80, self.close)
            return
        self.keyboard.stop()
        self.mouse.stop()
        self.root.destroy()


if __name__ == "__main__":
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    App(root)
    root.mainloop()
