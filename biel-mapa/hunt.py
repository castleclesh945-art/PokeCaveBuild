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
    transitions = {}
    destination_number = 0
    for kind, value, action in actions:
        if kind == "map":
            destination_number += 1
        elif kind == "transition":
            transitions[str(destination_number)] = action
        elif action[0] == "key" and type(action[1]) is int:
            key_events.append([destination_number, value, action[1], action[2]])
    if transitions:
        data["transitions"] = transitions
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
    transitions = data.get("transitions", {})
    if not isinstance(transitions, dict):
        raise ValueError("Ações de destino inválidas na Hunt.")
    for index, events in transitions.items():
        if index not in {str(number) for number in range(1, len(actions) + 1)} or not isinstance(events, list) or not events:
            raise ValueError("Ação sem destino válido na Hunt.")
        validated = []
        for entry in events:
            if not isinstance(entry, list) or len(entry) != 2:
                raise ValueError("Evento inválido na ação do destino.")
            delay, event = entry
            if (type(delay) not in (int, float) or not math.isfinite(delay) or delay < 0
                    or not isinstance(event, list) or not event or type(event[-1]) is not bool):
                raise ValueError("Evento inválido na ação do destino.")
            if event[0] == "key" and len(event) == 3 and type(event[1]) is int and 1 <= event[1] <= 254:
                validated.append((delay, tuple(event)))
            elif event[0] == "click" and len(event) == 4 and event[2] in ("left", "right"):
                px, py = integers(event[1], 2)
                if not (0 <= px < client_size[0] and 0 <= py < client_size[1]):
                    raise ValueError("Clique fora da janela na ação do destino.")
                validated.append((delay, ("click", (px, py), event[2], event[3])))
            else:
                raise ValueError("Evento inválido na ação do destino.")
        by_destination.setdefault(int(index), []).insert(0, ("transition", 0, tuple(validated)))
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


def save_combat(path, attacks, poke, loot=None):
    keys = [[delay, vk, pressed] for _, delay, (_, vk, pressed) in attacks]
    data = {"version": 1, "type": "biel-combat", "attacks": keys}
    if poke is not None:
        _, size, points = poke
        data["poke_bar"] = {"size": size, "points": points}
    if loot is not None:
        data["loot"] = loot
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
    poke = data.get("poke_bar")
    if poke is None:
        return attacks, None, data.get("loot")
    if not isinstance(poke, dict) or not isinstance(poke.get("points"), list):
        raise ValueError("Poké Bar inválida.")
    size = integers(poke.get("size"), 2)
    points = tuple(integers(point, 2) for point in poke["points"])
    if len(points) < 2 or any(not (0 <= x < size[0] and 0 <= y < size[1]) for x, y in points):
        raise ValueError("Pontos da Poké Bar inválidos.")
    return attacks, (size, points), data.get("loot")
