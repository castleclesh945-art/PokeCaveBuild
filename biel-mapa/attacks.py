"""Replay recorded attack keys independently of Hunt navigation."""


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
