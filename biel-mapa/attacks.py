"""Replay recorded attack keys independently of Hunt navigation."""


def parse_attack_keys(text):
    keys = []
    for key in text.upper().replace(",", " ").split():
        if len(key) == 1 and key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
            keys.append(ord(key))
        elif key in ("F1", "F2", "F3", "F4", "F5", "F11", "F12"):
            keys.append(111 + int(key[1:]))
        else:
            raise ValueError(f"Tecla inválida ou reservada: {key}. Use letras, números, F1–F5, F11 ou F12.")
    return tuple(keys)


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
