"""Защита от дублей хоткеев. Одно физическое нажатие клавиши может дойти до программы двумя
путями: через хук клавиатуры (с запозданием — хук доставляет события через очередь, и под
нагрузкой они приходят с задержкой) и через опрос GetAsyncKeyState. Состояния «клавиша зажата»
для защиты недостаточно: быстрый тап успевает отпуститься до прихода запоздавшего хука, и тот
срабатывает второй раз. Поэтому запоминаем время уже обработанного нажатия и сравниваем его
с временем самого события (event.time у хука — момент реального нажатия, а не доставки)."""
import threading
import time


class PressGuard:
    POLL_GAP = 0.1  # опрос не срабатывает чаще, чем раз в 0.1 с после любого срабатывания клавиши

    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._down = {}        # клавиша -> зажата ли (по нашему учёту)
        self._last_press = {}  # клавиша -> время обработанного нажатия
        self._last_fire = {}   # клавиша -> когда сработал обработчик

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
            self._down[key] = True
            self._last_press[key] = press_time
            self._last_fire[key] = self._clock()
            return True

    def release(self, key, event_time):
        """Отпускание, пришедшее от хука: учитываем, только если оно позже обработанного нажатия
        (запоздавшее «отпустили» от предыдущего тапа не должно сбрасывать новое нажатие)."""
        with self._lock:
            if event_time > self._last_press.get(key, 0):
                self._down[key] = False

    def release_seen_by_poll(self, key):
        """Опрос видит, что клавиша реально отпущена."""
        with self._lock:
            self._down[key] = False
