"""Правила засчитывания дежурств (недельный отчёт и отчёт на ранг).

* дежурство короче 30 минут не засчитывается;
* дальше время идёт получасовками: неполная получасовка засчитывается, только если
  отстояно БОЛЬШЕ 20 минут (1:49 и 1:50 -> 1:30, 1:51 -> 2:00);
* если дежурство захватывает и день, и ночь, сначала округляется общее время, а потом
  получасовки делятся между днём и ночью (спорные уходят туда, где остаток больше).

GOV-отчёт считается по своим правилам (gov_report.py) и этот модуль не использует.
"""
from datetime import timedelta

STEP_MIN = 30        # шаг засчитывания (и минимальная длина дежурства)
ROUND_UP_OVER = 20   # остаток больше стольких минут даёт ещё одну получасовку


def rounded_minutes(minutes: int) -> int:
    if minutes < STEP_MIN:
        return 0
    steps, rest = divmod(minutes, STEP_MIN)
    return (steps + (1 if rest > ROUND_UP_OVER else 0)) * STEP_MIN


def is_day(moment) -> bool:
    """День: Пн–Пт 10:00–20:00, Сб–Вс 12:00–20:00 (МСК)."""
    start_hour = 12 if moment.weekday() >= 5 else 10
    return start_hour <= moment.hour < 20


def split_duty_by_shifts(end_time, duration_str):
    """end_time — когда дежурство закончено, duration_str — «ЧЧ:ММ» отстоянного."""
    h, m = map(int, duration_str.split(":"))
    total = h * 60 + m
    start = end_time - timedelta(minutes=total)
    day = sum(1 for i in range(total) if is_day(start + timedelta(minutes=i)))
    parts = [day, total - day]

    steps = [p // STEP_MIN for p in parts]
    extra = rounded_minutes(total) // STEP_MIN - sum(steps)
    by_rest = sorted((0, 1), key=lambda i: parts[i] % STEP_MIN, reverse=True)
    for i in by_rest[:max(extra, 0)]:
        steps[i] += 1
    if total < STEP_MIN:
        steps = [0, 0]
    return {"day_hours": steps[0] * STEP_MIN / 60, "night_hours": steps[1] * STEP_MIN / 60}
