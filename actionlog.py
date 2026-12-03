import csv
import threading
from pathlib import Path

import event_logger

HEADER = ["Дата и время (МСК)", "Действие", "Статус", "Детали"]
_lock = threading.Lock()


def log_action(logs_dir: Path, action: str, status: str = "ok", details: str = ""):
    """Журнал выполненных действий (сортировка, удаления, отчёты, правка цен, разбор скринов,
    дежурство). Сбой записи журнала никогда не должен ломать само действие."""
    try:
        with _lock:
            logs_dir.mkdir(parents=True, exist_ok=True)
            path = logs_dir / "actions_log.csv"
            is_new = not path.exists()
            with open(path, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, delimiter=";")
                if is_new:
                    writer.writerow(HEADER)
                writer.writerow([
                    event_logger.now_msk_str(), action, status,
                    str(details).replace("\n", " ").replace(";", ","),
                ])
    except Exception:
        pass
