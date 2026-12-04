"""Защита от дублей хоткеев. Одно физическое нажатие может дойти двумя путями: через опрос
GetAsyncKeyState и через хук клавиатуры (с запозданием). Опрос видит цифровой блок только при
включённом NumLock и без Shift, хук — всегда, но под нагрузкой опаздывает или «глохнет»."""
import threading
import time


class PressGuard:
    POLL_GAP = 0.1  # опрос не срабатывает чаще, чем раз в 0.1 с после любого срабатывания клавиши
    ECHO_TTL = 3.0  # столько ждём запоздавшее событие хука о нажатии, уже обработанном опросом
    REPEAT_GAP = 1.5  # автоповтор ОС идёт чаще; тишина дольше — «отпустили» потерялось

    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._down = {}        # клавиша -> зажата ли (по нашему учёту)
        self._last_press = {}  # клавиша -> время обработанного нажатия
        self._last_fire = {}   # клавиша -> когда сработал обработчик
        self._poll_saw = {}    # клавиша -> опрос видел это удержание
        self._echoes = {}      # клавиша -> времена нажатий опроса, чей хук ещё не пришёл
        self._echo_hold = {}   # клавиша -> идёт «эхо» удержания от хука
        self._hook_seen = {}   # клавиша -> время последнего нажатия/автоповтора от хука

    def is_down(self, key):
        return bool(self._down.get(key))

    def claim(self, key, press_time, from_poll=False):
        """True — нажатие новое и обработчик нужно вызвать (ровно один раз)."""
        with self._lock:
            if self._down.get(key):
                return False
            if press_time <= self._last_press.get(key, 0):
                return False  # это нажатие уже обработал другой путь
            if from_poll and self._clock() - self._last_fire.get(key, 0) < self.POLL_GAP:
                return False
            self._take(key, press_time)
            self._poll_saw[key] = from_poll
            if from_poll:
                self._echoes.setdefault(key, []).append(self._clock())
            return True

    def _take(self, key, press_time):
        self._down[key] = True
        self._last_press[key] = press_time
        self._last_fire[key] = self._clock()

    def hook_down(self, key, event_time):
        """Нажатие или автоповтор от хука. True — вызвать обработчик. event_time библиотеки —
        время вызова хука, поэтому запоздавший хук по нему не отличить: нажатия, уже
        обработанные опросом, гасим по одному «эху» на каждое."""
        with self._lock:
            now = self._clock()
            repeat = now - self._hook_seen.get(key, float("-inf")) < self.REPEAT_GAP
            self._hook_seen[key] = now
            if self._echo_hold.get(key) and repeat:
                return False
            waiting = [t for t in self._echoes.get(key, []) if now - t < self.ECHO_TTL]
            if waiting:
                self._echoes[key] = waiting[1:]
                self._echo_hold[key] = True
                return False
            self._echoes[key] = []
            self._echo_hold[key] = False
            # зажатую клавишу, которую видит опрос, запоздавший хук повторно не нажимает,
            # даже если между его событиями прошло больше REPEAT_GAP
            if self._down.get(key) and (repeat or self._poll_saw.get(key)):
                return False
            self._take(key, event_time)
            self._poll_saw[key] = False
            return True

    def seen_by_poll(self, key):
        """Опрос видит клавишу зажатой."""
        with self._lock:
            if self._down.get(key):
                self._poll_saw[key] = True

    def release(self, key, event_time):
        """Отпускание, пришедшее от хука: учитываем, только если оно позже обработанного нажатия
        (запоздавшее «отпустили» от предыдущего тапа не должно сбрасывать новое нажатие)."""
        with self._lock:
            self._hook_seen.pop(key, None)
            if self._echo_hold.pop(key, False):
                return  # «отпустили» от уже обработанного опросом нажатия
            if event_time > self._last_press.get(key, 0):
                self._down[key] = False

    def release_seen_by_poll(self, key):
        """Опрос видит, что клавиша отпущена. Верим этому, только если опрос видел и само
        удержание: при выключенном NumLock или с Shift он клавиш цифрового блока не видит."""
        with self._lock:
            if self._poll_saw.get(key):
                self._down[key] = False
