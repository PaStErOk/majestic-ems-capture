"""Проверка и установка русского распознавания Windows (OCR). Без него программа сохраняет скрины,
но не понимает, что на них."""
import ctypes
from pathlib import Path

import jsonio

CAPABILITY = "Language.OCR~~~ru-RU~0.0.1.0"
COMMAND = f'Add-WindowsCapability -Online -Name "{CAPABILITY}"'
DECLINED_REPLY = "Ну, тогда сам рассортировывай 🙂"
# выполняется в отдельном окне PowerShell с правами администратора; внутри только одинарные кавычки
_SCRIPT = (
    "& {{ Write-Host 'Устанавливаю русский OCR, это может занять несколько минут...'; "
    "try {{ Add-WindowsCapability -Online -Name '{name}' -ErrorAction Stop; "
    "Write-Host 'Готово. Вернитесь в программу и нажмите «Проверить снова».' }} "
    "catch {{ Write-Host ('Не получилось: ' + $_.Exception.Message) }}; "
    "Read-Host 'Нажмите Enter, чтобы закрыть окно' }}"
)


def is_available(lang: str = "ru"):
    """True / False — стоит ли распознавание этого языка; None — проверить не получилось
    (тогда ничего не предлагаем). Проверка та же, что делает winocr перед распознаванием."""
    try:
        import winocr
        return bool(winocr.OcrEngine.is_language_supported(winocr.Language(lang)))
    except Exception:
        return None


def install_arguments() -> str:
    return f'-NoProfile -Command "{_SCRIPT.format(name=CAPABILITY)}"'


def start_install() -> bool:
    """Открывает установку; Windows сама спросит разрешение администратора. False — отказались
    или запустить не удалось."""
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", install_arguments(), None, 1)
    return int(result) > 32


def declined(logs_dir: Path) -> bool:
    try:
        return bool(jsonio.read_json(logs_dir / "ocr_prompt.json").get("declined"))
    except Exception:
        return False


def set_declined(logs_dir: Path, value: bool):
    try:
        jsonio.write_json(logs_dir / "ocr_prompt.json", {"declined": value})
    except Exception:
        pass
