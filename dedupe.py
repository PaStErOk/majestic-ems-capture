"""Защита от двойных скринов.

1. Debounce: повторное нажатие той же клавиши в пределах секунды игнорируется.
2. DuplicateGuard: если в плашке те же ID игроков, что уже засчитаны за это действие
   недавно, скрин не идёт в категорию повторно, а уходит в «на проверку» (не теряется).
"""
import re
import threading
import time

# справки: одному игроку за несколько секунд законно выдают две разные (физ. и псих.
# здоровье), поэтому окно у них короткое
DEFAULT_WINDOWS = {"таблетка": 60, "вакцина": 60, "оказание": 30, "отмена": 30, "справка": 3}

# ID после «#» (OCR читает его и как «*», и как апостроф); суммы после «$» не берём
_ID = re.compile(r"[#*'№]\s?([0-9OОБЗ]{4,7})(?!\w)")
_FIX = str.maketrans({"O": "0", "О": "0", "Б": "6", "З": "3"})


def extract_ids(text: str) -> set:
    return {raw.translate(_FIX) for raw in _ID.findall(text or "")}


class Debounce:
    def __init__(self, interval: float = 1.0, clock=time.monotonic):
        self.interval = interval
        self._clock = clock
        self._last = {}
        self._lock = threading.Lock()

    def allow(self, key) -> bool:
        with self._lock:
            now = self._clock()
            if key in self._last and now - self._last[key] < self.interval:
                return False
            self._last[key] = now
            return True


class DuplicateGuard:
    def __init__(self, windows=None, clock=time.monotonic):
        self.windows = dict(DEFAULT_WINDOWS)
        self.windows.update(windows or {})
        self._clock = clock
        self._seen = {}  # (действие, ID) -> когда засчитан

    def is_duplicate(self, action: str, text: str) -> bool:
        """True — все ID из плашки уже засчитаны недавно. Иначе запоминает новые ID.
        Скрин без читаемых ID дубликатом не считается."""
        ids = extract_ids(text)
        window = self.windows.get(action, 0)
        if not ids or window <= 0:
            return False
        now = self._clock()
        fresh = [i for i in ids if now - self._seen.get((action, i), float("-inf")) >= window]
        for i in fresh:
            self._seen[(action, i)] = now
        return not fresh
