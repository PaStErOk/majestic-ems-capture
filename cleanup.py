"""Очистка данных: неделя, ранг, несортированные скрины. Удаление безвозвратное."""
import shutil
from pathlib import Path


def _delete_file(path: Path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _wipe_and_recreate(path: Path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def delete_week(root: Path, gov_screens_folder: str = "GOV скрины"):
    _delete_file(root / "Scripts" / "Sorting" / "sorting_log.txt")
    for name in ["duty_log_week.csv", "others_log_week.csv", "instructor_log_week.csv", "di_log_week.csv",
                 "mem_log_week.csv", "had_log_week.csv"]:
        _delete_file(root / "Logs" / name)
    _wipe_and_recreate(root / "Недельник")
    # скрины дежурств, разложенные для GOV-отчёта, относятся к той же неделе
    gov_dir = root / gov_screens_folder
    if gov_dir.exists():
        shutil.rmtree(gov_dir)


def delete_rank(root: Path):
    _delete_file(root / "Scripts" / "Sorting_Rank" / "sorting_log.txt")
    for name in ["duty_log.csv", "others_log.csv", "di_log.csv", "mem_log.csv"]:
        _delete_file(root / "Logs" / name)
    _wipe_and_recreate(root / "Повышение")


def delete_unsorting(root: Path):
    _wipe_and_recreate(root / "Не обработанные скрины")
