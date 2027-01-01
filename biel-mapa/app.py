import ctypes
from itertools import repeat
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path

import cv2
import numpy as np
import win32gui
from PIL import Image, ImageGrab, ImageTk
from pynput import keyboard, mouse

from attacks import parse_attack_keys, repeat_attacks
from poke_tools import BattleLure, BattlePresence, LureGate, cycle_pokemon
from loot import LootDeadline, LootHistory, collect_loot, crop, decode_loot, encode_loot, find_body, loot_panel_open, slots_in_row, watch_loot_bag, loot_item_icon
from hunt import load_combat, load_hunt, save_combat, save_hunt
from visual import ArrivalDistanceError, DestinationNotVisible, follow_destination, landmarks, locate, locate_marker
from window_capture import WindowMinimap, click_minimap, drag_client, send_key


HOTKEYS = {keyboard.Key.f6: "toggle_attacks", keyboard.Key.f7: "mark", keyboard.Key.f8: "record", keyboard.Key.f9: "play", keyboard.Key.f10: "stop"}


class App:
    def __init__(self, root):
        self.root = root
        self.target = None
        self.roi = None
        self.marker = None
        self.marker_image = None
        self.map_client_size = None
        self.actions = []
        self.attack_actions = []
        self.attack_cancel = threading.Event()
        self.attack_worker = None
        self.battle_config = None
        self.battle_presence = None
        self.poke_config = None
        self.aim_config = None
        self.loot_history = None
        self.loot_bodies = None
        self.loot_panel = None
        self.lure_config = None
        self.extra_workers = {}
        self.extra_stops = {"Poké Bar": threading.Event(), "Mira no Battle": threading.Event(), "Pokébag": threading.Event()}
        self.click_lock = threading.RLock()
        self.last_aim_click = float("-inf")
        self.recording = False
        self.transition_recording = None
        self.last_event = 0
        self.keys = set()
        self.commands = queue.SimpleQueue()
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker = None
        self.testing_destination = False
        self.mark_after_test = False
        self.busy = False
        self.window = tk.StringVar()
        self.repeat_route = tk.BooleanVar(value=False)
        self.pause_at_destination = tk.BooleanVar(value=False)
        self.resume_when_still = tk.BooleanVar(value=False)
        self.background_route = tk.BooleanVar(value=False)
        self.modern_capture = tk.BooleanVar(value=False)
        self.use_lure = tk.BooleanVar(value=False)
        self.lure_disabled = threading.Event()
        self.lure_disabled.set()
        self.use_lure.trace_add("write", lambda *_: self.update_lure_toggle())
        self.lure_key = tk.StringVar(value="↑")
        self.lure_limit = tk.IntVar(value=4)
        self.loot_stop_key = tk.StringVar(value="↑")
        self.loot_pokeball = tk.BooleanVar(value=False)
        self.attack_status = tk.StringVar(value="Ataques parados.")
        self.status = tk.StringVar(value="Selecione a janela do jogo com o minimapa aberto.")
        root.title("Biel Hazzard — Mapa")
        width = min(550, max(320, root.winfo_screenwidth() - 50))
        height = min(750, max(240, root.winfo_screenheight() - 120))
        root.geometry(f"{width}x{height}")
        outer = ttk.Frame(root)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, highlightthickness=0)
        page_scroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=page_scroll.set)
        page_scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        frame = ttk.Frame(canvas, padding=18)
        page = canvas.create_window((0, 0), window=frame, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(page, width=event.width))
        frame.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        self.windows = ttk.Combobox(frame, textvariable=self.window, state="readonly")
        self.windows.pack(fill="x")
        for name, action in (
            ("Atualizar janelas", self.refresh),
            ("Selecionar minimapa", self.configure_map),
            ("Gravar ataques · F8", self.record),
            ("Iniciar / parar ataques · F6", self.toggle_attacks),
            ("Marcar destino no mapa · F7", self.mark),
            ("Testar destino", self.test_destination),
            ("Salvar Hunt", self.save_route),
            ("Carregar Hunt", self.load_route),
            ("Rodar Hunt · F9", self.play),
            ("Parar · F10", self.stop),
        ):
            ttk.Button(frame, text=name, command=lambda fn=action: self.run_command(fn)).pack(fill="x", pady=2)
        route_options = ttk.Frame(frame)
        route_options.pack(fill="x", pady=3)
        ttk.Checkbutton(route_options, text="Repetir rota", variable=self.repeat_route).pack(side="left")
        ttk.Checkbutton(route_options, text="Pausar 4 s ao chegar",
                        variable=self.pause_at_destination).pack(side="left", padx=12)
        ttk.Checkbutton(frame, text="Retomar Hunt após 5 s parado",
                        variable=self.resume_when_still).pack(anchor="w", pady=3)
        ttk.Checkbutton(frame, text="Segundo plano (destinos do mapa)",
                        variable=self.background_route).pack(anchor="w", pady=3)
        ttk.Checkbutton(frame, text="Captura moderna (opcional)",
                        variable=self.modern_capture).pack(anchor="w", pady=3)
        ttk.Label(frame, textvariable=self.status, wraplength=510).pack(fill="x", pady=6)
        ttk.Label(frame, textvariable=self.attack_status, wraplength=510).pack(fill="x", pady=(0, 4))
        self.extra_status = tk.StringVar(value="Poké Bar parada.")
        poke_options = ttk.Frame(frame)
        poke_options.pack(fill="x", pady=1)
        ttk.Button(poke_options, text="Calibrar Poké Bar",
                   command=lambda: self.run_command(self.configure_poke)).pack(side="left")
        ttk.Button(poke_options, text="Iniciar/parar Poké Bar",
                   command=lambda: self.run_command(self.toggle_extra)).pack(side="left")
        self.poke_attack_tabs = ttk.Notebook(frame)
        self.poke_attack_tabs.pack(fill="x", pady=2)
        keys_tab = ttk.Frame(self.poke_attack_tabs)
        self.poke_commands_tab = ttk.Frame(self.poke_attack_tabs)
        self.poke_attack_tabs.add(keys_tab, text="Teclas")
        self.poke_attack_tabs.add(self.poke_commands_tab, text="Comandos de ataque")
        self.poke_attack_keys = tk.StringVar()
        self.poke_attack_commands = tk.StringVar()
        ttk.Label(keys_tab, text="Atalhos, ex. F1, F2").pack(side="left")
        ttk.Entry(keys_tab, textvariable=self.poke_attack_keys).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Label(self.poke_commands_tab, text="Chat Default, ex. m1, m2").pack(side="left")
        ttk.Entry(self.poke_commands_tab, textvariable=self.poke_attack_commands).pack(
            side="left", fill="x", expand=True, padx=4)
        combat_options = ttk.Frame(frame)
        combat_options.pack(fill="x", pady=1)
        ttk.Button(combat_options, text="Salvar perfil",
                   command=lambda: self.run_command(self.save_combat_profile)).pack(side="left")
        ttk.Button(combat_options, text="Carregar perfil",
                   command=lambda: self.run_command(self.load_combat_profile)).pack(side="left")
        self.use_battle = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Poké Bar e ataques só com alvo no Battle",
                        variable=self.use_battle).pack(anchor="w")
        ttk.Button(frame, text="Calibrar Battle vazio",
                   command=lambda: self.run_command(self.configure_battle)).pack(anchor="w")
        lure_options = ttk.Frame(frame)
        lure_options.pack(fill="x", pady=2)
        ttk.Checkbutton(lure_options, text="Lure", variable=self.use_lure).pack(side="left")
        ttk.Button(lure_options, text="Calibrar Battle do Lure",
                   command=lambda: self.run_command(self.configure_lure)).pack(side="left", padx=4)
        ttk.Label(lure_options, text="Parar com").pack(side="left", padx=(6, 2))
        ttk.Combobox(lure_options, textvariable=self.lure_key, state="readonly", width=6,
                     values=("↑", "↓", "←", "→")).pack(side="left")
        ttk.Label(lure_options, text="Inimigos").pack(side="left", padx=(6, 2))
        ttk.Spinbox(lure_options, from_=1, to=20, width=3, textvariable=self.lure_limit).pack(side="left")
        aim_options = ttk.Frame(frame)
        aim_options.pack(fill="x")
        self.use_battle_aim = tk.BooleanVar(value=False)
        ttk.Button(aim_options, text="Marcar clique da mira",
                   command=lambda: self.run_command(self.configure_aim)).pack(side="left")
        ttk.Checkbutton(aim_options, text="Mira no Battle a cada 1,5 s",
                        variable=self.use_battle_aim,
                        command=lambda: self.run_command(self.toggle_aim)).pack(side="left")
        ttk.Label(frame, textvariable=self.extra_status, wraplength=510).pack(fill="x", pady=4)
        loot_options = ttk.Frame(frame)
        loot_options.pack(fill="x", pady=2)
        self.use_loot = tk.BooleanVar(value=False)
        ttk.Checkbutton(loot_options, text="Auto Loot", variable=self.use_loot).pack(side="left")
        ttk.Button(loot_options, text="Adicionar corpo",
                   command=lambda: self.run_command(self.configure_loot_body)).pack(side="left")
        ttk.Button(loot_options, text="Calibrar janela de loot",
                   command=lambda: self.run_command(self.configure_loot_panel)).pack(side="left")
        ttk.Button(loot_options, text="Testar Auto Loot",
                   command=lambda: self.run_command(self.test_loot)).pack(side="left")
        ttk.Button(loot_options, text="Corpos cadastrados",
                   command=lambda: self.run_command(self.manage_loot_bodies)).pack(side="left")
        loot_stop_options = ttk.Frame(frame)
        loot_stop_options.pack(fill="x", pady=(0, 2))
        ttk.Label(loot_stop_options, text="Parar caminhada para lotear").pack(side="left")
        ttk.Combobox(loot_stop_options, textvariable=self.loot_stop_key, state="readonly", width=5,
                     values=("↑", "↓", "←", "→", "Esc")).pack(side="left", padx=4)
        ttk.Checkbutton(loot_stop_options, text="Usar Pokébola (F2) nos corpos",
                        variable=self.loot_pokeball).pack(side="left", padx=4)
        self.bag_grid = self.bag_quantity = None
        self.bag_items = []
        self.use_bag_transfer = tk.BooleanVar(value=False)
        bags = ttk.Frame(frame)
        bags.pack(fill="x", pady=2)
        ttk.Checkbutton(bags, text="Guardar loot nas bags", variable=self.use_bag_transfer,
                        command=lambda: self.run_command(self.toggle_bag_transfer)).pack(side="left")
        self.bag_status = tk.StringVar(value="Transferência da Pokébag desligada.")
        ttk.Button(bags, text="Calibrar Pokébag",
                   command=lambda: self.run_command(self.configure_bag_grid)).pack(side="left")
        ttk.Button(bags, text="Calibrar OK da quantidade",
                   command=lambda: self.run_command(self.configure_bag_quantity, show_error=True)).pack(side="left")
        bag_filter = ttk.Frame(frame)
        bag_filter.pack(fill="x", pady=2)
        ttk.Button(bag_filter, text="Adicionar bag interna",
                   command=lambda: self.run_command(lambda: self.configure_bag_item(internal_bag=True))
                   ).pack(side="left")
        ttk.Button(bag_filter, text="Marcar item para guardar",
                   command=lambda: self.run_command(self.configure_bag_item)).pack(side="left")
        ttk.Button(bag_filter, text="Limpar itens marcados",
                   command=self.clear_bag_items).pack(side="left")
        self.bag_item_count = tk.StringVar(value="Todos os itens")
        ttk.Label(bag_filter, textvariable=self.bag_item_count).pack(side="left", padx=4)
        ttk.Label(frame, textvariable=self.bag_status, wraplength=510).pack(fill="x")
        route_panel = ttk.LabelFrame(frame, text="Destinos da Hunt", padding=6)
        route_panel.pack(fill="both", expand=True)
        rows = ttk.Frame(route_panel)
        rows.pack(fill="both", expand=True)
        self.destination_rows = []
        self.destinations = tk.Listbox(rows, height=4, exportselection=False)
        scrollbar = ttk.Scrollbar(rows, orient="vertical", command=self.destinations.yview)
        self.destinations.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.destinations.pack(side="left", fill="both", expand=True)
        ttk.Button(route_panel, text="Gravar ação no destino selecionado",
                   command=lambda: self.run_command(self.record_transition)).pack(fill="x")
        presets = ttk.Frame(route_panel)
        presets.pack(fill="x")
        self.destination_preset = tk.StringVar(value="↑ Cima")
        ttk.Combobox(presets, textvariable=self.destination_preset, state="readonly", width=19,
                     values=("↑ Cima", "↓ Baixo", "← Esquerda", "→ Direita", "Rope (F3)")).pack(side="left")
        ttk.Button(presets, text="Vincular ao destino",
                   command=lambda: self.run_command(self.set_destination_preset)).pack(side="left")
        ttk.Button(route_panel, text="Apagar linha selecionada",
                   command=lambda: self.run_command(self.remove_destination)).pack(anchor="w", pady=(6, 0))
        def scroll_page(event):
            if event.widget is not self.destinations and event.delta:
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        root.bind("<MouseWheel>", scroll_page, add="+")
        self.hunt_start_window = None
        self.mark_generation = 0
        self.keyboard = keyboard.Listener(on_press=self.key_down, on_release=self.key_up,
                                          win32_event_filter=self.filter_keyboard_event)
        self.keyboard.start()
        self.transition_mouse = mouse.Listener(on_click=self.record_transition_click)
        self.transition_mouse.start()
        self.refresh()
        self.poll()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def run_command(self, action, *, show_error=False):
        if self.busy:
            if show_error:
                messagebox.showwarning("Calibração", "Conclua a calibração em andamento primeiro.", parent=self.root)
            return
        try:
            action()
        except Exception as exc:
            self.status.set(str(exc))
            if show_error:
                messagebox.showerror("Calibração", str(exc), parent=self.root)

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
            if self.attack_worker or self.worker or self.extra_workers:
                raise ValueError("Pare a Hunt e os ataques antes de trocar de janela.")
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
        self.mark_generation += 1
        self.hunt_start_window = None
        if self.worker:
            if self.testing_destination:
                self.mark_after_test = True
                self.cancel.set()
                self.status.set("Encerrando o teste para marcar o próximo destino.")
            else:
                self.status.set("Use Parar (F10) para encerrar a execução antes de marcar.")
            return
        if self.transition_recording is not None:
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
                self.actions.append(("map", patches, point))
            count = self.refresh_destinations(select_last=True)
            self.status.set(f"Destino {count} marcado. Marque o próximo ou teste só este ponto.")
        finally:
            self.busy = False
            if self.recording:
                self.focus()
            else:
                self.root.deiconify()

    def save_combat_profile(self):
        if self.recording:
            raise ValueError("Encerre a gravação antes de salvar.")
        loot = None
        if self.loot_bodies and self.loot_bodies[2] and self.loot_panel and self.loot_bodies[0] == self.loot_panel[0]:
            key, area, bodies = self.loot_bodies
            loot = encode_loot(area, bodies, self.loot_panel[1], key[1], self.loot_stop_key.get())
            loot["use_pokeball"] = self.loot_pokeball.get()
        if not self.attack_actions and self.poke_config is None and loot is None:
            raise ValueError("Grave ataques ou calibre a Poké Bar ou o Auto Loot antes de salvar.")
        filename = filedialog.asksaveasfilename(parent=self.root, defaultextension=".combat",
                                               filetypes=[("Combate do Biel", "*.combat")])
        if filename:
            save_combat(Path(filename), self.attack_actions, self.poke_config, loot)
            self.extra_status.set("Perfil de combate salvo.")

    def load_combat_profile(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de carregar.")
        filename = filedialog.askopenfilename(parent=self.root, filetypes=[("Combate do Biel", "*.combat")])
        if not filename:
            return
        attacks, poke, loot = load_combat(Path(filename))
        if poke is not None or loot is not None:
            self.select()
            size = self.client_bounds()[2:]
            if poke is not None and poke[0] != size:
                raise ValueError("Use o mesmo tamanho de janela em que salvou a Poké Bar.")
            if loot is not None:
                area, bodies, panel, stop_key = decode_loot(loot, size)
                key = self.target, size
                self.loot_bodies = key, area, bodies
                self.loot_panel = key, panel
                self.loot_history = LootHistory(area)
                self.loot_stop_key.set(stop_key)
                self.loot_pokeball.set(loot.get("use_pokeball") is True)
            if poke is not None:
                self.poke_config = self.target, size, poke[1]
        if attacks:
            self.attack_actions = attacks
            self.attack_status.set("Ataques carregados. F6 para iniciar.")
        self.extra_status.set("Perfil carregado. Ative os modos que quiser usar.")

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
                                  self.map_client_size, self.actions + self.attack_actions, self.marker_image)
                self.status.set(f"Hunt salva com {count} destinos em ordem.")
        finally:
            self.busy = False

    def load_route(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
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
            self.actions = [action for action in actions if action[0] in ("map", "transition")]
            self.attack_actions = [action for action in actions if action[0] == "input"]
            self.attack_status.set("Ataques carregados. F6 para iniciar." if self.attack_actions else "Ataques parados.")
            self.refresh_destinations()
            self.target = None
            if marker_image is None:
                self.status.set(f"Hunt carregada com {len(self.destination_indices())} destinos. Use Selecionar minimapa para atualizar a cruz.")
            else:
                self.status.set(f"Hunt carregada com {len(self.destination_indices())} destinos. Selecione o jogo e clique em Rodar Hunt.")
        finally:
            self.busy = False

    def record_transition(self):
        if self.recording or self.worker or self.attack_worker or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de gravar a ação do destino.")
        selection = self.destinations.curselection()
        if not selection:
            raise ValueError("Selecione um destino antes de gravar a ação.")
        self.select()
        self.focus()
        with self.lock:
            self.transition_recording = (self.destination_indices()[self.destination_rows[selection[0]][0]], [], set())
            self.last_event = time.monotonic()
            self.recording = True
        self.status.set("Gravando a ação do destino. Faça a ação no jogo e aperte F11 para salvar.")

    def record_transition_click(self, x, y, button, pressed):
        if self.transition_recording is None or button not in (mouse.Button.left, mouse.Button.right):
            return
        if self.foreground():
            left, top, width, height = self.client_bounds()
            if 0 <= x-left < width and 0 <= y-top < height:
                self.store_input(("click", (x-left, y-top), button.name, pressed))

    def set_destination_preset(self):
        if self.recording or self.worker:
            raise ValueError("Pare a Hunt ou a gravação antes de vincular uma ação.")
        selection = self.destinations.curselection()
        if not selection:
            raise ValueError("Selecione um destino na lista.")
        number = self.destination_rows[selection[0]][0]
        name = self.destination_preset.get()
        key = {"↑ Cima": 38, "↓ Baixo": 40, "← Esquerda": 37, "→ Direita": 39, "Rope (F3)": 114}[name]
        events = ((0, ("key", key, True)), (.10, ("key", key, False)))
        self.set_destination_transition(self.destination_indices()[number], events)
        self.select_destination_row(number)
        self.status.set(f"{name} vinculado ao destino {number + 1}. Salve a Hunt para guardar.")

    def set_destination_transition(self, index, events):
        action = ("transition", 0, tuple(events))
        next_index = index + 1
        if next_index < len(self.actions) and self.actions[next_index][0] == "transition":
            self.actions[next_index] = action
        else:
            self.actions.insert(next_index, action)
        self.refresh_destinations()

    def finish_transition(self):
        if self.transition_recording is None:
            return
        with self.lock:
            index, events, held = self.transition_recording
            self.transition_recording = None
            self.recording = False
        if events and not held:
            self.set_destination_transition(index, events)
            self.status.set("Ação gravada. Salve a Hunt para guardar a alteração.")
        else:
            self.status.set("Ação não gravada. Solte todas as teclas e botões antes de apertar F11.")
        self.root.deiconify()

    def record(self):
        if self.worker or self.attack_worker:
            return
        if self.transition_recording is not None:
            return
        if self.recording:
            with self.lock:
                self.recording = False
                self.attack_actions.extend(("input", 0, ("key", key, False)) for key in self.keys)
                self.keys.clear()
            self.root.deiconify()
            self.attack_status.set("Ataques gravados. F6 para iniciar." if self.attack_actions else "Nenhuma tecla gravada.")
            return
        self.select()
        self.focus()
        with self.lock:
            self.attack_actions.clear()
            self.last_event = time.monotonic()
            self.recording = True
        self.attack_status.set("Gravando teclas de ataque. F8 para encerrar.")

    def store_input(self, data):
        with self.lock:
            if self.recording and not self.busy and self.foreground():
                if self.transition_recording is not None:
                    _, events, held = self.transition_recording
                    identity = (data[0], data[1] if data[0] == "key" else data[2])
                    if data[-1] == (identity in held):
                        return
                    (held.add if data[-1] else held.discard)(identity)
                    now = time.monotonic()
                    events.append((now - self.last_event if events else 0, data))
                    self.last_event = now
                    return
                if data[0] != "key":
                    return
                _, vk, pressed = data
                if pressed:
                    self.keys.add(vk)
                elif vk in self.keys:
                    self.keys.remove(vk)
                else:
                    return
                now = time.monotonic()
                self.attack_actions.append(("input", now-self.last_event, data))
                self.last_event = now

    def configure_battle(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de calibrar.")
        self.select()
        self.busy = True
        try:
            self.focus()
            frame = self.capture()
            title = "Battle vazio: selecione as linhas de inimigos, sem incluir seu Pokémon"
            x, y, w, h = map(int, cv2.selectROI(title, frame, False, False))
            if min(w, h) < 8:
                return
            size = frame.shape[::-1]
            source = WindowMinimap(self.target, (x, y, w, h), size, require_contrast=False)
            self.battle_config = self.target, size
            self.battle_presence = BattlePresence(source.read, frame[y:y+h, x:x+w].copy())
            self.use_battle.set(True)
            self.extra_status.set("Battle calibrado. Inicie a Poké Bar e os ataques para aguardar alvos.")
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def battle_gate(self, *, required=False):
        if not required and not self.use_battle.get():
            return None
        if self.battle_config != (self.target, self.client_bounds()[2:]):
            raise ValueError("Calibre o Battle vazio para a janela e o tamanho atuais.")
        return self.battle_presence

    def configure_aim(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de marcar a mira.")
        self.select()
        self.busy = True
        try:
            self.focus()
            frame = self.capture()
            point = self.choose_point(frame, "Mira: clique na posição do alvo no Battle")
            if point is not None:
                self.aim_config = self.target, frame.shape[::-1], (point,)
                self.extra_status.set("Clique da mira marcado.")
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def toggle_aim(self):
        self.use_battle_aim.set(False)
        if self.toggle_extra("Mira no Battle"):
            self.use_battle_aim.set(True)

    def toggle_attacks(self):
        if self.attack_worker:
            self.attack_cancel.set()
            return
        if self.recording:
            raise ValueError("Encerre a gravação com F8 antes de iniciar os ataques.")
        if not self.attack_actions:
            raise ValueError("Grave as teclas de ataque com F8 primeiro.")
        self.select()
        background = self.background_route.get()
        if not background:
            self.focus()
        battle = self.battle_gate()
        self.attack_cancel.clear()
        self.attack_worker = threading.Thread(
            target=self.play_attacks, args=(tuple(self.attack_actions), self.target, background, battle), daemon=True
        )
        self.attack_status.set("Ataques rodando. F6 para parar.")
        self.attack_worker.start()

    def play_attacks(self, actions, target, background, battle):
        status = "Ataques parados."
        try:
            kb = keyboard.Controller()

            def ready():
                if not win32gui.IsWindow(target):
                    raise RuntimeError("A janela do OTP foi fechada.")
                return ((background or self.foreground())
                        and (battle is None or battle.ready()))

            def send(vk, pressed):
                if background or not self.foreground():
                    send_key(target, vk, pressed)
                else:
                    (kb.press if pressed else kb.release)(keyboard.KeyCode.from_vk(vk))

            repeat_attacks(actions, self.attack_cancel, ready, send, lambda vk: send(vk, False))
        except Exception as error:
            status = f"Ataques parados: {error}"
        finally:
            self.commands.put(("attack_done", status))

    @staticmethod
    def filter_keyboard_event(_message, data):
        # Do not start a Hunt when the bot or another app injects F9.
        return not (data.vkCode == 0x78 and data.flags & 0x10)

    def key_down(self, key):
        if key == keyboard.Key.f9:
            if not self.busy and not self.recording and self.hunt_start_window is None:
                self.hunt_start_window = win32gui.GetForegroundWindow()
            return
        if key == keyboard.Key.f11 and self.transition_recording is not None:
            return
        if key not in HOTKEYS:
            vk = getattr(getattr(key, "value", key), "vk", None)
            if vk:
                self.store_input(("key", vk, True))

    def key_up(self, key):
        if key == keyboard.Key.f9:
            window = self.hunt_start_window
            self.hunt_start_window = None
            if window and not self.busy and not self.recording and win32gui.GetForegroundWindow() == window:
                self.commands.put(("hunt_hotkey", window, self.mark_generation))
            return
        if key == keyboard.Key.f11 and self.transition_recording is not None:
            self.commands.put("finish_transition")
            return
        if key in HOTKEYS:
            self.commands.put(HOTKEYS[key])
        else:
            vk = getattr(getattr(key, "value", key), "vk", None)
            if vk:
                self.store_input(("key", vk, False))

    def configure_poke(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de calibrar.")
        self.select()
        self.busy = True
        title = "Pokemon em ordem | Enter para salvar | Esc para cancelar"
        try:
            self.focus()
            frame = self.capture()
            preview = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
            points = []
            cv2.namedWindow(title, cv2.WINDOW_NORMAL)

            def clicked(event, x, y, *_):
                if event != cv2.EVENT_LBUTTONUP or not (0 <= x < frame.shape[1] and 0 <= y < frame.shape[0]):
                    return
                if any(max(abs(x-a), abs(y-b)) <= 5 for a, b in points):
                    return
                points.append((x, y))
                cv2.circle(preview, (x, y), 8, (25, 210, 255), 2)
                cv2.putText(preview, str(len(points)), (x+10, y), cv2.FONT_HERSHEY_SIMPLEX, .55, (25, 210, 255), 2)
                cv2.imshow(title, preview)

            cv2.imshow(title, preview)
            cv2.setMouseCallback(title, clicked)
            while cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) >= 1:
                key = cv2.waitKey(30)
                if key == 27:
                    return
                if key in (10, 13):
                    if len(points) < 2:
                        raise ValueError("Marque pelo menos dois Pokémon.")
                    self.poke_config = (self.target, frame.shape[::-1], tuple(points))
                    self.extra_status.set(f"Poké Bar calibrada com {len(points)} Pokémon.")
                    return
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def manage_loot_bodies(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de editar os corpos.")
        if not self.loot_bodies or not self.loot_bodies[2]:
            self.extra_status.set("Nenhum corpo cadastrado.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Corpos cadastrados")
        dialog.transient(self.root)
        dialog.grab_set()
        entries = tk.Listbox(dialog, height=8, exportselection=False)
        entries.pack(fill="both", expand=True, padx=8, pady=8)
        preview = ttk.Label(dialog)
        preview.pack(padx=8, pady=4)

        def update_preview(_event=None):
            selected = entries.curselection()
            if selected:
                image = Image.fromarray(self.loot_bodies[2][selected[0]])
                image.thumbnail((140, 90))
                preview.image = ImageTk.PhotoImage(image)
                preview.configure(image=preview.image)
            else:
                preview.configure(image="")
                preview.image = None

        def remove_selected():
            selected = entries.curselection()
            if not selected:
                return
            index = selected[0]
            key, area, bodies = self.loot_bodies
            self.loot_bodies = key, area, bodies[:index] + bodies[index+1:]
            self.loot_history = LootHistory(area)
            self.extra_status.set(f"Auto Loot: {len(bodies)-1} corpo(s) cadastrado(s).")
            if len(bodies) == 1:
                self.use_loot.set(False)
                dialog.destroy()
            else:
                fill_list(min(index, len(bodies)-2))

        def fill_list(index):
            entries.delete(0, tk.END)
            for number, _ in enumerate(self.loot_bodies[2], 1):
                entries.insert(tk.END, f"Corpo {number}")
            entries.selection_set(index)
            entries.see(index)
            update_preview()

        entries.bind("<<ListboxSelect>>", update_preview)
        ttk.Button(dialog, text="Remover selecionado", command=remove_selected).pack(pady=8)
        fill_list(0)

    def configure_loot_body(self):
        self.configure_loot(panel=False)

    def configure_loot_panel(self):
        self.configure_loot(panel=True)

    def configure_loot(self, *, panel):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de calibrar.")
        count = simpledialog.askinteger("Auto Loot", "Quantos espaços cabem na linha de loot? Deixe o último vazio.",
                                        initialvalue=5, minvalue=2, maxvalue=16) if panel else None
        if panel and count is None:
            return
        self.select()
        self.busy = True
        try:
            self.focus()
            frame = self.capture()
            key = self.target, frame.shape[::-1]

            def region(title, image):
                rect = tuple(map(int, cv2.selectROI(title, image, False, False)))
                cv2.destroyWindow(title)
                return rect if min(rect[2:]) >= 8 else None

            if panel:
                header = region("Loot: selecione apenas o texto Fainted do painel aberto", frame)
                if header is None:
                    return
                if crop(frame, header).std() < 8:
                    raise ValueError("Selecione o texto visível Fainted no cabeçalho.")
                grid = region("Loot: selecione a linha inteira de espacos, com o ultimo vazio", frame)
                if grid is None:
                    return
                slots = slots_in_row(grid, count)
                if min(slot[2] for slot in slots) < 8:
                    raise ValueError("A área selecionada é pequena para a quantidade de espaços.")
                close = self.choose_point(frame, "Loot: clique no X que fecha a janela do corpo")
                if not close:
                    return
                self.loot_panel = key, (header, crop(frame, header).copy(), slots,
                                        crop(frame, slots[-1]).copy(), close)
                self.extra_status.set("Janela de loot calibrada. Feche o corpo antes de rodar a Hunt.")
            else:
                existing = self.loot_bodies if self.loot_bodies and self.loot_bodies[0] == key else None
                area = existing[1] if existing else region("Loot: selecione a area de busca ao redor do personagem", frame)
                if area is None:
                    return
                scene = crop(frame, area)
                body = region("Loot: selecione um corpo isolado", scene)
                if body is None:
                    return
                sample = crop(scene, body).copy()
                if sample.std() < 8:
                    raise ValueError("Selecione um corpo com detalhes visíveis.")
                bodies = existing[2] if existing else ()
                self.loot_bodies = key, area, (*bodies, sample)
                self.loot_history = LootHistory(area)
                self.extra_status.set(f"Auto Loot: {len(bodies)+1} aparência(s) de corpo calibrada(s).")
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def update_lure_toggle(self):
        if self.use_lure.get():
            self.lure_disabled.clear()
        else:
            self.lure_disabled.set()

    def configure_lure(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de calibrar.")
        self.select()
        self.busy = True
        try:
            self.focus()
            frame = self.capture()
            title = "Lure: com Battle vazio, marque a lista sem o título e sem a barra de rolagem"
            x, y, w, h = map(int, cv2.selectROI(title, frame, False, False))
            if w < 24 or h < 16:
                return
            cv2.destroyWindow(title)
            area = frame[y:y+h, x:x+w]
            separator = self.choose_point(area, "Lure: clique no final da primeira linha")
            if separator is None:
                return
            row_height = separator[1] + 1
            if not 8 <= row_height <= h:
                raise ValueError("Marque o final da primeira linha do Battle.")
            self.lure_config = self.target, frame.shape[::-1], (x, y, w, h), area.copy(), row_height
            self.use_lure.set(True)
            self.extra_status.set(f"Battle calibrado para até {h // row_height} linhas visíveis.")
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def toggle_extra(self, mode="Poké Bar"):
        aim = mode == "Mira no Battle"
        stop = self.extra_stops[mode]
        if mode in self.extra_workers:
            stop.set()
            return
        if self.recording:
            raise ValueError("Encerre a gravação antes de iniciar.")
        config = self.aim_config if aim else self.poke_config
        self.select()
        if config is None or config[0] != self.target or config[1] != self.client_bounds()[2:]:
            raise ValueError(f"Calibre {mode} para a janela e o tamanho atuais.")
        background = self.background_route.get()
        commands_selected = not aim and self.poke_attack_tabs.select() == str(self.poke_commands_tab)
        commands = ()
        attack_keys = ()
        if commands_selected:
            commands = tuple(command.strip() for command in self.poke_attack_commands.get().split(",")
                             if command.strip())
            if commands and background:
                raise ValueError("Comandos de ataque usam o chat Default em primeiro plano. Desmarque Segundo plano.")
        elif not aim:
            attack_keys = parse_attack_keys(self.poke_attack_keys.get())
        if not background:
            self.focus()
        battle = self.battle_gate(required=aim)
        stop.clear()
        worker = threading.Thread(target=self.play_extra,
                                  args=(mode, config, stop, background, battle, 1.5, attack_keys, commands),
                                  daemon=True)
        self.extra_workers[mode] = worker
        self.extra_status.set(f"{mode} em execução.")
        worker.start()
        return True

    def play_extra(self, mode, config, stop, background, battle, interval, attack_keys, commands):
        target, size, points = config
        aim = mode == "Mira no Battle"
        result = f"{mode} parado."
        try:
            pointer = mouse.Controller()
            kb = keyboard.Controller() if (attack_keys or commands) and not background else None

            def click(point):
                if battle is not None and not battle.ready():
                    return False
                with self.click_lock:
                    if stop.is_set():
                        return False
                    if background:
                        click_minimap(target, *point, size, move_pointer=not aim)
                    else:
                        if not self.foreground():
                            return False
                        left, top, width, height = self.client_bounds()
                        if (width, height) != size:
                            raise RuntimeError("Calibre novamente após redimensionar o jogo.")
                        position = (left+point[0], top+point[1])
                        previous = pointer.position if aim else None
                        pointer.position = position
                        try:
                            if not self.foreground() or stop.is_set():
                                return False
                            pointer.click(mouse.Button.left)
                        finally:
                            if previous is not None and pointer.position == position:
                                pointer.position = previous
                    if aim:
                        self.last_aim_click = time.monotonic()
                    for vk in attack_keys:
                        if stop.is_set() or (not background and not self.foreground()):
                            break
                        if background:
                            send_key(target, vk, True)
                            send_key(target, vk, False)
                        else:
                            kb.tap(keyboard.KeyCode.from_vk(vk))
                    for command in commands:
                        if stop.is_set() or not self.foreground():
                            break
                        kb.type(command)
                        if stop.is_set() or not self.foreground():
                            break
                        kb.tap(keyboard.Key.enter)
                    return True

            cycle_pokemon(points, stop, click, interval)
        except Exception as error:
            result = f"{mode} parado: {error}"
        finally:
            self.commands.put(("extra_done", mode, result))

    def navigate(self, patches, point, pointer, background_capture=None, lure=None, scan_for_visible=False,
                 *, retry_click=True, loot=None, resume_when_still=False, settle_for_action=False, after_transition=False):
        if background_capture is not None:
            x, y, _, _ = self.roi

            def background_click(destination):
                with self.click_lock:
                    if not self.cancel.is_set():
                        click_minimap(self.target, x+destination[0], y+destination[1], self.map_client_size)

            follow_destination(
                background_capture.read, background_click, self.cancel, patches, point, self.marker,
                marker_image=self.marker_image, lure=lure, scan_for_visible=scan_for_visible,
                retry_click=retry_click, loot=loot, resume_when_still=resume_when_still,
                aim_click_at=(lambda: self.last_aim_click) if retry_click else None, settle_for_action=settle_for_action, after_transition=after_transition,
                on_capture_wait=lambda: self.commands.put(
                    ("progress", "Minimapa indisponível. Deixe-o visível para retomar o mesmo destino.")
                ),
            )
            return

        def click(destination):
            with self.click_lock:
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
                           patches, point, self.marker, marker_image=self.marker_image, lure=lure,
                           scan_for_visible=scan_for_visible, retry_click=retry_click, loot=loot,
                           resume_when_still=resume_when_still,
                           aim_click_at=(lambda: self.last_aim_click) if retry_click else None,
                           settle_for_action=settle_for_action, after_transition=after_transition)

    def destination_indices(self):
        return [index for index, action in enumerate(self.actions) if action[0] == "map"]

    def select_destination_row(self, number):
        row = self.destination_rows.index((number, False))
        self.destinations.selection_set(row)
        self.destinations.see(row)

    def refresh_destinations(self, select_last=False):
        indices = self.destination_indices()
        self.destination_rows.clear()
        self.destinations.delete(0, tk.END)
        for number, index in enumerate(indices):
            self.destinations.insert(tk.END, f"Destino {number + 1}")
            self.destination_rows.append((number, False))
            if index + 1 < len(self.actions) and self.actions[index + 1][0] == "transition":
                self.destinations.insert(tk.END, "    Ação gravada")
                self.destination_rows.append((number, True))
        if indices and select_last:
            self.select_destination_row(len(indices) - 1)
        return len(indices)

    def remove_destination(self):
        if self.recording or self.worker:
            return
        selection = self.destinations.curselection()
        if not selection:
            raise ValueError("Selecione uma linha para apagar.")
        number, action_only = self.destination_rows[selection[0]]
        index = self.destination_indices()[number]
        if action_only:
            del self.actions[index + 1]
            message = f"Ação do destino {number + 1} apagada."
        else:
            del self.actions[index]
            if index < len(self.actions) and self.actions[index][0] == "transition":
                del self.actions[index]
            message = f"Destino {number + 1} apagado."
        count = self.refresh_destinations()
        if count:
            self.select_destination_row(min(number, count - 1))
        self.status.set(f"{message} Salve a Hunt para guardar a alteração.")

    def test_destination(self):
        if self.recording or self.worker:
            return
        indices = self.destination_indices()
        if not indices:
            raise ValueError("Marque um destino antes de testar.")
        selection = self.destinations.curselection()
        number = self.destination_rows[selection[0]][0] if selection else len(indices) - 1
        destination = self.actions[indices[number]]
        self.start_replay((destination,), looping=False, test_number=number + 1)

    def play(self):
        if self.recording or self.worker:
            return
        if not self.actions:
            raise ValueError("Grave comandos ou marque um destino primeiro.")
        self.start_replay(tuple(self.actions), looping=self.repeat_route.get())

    def start_replay(self, actions, looping, test_number=None):
        self.select()
        background = self.background_route.get()
        if background and any(kind == "input" and data[0] != "key" for kind, _, data in actions):
            raise ValueError("Segundo plano aceita destinos e teclas. Desmarque para reproduzir ações do mouse gravadas.")
        if not background:
            self.focus()
        lure_config = None
        if test_number is None and self.use_lure.get():
            if self.lure_config is None or self.lure_config[:2] != (self.target, self.client_bounds()[2:]):
                self.root.deiconify()
                raise ValueError("Calibre o Lure com a janela e tamanho atuais.")
            try:
                limit = self.lure_limit.get()
            except tk.TclError as error:
                raise ValueError("Escolha uma quantidade de inimigos entre 1 e 20.") from error
            if not 1 <= limit <= min(20, self.lure_config[2][3] // self.lure_config[4]):
                raise ValueError("O limite do Lure precisa caber nas linhas visíveis do Battle.")
            vk = {"←": 37, "↑": 38, "→": 39, "↓": 40}[self.lure_key.get()]
            lure_config = (*self.lure_config, limit, vk)
        loot_config = None
        if test_number is None and self.use_loot.get():
            loot_config = self.loot_configuration()
        self.cancel.clear()
        self.testing_destination = test_number is not None
        self.mark_after_test = False
        self.worker = threading.Thread(
            target=self.replay,
            args=(actions, looping, test_number, background, self.modern_capture.get(),
                  self.pause_at_destination.get(), lure_config, loot_config),
            kwargs={"resume_when_still": test_number is None and self.resume_when_still.get()},
            daemon=True,
        )
        self.worker.start()

    def capture_bag_frame(self):
        width, height = self.client_bounds()[2:]
        source = WindowMinimap(self.target, (0, 0, width, height), (width, height), require_contrast=False)
        try:
            frame = source.read()
        finally:
            source.close()
        if frame is None:
            raise ValueError("Imagem da Pokébag indisponível. Deixe a janela do jogo visível.")
        return frame

    def configure_bag_grid(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de calibrar a Pokébag.")
        rows = simpledialog.askinteger("Pokébag", "Quantas linhas de slots estão visíveis?",
                                       parent=self.root, minvalue=1, maxvalue=35)
        if rows is None:
            return
        columns = simpledialog.askinteger("Pokébag", "Quantas colunas de slots estão visíveis?",
                                          parent=self.root, minvalue=1, maxvalue=35)
        if columns is None:
            return
        self.select()
        self.busy = True
        try:
            self.focus()
            frame = self.capture_bag_frame()
            title = "Pokebag: arraste sobre a grade inteira e pressione Enter"
            x, y, w, h = map(int, cv2.selectROI(title, frame, False, False))
            cv2.destroyWindow(title)
            if not w or not h:
                self.extra_status.set("Seleção cancelada. Arraste sobre a grade e pressione Enter.")
                return
            if w // columns < 8 or h // rows < 8:
                raise ValueError("A seleção é pequena para esse número de linhas e colunas.")
            slots = tuple(slot for row in range(rows)
                          for slot in slots_in_row((x, y + h * row // rows, w,
                                                   h * (row + 1) // rows - h * row // rows), columns))
            size = self.client_bounds()[2:]
            if frame.shape[::-1] != size:
                raise ValueError("O tamanho da janela mudou durante a captura. Calibre com a janela estável.")
            previous = self.bag_grid
            key = self.target, size
            samples = previous[2] if previous and previous[0] == key else ()
            self.bag_grid = key, slots, samples
            self.extra_status.set(f"Grade da Pokébag calibrada: {rows} linhas × {columns} colunas.")
            self.root.deiconify()
            messagebox.showinfo("Pokébag calibrada",
                                "Grade salva. Agora você pode marcar as bags internas e os itens.",
                                parent=self.root)
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def clear_bag_items(self):
        self.bag_items.clear()
        self.bag_item_count.set("Todos os itens")

    def configure_bag_item(self, *, internal_bag=False):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de marcar um item.")
        self.select()
        if not self.bag_grid:
            raise ValueError("Em Calibrar Pokébag, arraste sobre a grade e pressione Enter.")
        if self.bag_grid[0] != (self.target, self.client_bounds()[2:]):
            raise ValueError("A janela ou o tamanho mudou. Calibre novamente a grade da Pokébag.")
        self.busy = True
        try:
            self.focus()
            frame = self.capture_bag_frame()
            title = ("Pokebag: clique na bag interna" if internal_bag
                     else "Pokebag: clique no item que quer guardar")
            point = self.choose_point(frame, title)
            if point is None:
                return
            slot = next((rect for rect in self.bag_grid[1]
                         if rect[0] <= point[0] < rect[0] + rect[2]
                         and rect[1] <= point[1] < rect[1] + rect[3]), None)
            if slot is None:
                raise ValueError("Marque um item dentro da grade da Pokébag.")
            icon = crop(frame, slot) if internal_bag else loot_item_icon(frame, slot)
            if icon.std() < 8:
                raise ValueError("Marque o ícone de um item visível.")
            if internal_bag:
                key, slots, samples = self.bag_grid
                samples = (*samples, icon.copy())
                self.bag_grid = key, slots, samples
                self.extra_status.set(f"{len(samples)} aparência(s) de bag cadastrada(s).")
            else:
                self.bag_items.append(icon.copy())
                self.bag_item_count.set(f"{len(self.bag_items)} item(ns) marcado(s)")
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def configure_bag_quantity(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers:
            raise ValueError("Pare os modos ativos antes de calibrar a quantidade.")
        self.select()
        width, height = self.client_bounds()[2:]
        key = self.target, (width, height)
        frame = self.capture_bag_frame()
        self.busy = True
        try:
            title = "Quantidade: selecione o titulo fixo da janela aberta"
            rect = tuple(map(int, cv2.selectROI(title, frame, False, False)))
            cv2.destroyWindow(title)
            if not rect[2] or not rect[3]:
                return
            if min(rect[2:]) < 8 or crop(frame, rect).std() < 8:
                raise ValueError("Selecione o título inteiro da janela de quantidade na captura.")
            ok = self.choose_point(frame, "Quantidade: clique no botao OK")
            if ok is not None:
                x, y = ok
                button = (max(0, x - 9), max(0, y - 6), 19, 13)
                button_sample = crop(frame, button).copy()
                if min(button_sample.shape) < 8 or button_sample.std() < 5:
                    raise ValueError("Marque o centro do botão OK com o texto visível.")
                self.bag_quantity = key, rect, crop(frame, rect).copy(), ok, (button, button_sample)
                self.extra_status.set("OK calibrado pela captura.")
        finally:
            cv2.destroyAllWindows()
            self.busy = False
            self.root.deiconify()

    def loot_configuration(self):
        key = self.target, self.client_bounds()[2:]
        if not self.loot_bodies or not self.loot_bodies[2] or not self.loot_panel or self.loot_bodies[0] != key or self.loot_panel[0] != key:
            raise ValueError("Calibre um corpo e a janela de loot para o tamanho atual.")
        stop_vk = {"←": 37, "↑": 38, "→": 39, "↓": 40, "Esc": 27}[self.loot_stop_key.get()]
        return key, (*self.loot_bodies[1:], *self.loot_panel[1]), stop_vk, self.loot_pokeball.get()

    def toggle_bag_transfer(self):
        mode = "Pokébag"
        stop = self.extra_stops[mode]
        self.use_bag_transfer.set(False)
        if mode in self.extra_workers:
            stop.set()
            return
        self.select()
        key = self.target, self.client_bounds()[2:]
        if not self.bag_grid or not self.bag_quantity or self.bag_grid[0] != key or self.bag_quantity[0] != key:
            raise ValueError("Calibre a Pokébag e o OK da quantidade para a janela atual.")
        if not self.bag_grid[2]:
            raise ValueError("Marque pelo menos uma bag em Adicionar bag interna.")
        config = (*self.bag_grid[1:], *self.bag_quantity[1:4], tuple(self.bag_items), self.bag_quantity[4])
        background = self.background_route.get()
        if not background:
            self.focus()
        stop.clear()
        worker = threading.Thread(target=self.watch_bag, args=(key, config, background, stop), daemon=True)
        self.extra_workers[mode] = worker
        self.use_bag_transfer.set(True)
        self.bag_status.set("Pokébag: aguardando novos itens.")
        worker.start()

    def watch_bag(self, key, config, background, stop):
        loot_target, loot_size = key
        result = "Transferência da Pokébag desligada."
        try:
            pointer = mouse.Controller()
            source = WindowMinimap(loot_target, (0, 0, *loot_size), loot_size, require_contrast=False)

            def read():
                if not background and not self.foreground():
                    return None
                return source.read()

            def confirm(point, right):
                if stop.is_set():
                    return False
                if background:
                    click_minimap(loot_target, *point, loot_size, right=right)
                    return True
                if not self.foreground() or self.client_bounds()[2:] != loot_size:
                    return False
                x, y, _, _ = self.client_bounds()
                pointer.position = x + point[0], y + point[1]
                if not self.foreground():
                    return False
                pointer.click(mouse.Button.left)
                return True

            def loot_drag(source, destination):
                with self.click_lock:
                    if stop.is_set():
                        return False
                    if background:
                        drag_client(loot_target, source, destination, loot_size)
                        return True
                    if not self.foreground() or self.client_bounds()[2:] != loot_size:
                        return False
                    x, y, _, _ = self.client_bounds()
                    pointer.position = x + source[0], y + source[1]
                    if not self.foreground():
                        return False
                    pointer.press(mouse.Button.left)
                    try:
                        if stop.wait(.06) or not self.foreground():
                            return False
                        middle = ((source[0] + destination[0]) // 2,
                                  (source[1] + destination[1]) // 2)
                        for px, py in (middle, destination):
                            pointer.position = x + px, y + py
                            if stop.wait(.05) or not self.foreground():
                                return False
                    finally:
                        pointer.release(mouse.Button.left)
                    return True

            watch_loot_bag(read, loot_drag, confirm, stop, config, self.click_lock,
                           lambda detail: self.commands.put(("bag_status", f"Pokébag: {detail}")))
        except Exception as error:
            result = f"Pokébag parada: {error}"
        finally:
            self.commands.put(("extra_done", "Pokébag", result))

    def test_loot(self):
        if self.worker or self.attack_worker or self.recording or self.extra_workers.keys() - {"Pokébag"}:
            raise ValueError("Pare os outros modos antes de testar o Auto Loot.")
        self.select()
        config = self.loot_configuration()
        background = self.background_route.get()
        if not background:
            self.focus()
        self.cancel.clear()
        self.status.set("Auto Loot: procurando um corpo calibrado.")
        self.worker = threading.Thread(target=self.replay, args=((),),
                                       kwargs={"background": background, "loot_config": config,
                                               "loot_test": True}, daemon=True)
        self.worker.start()

    def replay(self, actions, looping=False, test_number=None, background=False, modern_capture=False,
               pause_at_destination=False, lure_config=None, loot_config=None, *, loot_test=False, resume_when_still=False):
        keys = set()
        buttons = set()
        kb, pointer = keyboard.Controller(), mouse.Controller()
        def replay_key(vk, pressed):
            if background:
                send_key(self.target, vk, pressed)
            else:
                (kb.press if pressed else kb.release)(keyboard.KeyCode.from_vk(vk))

        direction_keys = {37: keyboard.Key.left, 38: keyboard.Key.up,
                          39: keyboard.Key.right, 40: keyboard.Key.down}

        transition_native = False

        def replay_transition_key(vk, pressed):
            if transition_native:
                key = direction_keys.get(vk) or keyboard.KeyCode.from_vk(vk)
                (kb.press if pressed else kb.release)(key)
            else:
                send_key(self.target, vk, pressed)

        transition_keys = {}
        last_action_sent = None
        total_destinations = sum(kind == "map" for kind, _, _ in actions)
        destination_number = 0
        skipped_destinations = 0
        status = f"Destino {test_number} alcançado." if test_number is not None else "Rota concluída."
        background_capture = lure_source = lure = None
        loot = None
        if loot_config is not None:
            (loot_target, loot_size), loot_options, loot_stop_vk, use_pokeball = loot_config
            loot_source = WindowMinimap(loot_target, (0, 0, *loot_size), loot_size, require_contrast=False)

            def loot_click(point, right):
                with self.click_lock:
                    if self.cancel.is_set():
                        return False
                    if background:
                        click_minimap(loot_target, *point, loot_size, right=right)
                    else:
                        if not self.foreground() or self.client_bounds()[2:] != loot_size:
                            return False
                        x, y, _, _ = self.client_bounds()
                        pointer.position = x+point[0], y+point[1]
                        if not self.foreground():
                            return False
                        pointer.click(mouse.Button.right if right else mouse.Button.left)
                    return True

            def read_loot():
                if not background and self.foreground():
                    try:
                        frame = self.capture()
                    except RuntimeError:
                        return None
                    return frame if frame.shape[::-1] == loot_size else None
                return loot_source.read() if background else None

            area, bodies, header, header_sample, *_ = loot_options
            history = self.loot_history
            next_scan = next_status = 0.0
            failed_bodies = LootHistory(area)
            skip_loot_leg = False

            def throw_pokeball(body, stop):
                if not use_pokeball or body is None:
                    return
                attempt = 0
                while not stop.is_set():
                    with self.click_lock:
                        if stop.is_set():
                            return
                        frame = read_loot()
                        if frame is None or loot_panel_open(frame, header, header_sample):
                            return
                        current = find_body(frame, area, bodies, near=body)
                        if current is None or time.monotonic() + .15 >= stop.deadline:
                            return
                        replay_key(113, True)  # F2
                        replay_key(113, False)
                        if stop.wait(.1) or not loot_click(current, False):
                            return
                        body = current
                    attempt += 1
                    self.commands.put(("progress", f"Auto Loot: tentativa {attempt} de Pokébola."))
                    if stop.wait(.45):
                        return

            def cancel_loot_walk(stop):
                if stop.is_set():
                    return False
                replay_key(loot_stop_vk, True)
                try:
                    stop.wait(.06)
                finally:
                    replay_key(loot_stop_vk, False)
                return not stop.wait(.24)

            def loot(moving):
                nonlocal skip_loot_leg
                try:
                    return loot_current_leg(moving)
                except Exception as error:
                    # Loot is optional. Reissue navigation even if loot stopped the character.
                    skip_loot_leg = True
                    if not self.cancel.is_set():
                        self.commands.put(("progress", f"Auto Loot: {error}. Retomando a Hunt."))
                    return True

            def loot_current_leg(moving):
                nonlocal next_scan, next_status, skip_loot_leg
                now = time.monotonic()
                if skip_loot_leg or now < next_scan or self.cancel.is_set():
                    return False
                next_scan = now + .25
                frame = read_loot()
                if frame is None:
                    if now >= next_status:
                        self.commands.put(("progress", "Auto Loot: imagem do jogo indisponível."))
                        next_status = now + 3
                    return False
                if loot_panel_open(frame, header, header_sample):
                    return False
                excluded = [*history.update(frame), *failed_bodies.update(frame)]
                body = find_body(frame, area, bodies, excluded)
                if body is None:
                    if now >= next_status:
                        self.commands.put(("progress", "Auto Loot: procurando corpos na área calibrada."))
                        next_status = now + 3
                    return False
                # Confirm the sensor before taking control away from navigation.
                if self.cancel.wait(.12):
                    return False
                frame = read_loot()
                if frame is None or loot_panel_open(frame, header, header_sample):
                    return False
                excluded = [*history.update(frame), *failed_bodies.update(frame)]
                if find_body(frame, area, bodies, excluded) is None:
                    return False

                self.commands.put(("progress", "Auto Loot: corpo confirmado. Hunt pausada."))
                deadline = time.monotonic() + 5
                stop = LootDeadline(self.cancel, deadline - .18)

                def timed_click(point, right):
                    return not stop.is_set() and loot_click(point, right)

                try:
                    if moving and not cancel_loot_walk(stop):
                        return True
                    while not stop.is_set():
                        frame = read_loot()
                        if frame is None:
                            break
                        if loot_panel_open(frame, header, header_sample):
                            skip_loot_leg = True
                            break
                        excluded = [*history.update(frame), *failed_bodies.update(frame)]
                        body = find_body(frame, area, bodies, excluded)
                        if body is None:
                            break
                        result = collect_loot(read_loot, timed_click, stop, loot_options, body)
                        if result == "loot recolhido":
                            history.remember(body)
                            throw_pokeball(body, stop)
                            self.commands.put(("progress", "Auto Loot: corpo recolhido. Procurando o próximo."))
                            continue
                        failed_bodies.remember(body)
                        if result == "o painel do corpo não abriu":
                            throw_pokeball(body, stop)
                        self.commands.put(("progress", f"Auto Loot: {result}. Procurando o próximo."))
                        if not cancel_loot_walk(stop):
                            break
                finally:
                    next_scan = time.monotonic() + .8
                    if not self.cancel.is_set():
                        if time.monotonic() < deadline:
                            frame = read_loot()
                            if time.monotonic() < deadline and loot_panel_open(frame, header, header_sample):
                                skip_loot_leg = True
                                loot_click(loot_options[-1], False)
                        if stop.is_set():
                            skip_loot_leg = True
                            self.commands.put(("progress", "Auto Loot: limite de 5 s. Seguindo a Hunt."))
                if not self.cancel.is_set():
                    self.commands.put(("progress", "Auto Loot: retomando o mesmo destino da Hunt."))
                return True

        try:
            if loot_test:
                frame = read_loot()
                if frame is None:
                    raise RuntimeError("Auto Loot: imagem do jogo indisponível.")
                if loot_panel_open(frame, header, header_sample):
                    raise RuntimeError("Auto Loot: feche a janela do corpo antes do teste.")
                body = find_body(frame, area, bodies, history.update(frame))
                if body is None:
                    raise RuntimeError("Auto Loot: nenhum corpo calibrado encontrado na área.")
                deadline = time.monotonic() + 5
                stop = LootDeadline(self.cancel, deadline - .18)

                def timed_test_click(point, right):
                    return not stop.is_set() and loot_click(point, right)

                self.commands.put(("progress", "Auto Loot: corpo encontrado. Tentando abrir."))
                result = collect_loot(read_loot, timed_test_click, stop, loot_options, body)
                if result == "o painel do corpo não abriu" and not stop.is_set():
                    frame = read_loot()
                    if loot_panel_open(frame, header, header_sample):
                        status = "Auto Loot: o corpo abriu após o tempo de espera."
                        return
                    body = find_body(frame, area, bodies, history.update(frame)) if frame is not None else None
                    if body is not None and timed_test_click(body, False):
                        self.commands.put(("progress", "Auto Loot: tentando se aproximar do corpo."))
                        if not stop.wait(1.5):
                            frame = read_loot()
                            body = find_body(frame, area, bodies, history.update(frame)) if frame is not None else None
                            if body is not None and not loot_panel_open(frame, header, header_sample):
                                result = collect_loot(read_loot, timed_test_click, stop, loot_options, body)
                if result == "loot recolhido":
                    history.remember(body)
                if result in ("loot recolhido", "o painel do corpo não abriu"):
                    throw_pokeball(body, stop)
                if stop.is_set() and not self.cancel.is_set():
                    if time.monotonic() < deadline:
                        frame = read_loot()
                        if time.monotonic() < deadline and loot_panel_open(frame, header, header_sample):
                            loot_click(loot_options[-1], False)
                    result = "limite de 5 s"
                status = f"Auto Loot: {result}."
                return
            if background and total_destinations:
                background_capture = WindowMinimap(
                    self.target, self.roi, self.map_client_size, modern=modern_capture
                )
            if lure_config is not None:
                target, size, roi, empty, row_height, limit, stop_vk = lure_config
                lure_source = WindowMinimap(target, roi, size, require_contrast=False)

                def stop_walk():
                    replay_key(stop_vk, True)
                    try:
                        self.cancel.wait(.06)
                    finally:
                        replay_key(stop_vk, False)

                lure = LureGate(BattleLure(empty, row_height, limit), lure_source.read, self.cancel, stop_walk,
                                lambda message: self.commands.put(("progress", message)),
                                disabled=self.lure_disabled)
            transition_executed = False
            for lap in repeat(actions) if looping else (actions,):
                if self.cancel.is_set():
                    break
                destination_number = 0
                unavailable_in_lap = 0
                arrived = False
                for action_index, (kind, arg, value) in enumerate(lap):
                    if self.cancel.is_set():
                        break
                    if kind == "map":
                        arrived = False
                        attached = action_index + 1 < len(lap) and lap[action_index + 1][0] == "transition"
                        destination_number += 1
                        progress = (f"Teste do destino {test_number}" if test_number is not None else
                                    f"Destino {destination_number} de {total_destinations}")
                        if transition_executed:
                            self.commands.put(("progress", f"Ação enviada. Aguardando reconhecer {progress.lower()}."))
                        else:
                            self.commands.put(("progress", progress))
                        try:
                            skip_loot_leg = False
                            self.navigate(arg, value, pointer, background_capture, lure,
                                          scan_for_visible=test_number is None and not transition_executed,
                                          retry_click=test_number is None, loot=loot,
                                          resume_when_still=resume_when_still,
                                          settle_for_action=attached,
                                          after_transition=transition_executed)
                        except DestinationNotVisible as error:
                            if attached:
                                raise RuntimeError(f"{progress}: ação aguardava confirmação de chegada. {error}") from error
                            if transition_executed:
                                raise RuntimeError(f"{progress}: ponto após a transição não localizado. {error}") from error
                            unavailable_in_lap += 1
                            self.commands.put(("progress", f"{progress}: {error} Procurando o próximo."))
                        except ArrivalDistanceError as error:
                            if test_number is not None or attached or transition_executed:
                                raise RuntimeError(f"{progress}: {error}") from error
                            skipped_destinations += 1
                            self.commands.put(("progress", f"{progress} pulado. {error}"))
                        except RuntimeError as error:
                            raise RuntimeError(f"{progress}: {error}") from error
                        else:
                            arrived = not self.cancel.is_set()
                            transition_executed = False
                            has_next = destination_number < total_destinations or looping
                            if pause_at_destination and test_number is None and has_next and not self.cancel.is_set():
                                self.commands.put(("progress", f"{progress} alcançado. Pausa de 4 s."))
                                if self.cancel.wait(4):
                                    break
                        continue
                    if kind == "transition":
                        if arrived:
                            self.commands.put(("progress", f"Executando ação do destino {destination_number}."))
                            if self.cancel.wait(.15):
                                break
                            transition_native = self.foreground()
                            for delay, event in value:
                                if self.cancel.wait(delay):
                                    break
                                if (transition_native or not background) and not self.foreground():
                                    raise RuntimeError("Ação do destino interrompida: o jogo perdeu o foco.")
                                if event[0] == "key":
                                    _, vk, pressed = event
                                    if not pressed and vk in transition_keys:
                                        remaining = .10 - (time.monotonic() - transition_keys[vk])
                                        if remaining > 0 and self.cancel.wait(remaining):
                                            break
                                    replay_transition_key(vk, pressed)
                                    if pressed:
                                        transition_keys[vk] = time.monotonic()
                                    else:
                                        transition_keys.pop(vk, None)
                                elif not event[3]:
                                    with self.click_lock:
                                        if self.cancel.is_set():
                                            break
                                        if not transition_native:
                                            click_minimap(self.target, *event[1], self.map_client_size,
                                                          right=event[2] == "right")
                                        else:
                                            x, y, width, height = self.client_bounds()
                                            if (width, height) != self.map_client_size or not self.foreground():
                                                raise RuntimeError("Janela alterada durante a ação do destino.")
                                            pointer.position = x + event[1][0], y + event[1][1]
                                            pointer.click(getattr(mouse.Button, event[2]))
                            if not self.cancel.is_set():
                                transition_executed = True
                                last_action_sent = destination_number
                                self.commands.put(("progress", f"Ação do destino {destination_number} enviada."))
                        continue
                    if self.cancel.wait(arg):
                        break
                    if not background and not self.foreground():
                        raise RuntimeError("Execução interrompida: a janela do jogo perdeu o foco.")
                    event, item, *data = value
                    if event == "key":
                        (pressed,) = data
                        replay_key(item, pressed)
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
                    replay_key(key, False)
                keys.clear()
                for button in buttons:
                    pointer.release(button)
                buttons.clear()
                if total_destinations and unavailable_in_lap == total_destinations:
                    message = "Nenhum destino da rota foi localizado a partir da posição atual."
                    if looping:
                        self.commands.put(("progress", message))
                        if self.cancel.wait(.5):
                            break
                    else:
                        status = message
            if skipped_destinations:
                status = f"Rota concluída. Destinos pulados por diferença de pixels: {skipped_destinations}."
            if last_action_sent is not None:
                status += f" Última ação enviada: destino {last_action_sent}."
        except Exception as exc:
            status = str(exc)
        finally:
            for source in (background_capture, lure_source):
                if source is not None:
                    try:
                        source.close()
                    except RuntimeError as error:
                        if status == "Rota concluída.":
                            status = f"Falha ao encerrar a captura: {error}"
            for key in transition_keys:
                replay_transition_key(key, False)
            for key in keys:
                replay_key(key, False)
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
                if command[0] == "hunt_hotkey":
                    _, window, generation = command
                    if (generation == self.mark_generation and self.handles.get(self.window.get()) == window
                            and win32gui.GetForegroundWindow() == window):
                        self.run_command(self.play)
                elif command[0] == "extra_done":
                    self.extra_workers.pop(command[1], None)
                    if command[1] == "Mira no Battle":
                        self.use_battle_aim.set(False)
                    if command[1] == "Pokébag":
                        self.use_bag_transfer.set(False)
                        self.bag_status.set(command[2])
                    else:
                        self.extra_status.set(command[2])
                    if not self.worker and not self.attack_worker and not self.extra_workers:
                        self.root.deiconify()
                elif command[0] == "bag_status":
                    self.bag_status.set(command[1])
                elif command[0] == "attack_done":
                    self.attack_worker = None
                    self.attack_status.set(command[1])
                    if not self.worker and not self.extra_workers:
                        self.root.deiconify()
                else:
                    if command[0] == "done":
                        self.worker = None
                        self.testing_destination = False
                        mark_next = self.mark_after_test
                        self.mark_after_test = False
                        if mark_next:
                            self.run_command(self.mark)
                            continue
                        if not self.attack_worker and not self.extra_workers:
                            self.root.deiconify()
                    self.status.set(command[1])
            else:
                self.run_command(getattr(self, command))
        self.root.after(40, self.poll)

    def stop(self):
        self.mark_after_test = False
        if self.recording:
            self.record()
        self.cancel.set()

    def close(self):
        self.mark_after_test = False
        self.cancel.set()
        self.attack_cancel.set()
        for stop in self.extra_stops.values():
            stop.set()
        if self.worker or self.attack_worker or self.extra_workers:
            self.root.after(80, self.close)
            return
        self.keyboard.stop()
        self.transition_mouse.stop()
        self.root.destroy()


if __name__ == "__main__":
    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    App(root)
    root.mainloop()
