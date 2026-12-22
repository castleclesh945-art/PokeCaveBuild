"""Replay recorded attack keys independently of Hunt navigation."""


import cv2


def repeat_attacks(actions, stop, ready, send, release):
    held = set()
    try:
        while not stop.is_set():
            for _, delay, (_, vk, pressed) in actions:
                if stop.wait(delay):
                    return
                while not ready():
                    for key in held.copy():
                        release(key)
                        held.remove(key)
                    if stop.wait(.12):
                        return
                    # A release from before the focus change is no longer needed.
                if not pressed and vk not in held:
                    continue
                send(vk, pressed)
                if pressed:
                    held.add(vk)
                else:
                    held.discard(vk)
            if stop.wait(.10):
                return
    finally:
        for key in held:
            release(key)


class DefaultChatGate:
    def __init__(self, read, selected, unselected):
        self.read = read
        self.selected = selected
        self.unselected = unselected
        self.separation = cv2.absdiff(selected, unselected).mean()
        if self.separation < 2:
            raise ValueError("Marque a parte da aba Default que muda quando ela é selecionada.")

    def ready(self):
        frame = self.read()
        if frame is None or frame.shape != self.selected.shape:
            return False
        match = cv2.absdiff(frame, self.selected).mean()
        other = cv2.absdiff(frame, self.unselected).mean()
        return match <= self.separation * .35 and other - match >= self.separation * .35
