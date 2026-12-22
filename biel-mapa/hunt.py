"""Persist ordered map destinations and their visual landmarks."""
import base64
import json
import math
import os
from tempfile import NamedTemporaryFile

import numpy as np


def save_hunt(path, roi, marker, client_size, actions, marker_image=None):
    destinations = [
        {"point": point, "patches": [
            [x, y, *patch.shape, base64.b64encode(patch.tobytes()).decode("ascii")]
            for x, y, patch in patches
        ]}
        for kind, patches, point in actions if kind == "map"
    ]
    if not destinations:
        raise ValueError("Marque pelo menos um destino antes de salvar.")
    data = {"version": 1, "roi": roi, "marker": marker,
            "client_size": client_size, "destinations": destinations}
    key_events = []
    destination_number = 0
    for kind, value, action in actions:
        if kind == "map":
            destination_number += 1
        elif action[0] == "key" and type(action[1]) is int:
            key_events.append([destination_number, value, action[1], action[2]])
    if key_events:
        data["keys"] = key_events
    if marker_image is not None:
        data["marker_image"] = base64.b64encode(marker_image.tobytes()).decode("ascii")
    write_json(path, data)
    return len(destinations)


def write_json(path, data):
    temp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                              suffix=".tmp", delete=False)
    try:
        with temp:
            json.dump(data, temp, separators=(",", ":"))
        os.replace(temp.name, path)
    finally:
        if os.path.exists(temp.name):
            os.unlink(temp.name)


def integers(value, count):
    if not isinstance(value, list) or len(value) != count or any(type(x) is not int for x in value):
        raise ValueError("Coordenadas inválidas na Hunt.")
    return tuple(value)


def load_hunt(path, *, include_marker=False):
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Formato de Hunt incompatível.")
    roi = integers(data.get("roi"), 4)
    marker = integers(data.get("marker"), 2)
    client_size = integers(data.get("client_size"), 2)
    x, y, width, height = roi
    if (min(x, y) < 0 or min(width, height) < 56 or x+width > client_size[0] or
            y+height > client_size[1] or not (4 <= marker[0] < width-4 and 4 <= marker[1] < height-4)):
        raise ValueError("Área do minimapa inválida na Hunt.")

    destinations = data.get("destinations")
    if not isinstance(destinations, list) or not destinations:
        raise ValueError("A Hunt precisa ter ao menos um destino.")
    actions = []
    for destination in destinations:
        if not isinstance(destination, dict):
            raise ValueError("Destino inválido na Hunt.")
        point = integers(destination.get("point"), 2)
        if not (0 <= point[0] < width and 0 <= point[1] < height):
            raise ValueError("Destino fora da área do minimapa.")
        entries = destination.get("patches")
        if not isinstance(entries, list) or len(entries) < 2:
            raise ValueError("Destino sem referências visuais suficientes.")
        patches = []
        for entry in entries:
            if not isinstance(entry, list) or len(entry) != 5 or not isinstance(entry[4], str):
                raise ValueError("Referência visual inválida na Hunt.")
            px, py, h, w = integers(entry[:4], 4)
            if min(px, py) < 0 or not (11 <= w <= 31 and 11 <= h <= 31) or px+w > width or py+h > height:
                raise ValueError("Referência visual fora da área do minimapa.")
            pixels = base64.b64decode(entry[4], validate=True)
            if len(pixels) != h*w:
                raise ValueError("Tamanho inválido de referência visual.")
            patches.append((px, py, np.frombuffer(pixels, dtype=np.uint8).reshape(h, w)))
        actions.append(("map", patches, point))
    key_events = data.get("keys", [])
    if not isinstance(key_events, list):
        raise ValueError("Teclas gravadas inválidas na Hunt.")
    by_destination = {}
    for event in key_events:
        if not isinstance(event, list) or len(event) != 4:
            raise ValueError("Tecla gravada inválida na Hunt.")
        index, delay, vk, pressed = event
        if (type(index) is not int or not 0 <= index <= len(actions) or
                type(delay) not in (float, int) or not math.isfinite(delay) or delay < 0 or
                type(vk) is not int or not 1 <= vk <= 254 or type(pressed) is not bool):
            raise ValueError("Tecla gravada inválida na Hunt.")
        by_destination.setdefault(index, []).append(("input", delay, ("key", vk, pressed)))
    if by_destination:
        mixed = list(by_destination.get(0, []))
        for index, action in enumerate(actions, 1):
            mixed.append(action)
            mixed.extend(by_destination.get(index, []))
        actions = mixed
    route = (roi, marker, client_size, actions)
    if not include_marker:
        return route
    marker_image = None
    if "marker_image" in data:
        pixels = base64.b64decode(data["marker_image"], validate=True)
        if len(pixels) != 81:
            raise ValueError("Imagem da cruz inválida na Hunt.")
        marker_image = np.frombuffer(pixels, dtype=np.uint8).reshape(9, 9)
        if marker_image.std() < 12:
            raise ValueError("Imagem da cruz sem contraste na Hunt.")
    return (*route, marker_image)


def save_combat(path, attacks, poke, loot=None, *, attack_bar=None, battle=None):
    keys = [[delay, vk, pressed] for _, delay, (_, vk, pressed) in attacks]
    data = {"version": 1, "type": "biel-combat", "attacks": keys}
    if poke is not None:
        _, size, points = poke
        data["poke_bar"] = {"size": size, "points": points}
    if loot is not None:
        data["loot"] = loot
    if attack_bar is not None:
        data["attack_bar"] = attack_bar
    if battle is not None:
        size, roi, point, empty, enabled, reference = battle
        data["battle"] = {"size": size, "roi": roi, "point": point,
                          "empty": base64.b64encode(empty.tobytes()).decode("ascii"),
                          "enabled": enabled}
        if reference is not None:
            marker_roi, marker = reference
            data["battle"]["aim"] = {"roi": marker_roi, "pixels": base64.b64encode(marker.tobytes()).decode("ascii")}
    write_json(path, data)


def load_combat(path):
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict) or data.get("type") != "biel-combat" or data.get("version") != 1:
        raise ValueError("Arquivo de combate incompatível.")
    keys = data.get("attacks", [])
    if not isinstance(keys, list):
        raise ValueError("Ataques gravados inválidos.")
    attacks = []
    for key in keys:
        if not isinstance(key, list) or len(key) != 3:
            raise ValueError("Ataque gravado inválido.")
        delay, vk, pressed = key
        if (type(delay) not in (int, float) or not 0 <= delay <= 86400
                or type(vk) is not int or not 1 <= vk <= 254 or type(pressed) is not bool):
            raise ValueError("Ataque gravado inválido.")
        attacks.append(("input", delay, ("key", vk, pressed)))
    def read_points(value, minimum, label):
        if not isinstance(value, dict) or not isinstance(value.get("points"), list):
            raise ValueError(f"{label}: calibração inválida.")
        size = integers(value.get("size"), 2)
        points = tuple(integers(point, 2) for point in value["points"])
        if len(points) < minimum or any(not (0 <= x < size[0] and 0 <= y < size[1]) for x, y in points):
            raise ValueError(f"{label}: pontos inválidos.")
        return size, points

    poke = data.get("poke_bar")
    bar = data.get("attack_bar")
    if bar is not None:
        size, points = read_points(bar, 1, "Barra de ataques")
        interval = bar.get("interval_ms")
        if type(interval) is not int or not 100 <= interval <= 5000:
            raise ValueError("Intervalo inválido na barra de ataques.")
        bar = size, points, interval, bar.get("enabled") is True
    battle = data.get("battle")
    if battle is not None:
        if not isinstance(battle, dict) or not isinstance(battle.get("empty"), str):
            raise ValueError("Calibração do Battle inválida.")
        size = integers(battle.get("size"), 2)
        x, y, w, h = integers(battle.get("roi"), 4)
        px, py = integers(battle.get("point"), 2)
        if not (0 <= x <= px < x+w <= size[0] and 0 <= y <= py < y+h <= size[1]
                and min(w, h) >= 8):
            raise ValueError("Área da primeira linha do Battle inválida.")
        pixels = base64.b64decode(battle["empty"], validate=True)
        if len(pixels) != w*h:
            raise ValueError("Imagem da primeira linha do Battle inválida.")
        reference = None
        aim = battle.get("aim")
        if aim is not None:
            if not isinstance(aim, dict) or not isinstance(aim.get("pixels"), str):
                raise ValueError("Marca de alvo inválida.")
            mx, my, mw, mh = integers(aim.get("roi"), 4)
            marker = base64.b64decode(aim["pixels"], validate=True)
            if (min(mx, my) < 0 or min(mw, mh) < 2 or mx+mw > w or my+mh > h
                    or len(marker) != mw*mh):
                raise ValueError("Marca de alvo fora da primeira linha.")
            reference = (mx, my, mw, mh), np.frombuffer(marker, dtype=np.uint8).reshape(mh, mw)
        battle = (size, (x, y, w, h), (px, py), np.frombuffer(pixels, dtype=np.uint8).reshape(h, w),
                  battle.get("enabled") is True, reference)
    return attacks, None if poke is None else read_points(poke, 2, "Poké Bar"), data.get("loot"), bar, battle
