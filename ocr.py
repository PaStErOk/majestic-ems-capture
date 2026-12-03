import winocr
from PIL import Image, ImageOps


def _line_bbox(line):
    words = line["words"]
    x0 = min(w["bounding_rect"]["x"] for w in words)
    y0 = min(w["bounding_rect"]["y"] for w in words)
    x1 = max(w["bounding_rect"]["x"] + w["bounding_rect"]["width"] for w in words)
    y1 = max(w["bounding_rect"]["y"] + w["bounding_rect"]["height"] for w in words)
    return x0, y0, x1, y1


def _in_box(cx, cy, w, h, box_ratio):
    x0, y0, x1, y1 = box_ratio
    return (x0 * w) <= cx <= (x1 * w) and (y0 * h) <= cy <= (y1 * h)


def recognize_full(image: Image.Image, lang: str = "ru"):
    """Один сырой вызов OCR на весь кадр (текст + координаты строк). Даёт возможность
    достать из одного результата и текст для классификации, и проверку bodycam, не гоняя
    OCR по кадру дважды."""
    return winocr.recognize_pil_sync(image, lang=lang)


def text_from_result(result, image_size, exclude_boxes=None, include_box=None) -> str:
    """Собирает текст кадра из уже готового результата OCR.
    include_box — относительная зона (x0,y0,x1,y1): берём ТОЛЬКО строки из неё (зона плашек
    статуса снизу по центру — чат и HUD для классификации не читаем, там висит старый текст
    вроде «...о физическом здоровье...»). exclude_boxes — строки из этих зон выкидываем."""
    if not exclude_boxes and not include_box:
        return result.get("text", "")

    w, h = image_size
    kept = []
    for line in result.get("lines", []):
        try:
            x0, y0, x1, y1 = _line_bbox(line)
        except Exception:
            if not include_box:
                kept.append(line["text"])
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if include_box and not _in_box(cx, cy, w, h, include_box):
            continue
        if exclude_boxes and any(_in_box(cx, cy, w, h, box) for box in exclude_boxes):
            continue
        kept.append(line["text"])
    return " ".join(kept)


def recognize(image: Image.Image, lang: str = "ru", exclude_boxes=None) -> str:
    """OCR всего кадра (обёртка над recognize_full + text_from_result для обратной совместимости)."""
    result = recognize_full(image, lang=lang)
    return text_from_result(result, image.size, exclude_boxes)


def _autocontrast(image: Image.Image) -> Image.Image:
    return ImageOps.autocontrast(ImageOps.grayscale(image)).convert("RGB")


def _upscale(image: Image.Image) -> Image.Image:
    return image.resize((int(image.width * 1.5), int(image.height * 1.5)), Image.LANCZOS)


VARIANT_TRANSFORMS = (_autocontrast, _upscale)


def bodycam_visible(result, image_size, box_ratio, keywords) -> bool:
    """Проверяет индикатор bodycam по строкам УЖЕ готового полнокадрового OCR-результата,
    которые попадают в область box_ratio — а не отдельным OCR по вырезанному кусочку кадра:
    OCR по маленькому изолированному кропу оказался ненадёжным (часто пустой результат),
    тогда как в полнокадровом результате тот же текст стабильно распознаётся."""
    w, h = image_size
    for line in result.get("lines", []):
        try:
            x0, y0, x1, y1 = _line_bbox(line)
        except Exception:
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if not _in_box(cx, cy, w, h, box_ratio):
            continue
        low = line["text"].lower()
        if any(kw in low for kw in keywords):
            return True
    return False
