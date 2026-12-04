"""«Мой профиль»: личные данные, из которых заполняются отчёты, GOV и награды.

Хранится в config.local.json (в git не попадает): имя и статик — в gov_report.person, роли GOV —
в gov_report.pings, роли наград — в awards.roles, остальное — в разделе profile. Пока профиль ни
разу не сохраняли, значения берутся из того, что уже вводилось в окнах (Logs/*.json).
"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonio

MSK = timezone(timedelta(hours=3))
STORED = ("discord_id", "position", "rank", "joined", "promoted", "department", "report_roles")
ALL = ("name", "static") + STORED + ("gov_roles", "award_roles")
DATE_FORMATS = ("%d.%m.%Y %H:%M", "%d.%m.%Y")
_PLACEHOLDERS = {"Имя Фамилия", "00000"}
_MENTION = re.compile(r"<@[!&]?[^>]*>")


def ids(text) -> list:
    """ID Discord из любой записи: «123», «<@123>», «<@&123> <@&456>»."""
    return re.findall(r"\d{5,}", str(text or ""))


def _roles(value) -> str:
    if isinstance(value, (list, tuple)):
        value = " ".join(str(v) for v in value)
    return " ".join(ids(value))


def split_identity(text: str):
    """«Имя Фамилия | 12345» (можно с упоминанием впереди) -> (имя, статик)."""
    parts = [p.strip() for p in _MENTION.sub("", str(text or "")).split("|")]
    parts = [p for p in parts if p and p not in _PLACEHOLDERS]
    if len(parts) > 1 and parts[-1].isdigit():
        return " ".join(parts[:-1]), parts[-1]
    if len(parts) == 1 and parts[0].isdigit():
        return "", parts[0]
    return " ".join(parts), ""


def identity(data: dict) -> str:
    return " | ".join(x for x in (data.get("name", ""), data.get("static", "")) if x)


def person(data: dict) -> str:
    """Строка для GOV-отчёта: «<@ID> Имя Фамилия | статик»."""
    mention = f"<@{data['discord_id']}>" if data.get("discord_id") else ""
    return " ".join(x for x in (mention, identity(data)) if x)


def mentions(roles: str) -> str:
    return " ".join(f"<@&{role}>" for role in ids(roles))


def _read(path: Path) -> dict:
    try:
        data = jsonio.read_json(path)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load(cfg: dict, logs_dir: Path) -> dict:
    """Все поля профиля строками."""
    report = _read(logs_dir / "report_profile.json") or _read(logs_dir / "mem_report_profile.json")
    gov = _read(logs_dir / "gov_report_state.json")
    award = _read(logs_dir / "awards_state.json")
    gov_cfg = cfg.get("gov_report", {})
    stored = cfg.get("profile")
    saved = stored is not None
    person_text = str(gov_cfg.get("person", ""))
    name, static = split_identity(person_text)
    if not saved and not (name or static):
        name, static = split_identity(award.get("identity", ""))
    mention = re.search(r"<@!?(\d{5,})>", person_text)
    pings = " ".join(re.findall(r"<@&(\d+)>", str(gov_cfg.get("pings", ""))))
    data = {
        "name": name, "static": static,
        "discord_id": str(report.get("user_id") or gov.get("user_id") or (mention.group(1) if mention else "")),
        "position": str(award.get("position", "")),
        "rank": str(report.get("rank", "")),
        "joined": "", "promoted": "",
        "department": str(gov.get("department", "")),
        "report_roles": _roles(report.get("role_ids", "")),
        "gov_roles": _roles(pings if saved else gov.get("role_ids") or pings),
        "award_roles": _roles(cfg.get("awards", {}).get("roles", [])),
    }
    if saved:
        data.update({key: str(stored[key]) for key in STORED if key in stored})
    return data


def parse_moment(text: str):
    """Дата (и время) по МСК; пустая строка -> None; непонятная -> ValueError."""
    text = str(text or "").strip()
    if not text:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=MSK)
        except ValueError:
            continue
    raise ValueError("Дата: ДД.ММ.ГГГГ ЧЧ:ММ (МСК)")


def since(text: str, now=None):
    """Сколько прошло с даты: (полных дней, начало) или None, если даты нет или она в будущем."""
    try:
        start = parse_moment(text)
    except ValueError:
        return None
    passed = (now or datetime.now(MSK)) - start if start else None
    if passed is None or passed.total_seconds() < 0:
        return None
    return passed.days, start


def stazh(data: dict, now=None) -> str:
    """Выслуга «лет» в игре — это полные недели во фракции. Пусто, если дата вступления не задана."""
    passed = since(data.get("joined", ""), now)
    return "" if passed is None else str(passed[0] // 7)


def tenure_text(joined: str, now=None) -> str:
    if not str(joined).strip():
        return "Без даты вступления стаж вводится вручную в окнах."
    passed = since(joined, now)
    if passed is None:
        return "⚠️ Дата: ДД.ММ.ГГГГ ЧЧ:ММ (МСК), не позже сегодняшней"
    days, start = passed
    upcoming = start + timedelta(days=(days // 7 + 1) * 7)
    return (f"Стаж: {days // 7} (полных недель во фракции; дней: {days})\n"
            f"Следующий добавится {upcoming:%d.%m.%Y в %H:%M} МСК")


def rank_text(promoted: str, now=None) -> str:
    if not str(promoted).strip():
        return ""
    passed = since(promoted, now)
    if passed is None:
        return "⚠️ Дата: ДД.ММ.ГГГГ ЧЧ:ММ (МСК), не позже сегодняшней"
    return f"На текущем ранге дней: {passed[0]}"


def validate(data: dict, now=None) -> dict:
    """Приводит поля к виду для сохранения; ValueError с понятным текстом."""
    result = {key: str(data.get(key, "")).strip() for key in ALL}
    if "|" in result["name"]:
        raise ValueError("В имени не нужен знак «|» — статик пишется в своё поле")
    if result["static"] and not result["static"].isdigit():
        raise ValueError("Статик — только цифры")
    for key, label in (("discord_id", "Discord ID"), ("report_roles", "Роли для отчётов"),
                       ("gov_roles", "Роли для GOV"), ("award_roles", "Роли для наград")):
        found = ids(result[key])
        if result[key] and not found:
            raise ValueError(f"{label}: нужен ID — длинное число")
        result[key] = " ".join(found[:1] if key == "discord_id" else found)
    for key, label in (("joined", "Дата вступления"), ("promoted", "Дата повышения")):
        try:
            moment = parse_moment(result[key])
        except ValueError as e:
            raise ValueError(f"{label} — {e}")
        if moment and moment > (now or datetime.now(MSK)):
            raise ValueError(f"{label} ещё не наступила")
        result[key] = f"{moment:%d.%m.%Y %H:%M}" if moment else ""
    return result


def save(path: Path, cfg: dict, data: dict):
    """Записывает профиль в config.local.json (прочее в нём не трогает) и в загруженный cfg.
    Если файл есть, но не читается, — ошибка: перезаписывать его нельзя."""
    local = jsonio.read_json(path) if path.exists() else {}
    changes = {"gov_report": {"person": person(data), "pings": mentions(data.get("gov_roles", ""))},
               "awards": {"roles": ids(data.get("award_roles", ""))}}
    profile = {key: data.get(key, "") for key in STORED}

    def apply(target):
        target["profile"] = dict(profile)
        for section, values in changes.items():
            target[section] = {**target.get(section, {}), **values}

    apply(local)
    jsonio.write_json(path, local)
    apply(cfg)  # только после удачной записи, чтобы окна не расходились с файлом


def sync(path: Path, cfg: dict, logs_dir: Path, **changes) -> bool:
    """Изменения, сделанные прямо в окне отчёта, GOV или награды, переносит в профиль — иначе при
    следующем открытии подставились бы старые. Пока профиль не заводили, ничего не делает."""
    if cfg.get("profile") is None:
        return False
    current = load(cfg, logs_dir)
    updated = dict(current)
    updated.update({key: str(value).strip() for key, value in changes.items()})
    if updated == current:
        return False
    save(path, cfg, updated)
    return True
