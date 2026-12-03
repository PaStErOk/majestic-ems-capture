# Majestic Capture

Помощник для отчётов EMS на Majestic RP: скрины по горячим клавишам, распознавание через
Windows OCR, учёт дежурств и событий, сортировка и расчёт баллов.

## Запуск
1. `pip install -r requirements.txt` (Windows, нужен установленный русский язык OCR).
2. Запустить `run.bat`.

Клавиши (цифровой блок, меняются в `config.json`): Num 0 — скрин, Num 1 — дежурство,
Num 2 — планшет, Num 3 — режим, Num 9 — оверлей.

## Настройки
- `config.json` — клавиши, оверлей, зоны OCR, защита от повторов (`capture_debounce_sec`,
  `duplicate_window_sec`).
- `Scripts/Reporter/data/prices.json`, `gov_prices.json` — баллы и ставки.
- `Scripts/Sorting*/mapping.csv` — категории; `config.json` рядом, ключ `extra_folders` —
  папки без баллов, которые тоже нужно копировать.

## Отделы
«Меню → Настройки»: галочка MEM добавляет режим «Мероприятия». В нём скрины без распознавания и
bodycam сохраняются в папку «Мероприятия», сортируются, но баллов не дают.

## Отчёты
- `report_data.py` — общее: логи, скрины, баллы.
- `report_week.py`, `report_rank.py`, `gov_report.py` — сами отчёты; `reports.py` — шапка и сохранение.
- Правила дежурств: `duty_rules.py` (неделя и ранг), `gov_report.py` (GOV).

## Планы
См. `TODO.md`.

## Git
В репозитории только код и настройки; скрины, логи и отчёты перечислены в `.gitignore`.
