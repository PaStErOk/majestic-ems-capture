"""Что программа делает в игре при отметке дежурства. Настраивается галочками в окне
«Дежурство», хранится в Logs/duty_options.json; по умолчанию — из config.json."""
import json
from pathlib import Path


def load(logs_dir: Path, cfg: dict) -> dict:
    options = {
        "send_chat": bool(cfg.get("duty_send_chat_message", False)),
        "open_phone": bool(cfg.get("duty_open_phone", True)),
    }
    try:
        saved = json.loads((logs_dir / "duty_options.json").read_text(encoding="utf-8-sig"))
        options.update({k: bool(v) for k, v in saved.items() if k in options})
    except Exception:
        pass
    return options


def save(logs_dir: Path, options: dict):
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "duty_options.json").write_text(json.dumps(options), encoding="utf-8")
