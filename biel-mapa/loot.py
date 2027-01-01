"""Collect visible loot during the Hunt using calibrated screen regions."""
import base64
import time

import cv2
import numpy as np


def crop(frame, rect):
    x, y, w, h = rect
    return frame[y:y+h, x:x+w]


def slots_in_row(rect, count):
    x, y, w, h = rect
    edges = [x + w * i // count for i in range(count + 1)]
    return [(left, y, right-left, h) for left, right in zip(edges, edges[1:])]


def find_body(frame, area, bodies, excluded=(), *, near=None):
    scene = crop(frame, area)
    matches = []
    for body in bodies:
        height, width = body.shape
        # Match the interior as well: the outer pixels often contain terrain.
        trim_x, trim_y = width // 5, height // 5
        interior = body[trim_y:height-trim_y, trim_x:width-trim_x]
        for sample, threshold in ((body, .81), (interior, .88)):
            if min(sample.shape) < 8 or sample.std() < 8:
                continue
            middle_x, middle_y = sample.shape[1] // 2, sample.shape[0] // 2
            scores = cv2.matchTemplate(scene, sample, cv2.TM_CCOEFF_NORMED)
            for point in excluded:
                x = point[0] - area[0] - middle_x
                y = point[1] - area[1] - middle_y
                scores[max(0, y-8):max(0, y+9), max(0, x-8):max(0, x+9)] = -1
            left = top = 0
            if near is not None:
                x = near[0] - area[0] - middle_x
                y = near[1] - area[1] - middle_y
                left, top = max(0, x-8), max(0, y-8)
                scores = scores[top:max(0, y+9), left:max(0, x+9)]
                if not scores.size:
                    continue
            _, confidence, _, (x, y) = cv2.minMaxLoc(scores)
            x, y = x+left, y+top
            if confidence >= threshold:
                matches.append((confidence, (area[0]+x+middle_x, area[1]+y+middle_y)))
    return max(matches)[1] if matches else None


class LootHistory:
    """Track emptied bodies across visible camera movement."""

    def __init__(self, area):
        self.area = area
        self.previous = None
        self.points = []

    def update(self, frame):
        scene = crop(frame, self.area).astype(np.float32)
        if self.points and self.previous is not None and not np.array_equal(scene, self.previous):
            (dx, dy), confidence = cv2.phaseCorrelate(self.previous, scene)
            if confidence >= .35 and abs(dx) < scene.shape[1]/2 and abs(dy) < scene.shape[0]/2:
                self.points = [(x+round(dx), y+round(dy)) for x, y in self.points]
            elif confidence < .12:
                self.points.clear()
        self.previous = scene
        sx, sy, width, height = self.area
        self.points = [(x, y) for x, y in self.points
                       if sx <= x < sx+width and sy <= y < sy+height]
        return self.points

    def remember(self, point):
        self.points.append(point)


def loot_panel_open(frame, header, sample):
    return frame is not None and cv2.matchTemplate(
        crop(frame, header), sample, cv2.TM_CCOEFF_NORMED
    )[0, 0] >= .85


class LootDeadline:
    def __init__(self, cancel, deadline):
        self.cancel = cancel
        self.deadline = deadline

    def is_set(self):
        return self.cancel.is_set() or time.monotonic() >= self.deadline

    def wait(self, seconds):
        remaining = self.deadline - time.monotonic()
        return remaining <= 0 or self.cancel.wait(min(seconds, remaining)) or self.is_set()


def loot_item_icon(frame, slot):
    image = crop(frame, slot)
    height, width = image.shape
    return image[1:max(2, height * 3 // 4), 1:width-1]


def marked_item_score(icon, sample):
    icon = cv2.resize(icon, sample.shape[::-1])
    full_score = float(cv2.matchTemplate(icon, sample, cv2.TM_CCOEFF_NORMED)[0, 0])
    if full_score >= .90:
        return full_score
    # Ignore slot edges and the lower strip where the stack count can overlap.
    if min(sample.shape) < 10:
        return full_score
    tolerance = 2
    template = sample[tolerance:-tolerance, tolerance:-tolerance]
    if template.std() < 8:
        return full_score
    scores = cv2.matchTemplate(icon, template, cv2.TM_CCOEFF_NORMED)
    return max(full_score, float(scores.max()) - .02)


def transfer_new_loot(before, after, read, drag, click, cancel, config):
    slots, bag_samples, dialog, dialog_sample, ok, *filter_config = config
    allowed = filter_config[0] if filter_config else ()
    button = filter_config[1] if len(filter_config) > 1 else None

    def bag(slot, frame):
        return any(cv2.matchTemplate(cv2.resize(crop(frame, slot), sample.shape[::-1]), sample,
                                     cv2.TM_CCOEFF_NORMED)[0, 0] >= .86 for sample in bag_samples)

    def changed(first, second, slot):
        return np.count_nonzero(cv2.absdiff(crop(first, slot), crop(second, slot)) >= 22) >= 4

    def confirm_visible(frame):
        def matches(rect, template):
            sample = crop(frame, rect)
            return (sample.shape == template.shape
                    and cv2.matchTemplate(sample, template, cv2.TM_CCOEFF_NORMED)[0, 0] >= .90)

        return matches(dialog, dialog_sample) and (button is None or matches(*button))

    def center(slot):
        x, y, w, h = slot
        return x + w // 2, y + h // 2

    if after is None:
        return "imagem indisponível antes do arraste"
    if confirm_visible(after):
        return "janela de quantidade já aberta. Feche-a no jogo antes da transferência"
    sources = [slot for slot in slots if changed(before, after, slot) and not bag(slot, after)]
    if allowed and sources:
        scores = []
        for slot in sources:
            icon = loot_item_icon(after, slot)
            scores.append((slot, max(marked_item_score(icon, sample) for sample in allowed)))
        sources = [slot for slot, score in scores if score >= .90]
        if not sources:
            slot, score = max(scores, key=lambda entry: entry[1])
            return (f"item fora da lista marcada. Slot {slots.index(slot) + 1}, "
                    f"semelhança {max(0, score):.0%}, mínimo 90%")
    if len(sources) != 1:
        return f"{len(sources)} slots de origem identificados. Era esperado um único slot"
    source = sources[0]
    tried = set()
    frame = after
    while not cancel.is_set() and frame is not None:
        if time.monotonic() + 1.2 >= cancel.deadline:
            return "tempo insuficiente para arrastar e confirmar"
        destination = next((slot for slot in slots if slot != source and slot not in tried and bag(slot, frame)), None)
        if destination is None:
            return "as bags detectadas não receberam o item" if tried else "nenhuma bag cadastrada reconhecida na grade"
        tried.add(destination)
        if not drag(center(source), center(destination)):
            return "arraste interrompido"
        confirmed = False
        for _ in range(8):
            if cancel.wait(.12):
                return "transferência interrompida"
            frame = read()
            if frame is None:
                return "imagem indisponível após o arraste"
            if confirm_visible(frame):
                if not confirmed:
                    if not click(ok, False):
                        return "confirmação de quantidade interrompida"
                    confirmed = True
                continue
            if changed(after, frame, source):
                return "transferência detectada"
            if confirmed:
                break
        if confirm_visible(frame):
            return "não foi possível confirmar o OK da quantidade"
    return "transferência interrompida"


def watch_loot_bag(read, drag, click, stop, config, click_lock, notify):
    previous = None
    missing = False
    slots = config[0]
    while not stop.is_set():
        frame = read()
        if frame is None and not missing:
            missing = True
            notify("imagem indisponível. Deixe o jogo visível.")
        elif frame is not None and missing:
            missing = False
            notify("imagem recuperada. Aguardando novos itens.")
        if frame is not None and previous is not None and any(
            not np.array_equal(crop(frame, slot), crop(previous, slot)) for slot in slots
        ):
            with click_lock:
                if stop.is_set():
                    return
                current = read()
                if current is not None:
                    deadline = LootDeadline(stop, time.monotonic() + 5)
                    detail = transfer_new_loot(previous, current, read, drag, click, deadline, config)
                    notify(f"{detail}.")
                frame = read()
        previous = frame
        stop.wait(.15)


def collect_loot(read, click, cancel, config, body):
    _, _, header, header_sample, slots, empty_slot, close = config
    first = slots[0]
    x, y, w, h = first
    point = x+w//2, y+h//2

    def panel_open(frame):
        return loot_panel_open(frame, header, header_sample)

    if cancel.is_set() or not click(body, True):
        return "clique cancelado"
    for _ in range(12):
        if cancel.wait(.1):
            return "coleta cancelada"
        frame = read()
        if panel_open(frame):
            break
    else:
        return "o painel do corpo não abriu"

    empty_reads = 0
    result = "tempo limite de coleta"
    for _ in range(60):
        if not panel_open(frame):
            result = "painel indisponível"
            if frame is not None:
                return result
        else:
            slot = cv2.resize(crop(frame, first), empty_slot.shape[::-1])
            if np.mean(cv2.absdiff(slot, empty_slot) >= 28) < .12:
                empty_reads += 1
                if empty_reads >= 2:
                    result = "loot recolhido"
                    break
            else:
                empty_reads = 0
                if not click(point, True):
                    return "coleta cancelada"
        if cancel.wait(.16):
            return "coleta cancelada"
        frame = read()
    if panel_open(frame) and click(close, False):
        for _ in range(6):
            if cancel.wait(.1):
                break
            frame = read()
            if frame is not None and not panel_open(frame):
                break
    return result


def encode_loot(area, bodies, panel, size, stop_key):
    header, header_sample, slots, empty_slot, close = panel

    def encode(image):
        return [*image.shape, base64.b64encode(image.tobytes()).decode("ascii")]

    return {"size": size, "area": area, "bodies": [encode(body) for body in bodies],
            "header": header, "header_sample": encode(header_sample), "slots": slots,
            "empty_slot": encode(empty_slot), "close": close, "stop_key": stop_key}


def decode_loot(data, size):
    from hunt import integers

    def rect(value):
        x, y, w, h = integers(value, 4)
        if min(x, y) < 0 or min(w, h) < 8 or x+w > size[0] or y+h > size[1]:
            raise ValueError("Área inválida no perfil do Auto Loot.")
        return x, y, w, h

    def image(value, bounds):
        if not isinstance(value, list) or len(value) != 3 or not isinstance(value[2], str):
            raise ValueError("Imagem inválida no perfil do Auto Loot.")
        h, w = integers(value[:2], 2)
        if not (8 <= w <= bounds[0] and 8 <= h <= bounds[1]):
            raise ValueError("Tamanho de imagem inválido no perfil do Auto Loot.")
        pixels = base64.b64decode(value[2], validate=True)
        if len(pixels) != h*w:
            raise ValueError("Imagem incompleta no perfil do Auto Loot.")
        return np.frombuffer(pixels, dtype=np.uint8).reshape(h, w)

    if not isinstance(data, dict) or integers(data.get("size"), 2) != size:
        raise ValueError("Use o mesmo tamanho da janela em que calibrou o Auto Loot.")
    area, header = rect(data.get("area")), rect(data.get("header"))
    raw_bodies, raw_slots = data.get("bodies"), data.get("slots")
    if not isinstance(raw_bodies, list) or not raw_bodies or not isinstance(raw_slots, list) or not raw_slots:
        raise ValueError("O perfil do Auto Loot está incompleto.")
    bodies = tuple(image(body, area[2:]) for body in raw_bodies)
    slots = [rect(slot) for slot in raw_slots]
    header_sample = image(data.get("header_sample"), header[2:])
    empty_slot = image(data.get("empty_slot"), slots[-1][2:])
    close = integers(data.get("close"), 2)
    key = data.get("stop_key")
    if (header_sample.shape[::-1] != header[2:] or empty_slot.shape[::-1] != slots[-1][2:]
            or not (0 <= close[0] < size[0] and 0 <= close[1] < size[1])
            or key not in ("←", "↑", "→", "↓", "Esc")):
        raise ValueError("Calibração inválida no perfil do Auto Loot.")
    return area, bodies, (header, header_sample, slots, empty_slot, close), key
