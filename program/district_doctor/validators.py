"""Пакет «Базові структури даних та утиліти» (глобальний).

Функції перевірки та перетворення вхідних даних.
"""
import re
from datetime import date, datetime

from .errors import ValidationError

_PHONE_RE = re.compile(r"^\+?\d[\d\- ()]{8,17}$")
_ICD_RE = re.compile(r"^[A-Z]\d{2}(\.\d{1,2})?$")


def parse_date(value, field: str = "Дата") -> date:
    """Перетворює рядок 'ДД.ММ.РРРР' або 'РРРР-ММ-ДД' (або date) у date."""
    if isinstance(value, date):
        return value
    if value is None or str(value).strip() == "":
        raise ValidationError(f"Поле «{field}» не заповнене")
    text = str(value).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValidationError(f"Поле «{field}»: неправильний формат дати «{text}» (очікується ДД.ММ.РРРР)")


def parse_optional_date(value, field: str = "Дата"):
    """Як parse_date, але порожнє значення повертає None."""
    if value is None or str(value).strip() == "":
        return None
    return parse_date(value, field)


def format_date(value) -> str:
    """Дата у форматі для користувача ДД.ММ.РРРР ('' для None)."""
    if value in (None, ""):
        return ""
    if isinstance(value, str):
        value = parse_date(value)
    return value.strftime("%d.%m.%Y")


def require(value, field: str) -> str:
    """Перевіряє, що обов'язкове текстове поле заповнене."""
    if value is None or str(value).strip() == "":
        raise ValidationError(f"Поле «{field}» не заповнене")
    return str(value).strip()


def validate_name(value, field: str) -> str:
    """Прізвище / ім'я: лише літери, апостроф, дефіс, пробіл."""
    text = require(value, field)
    if not re.fullmatch(r"[A-Za-zА-Яа-яІіЇїЄєҐґ'’\- ]{2,50}", text):
        raise ValidationError(f"Поле «{field}» містить недопустимі символи")
    return text


def validate_phone(value) -> str:
    """Телефон необов'язковий; якщо вказаний — перевіряється формат."""
    if value is None or str(value).strip() == "":
        return ""
    text = str(value).strip()
    if not _PHONE_RE.fullmatch(text):
        raise ValidationError(f"Неправильний номер телефону «{text}»")
    return text


def validate_icd(code) -> str:
    """Код діагнозу за МКХ-10, напр. 'I10' або 'J06.9'."""
    text = require(code, "Код МКХ-10").upper()
    if not _ICD_RE.fullmatch(text):
        raise ValidationError(f"Неправильний код МКХ-10 «{text}»")
    return text


def validate_positive_int(value, field: str, maximum: int = 10_000) -> int:
    """Ціле додатне число в межах [1, maximum]."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError(f"Поле «{field}» має бути цілим числом") from None
    if not 1 <= number <= maximum:
        raise ValidationError(f"Поле «{field}» має бути в межах 1..{maximum}")
    return number


def age_on(birth: date, on: date) -> int:
    """Повних років на дату on."""
    years = on.year - birth.year
    if (on.month, on.day) < (birth.month, birth.day):
        years -= 1
    return years


def add_months(start: date, months: int) -> date:
    """Додає місяці до дати (з урахуванням довжини місяця)."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    days_in_month = [31, 29 if _is_leap(year) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(year, month, min(start.day, days_in_month[month - 1]))


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def parse_house_ranges(spec: str):
    """Розбирає перелік будинків дільниці, напр. '1-25, 31, 40-48' або '*'.

    Повертає None для '*' (всі будинки вулиці) або список пар (від, до).
    """
    text = require(spec, "Будинки").replace(" ", "")
    if text == "*":
        return None
    ranges = []
    for part in text.split(","):
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            if not (lo.isdigit() and hi.isdigit()) or int(lo) > int(hi):
                raise ValidationError(f"Неправильний діапазон будинків «{part}»")
            ranges.append((int(lo), int(hi)))
        elif part.isdigit():
            ranges.append((int(part), int(part)))
        else:
            raise ValidationError(f"Неправильний номер будинку «{part}»")
    if not ranges:
        raise ValidationError("Перелік будинків порожній")
    return ranges


def house_number(house: str) -> int:
    """Числова частина номера будинку: '12А' -> 12, '7/2' -> 7."""
    match = re.match(r"\s*(\d+)", str(house or ""))
    if not match:
        raise ValidationError(f"Неправильний номер будинку «{house}»")
    return int(match.group(1))


def house_in_spec(house: str, spec: str) -> bool:
    """Чи належить будинок house до переліку spec."""
    ranges = parse_house_ranges(spec)
    if ranges is None:
        return True
    number = house_number(house)
    return any(lo <= number <= hi for lo, hi in ranges)
