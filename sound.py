import threading
import winsound

_ENABLED = True


def configure(enabled: bool):
    global _ENABLED
    _ENABLED = enabled


def _beep_seq(pairs):
    """pairs: список (частота_Гц, длительность_мс), проигрывается по очереди."""
    if not _ENABLED:
        return

    def _run():
        try:
            for freq, dur in pairs:
                winsound.Beep(int(freq), int(dur))
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def play(name: str, sounds_cfg: dict):
    """Проигрывает сигнал по имени из конфига (список [freq, dur] или список пар для последовательности)."""
    spec = sounds_cfg.get(name)
    if not spec:
        return
    # либо одна пара [freq, dur], либо список пар [[freq, dur], [freq, dur], ...]
    if len(spec) == 2 and isinstance(spec[0], (int, float)):
        pairs = [tuple(spec)]
    else:
        pairs = [tuple(p) for p in spec]
    _beep_seq(pairs)
