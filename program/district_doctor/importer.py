"""Пакет «Об'єкти керування» — імпорт довідників і даних з CSV-файлів.

Файл CSV: перший рядок — заголовки колонок (українською), роздільник «;» або «,»,
кодування UTF-8 (у т.ч. з BOM, як зберігає MS Excel «CSV UTF-8»).
Кожен рядок проходить ті самі перевірки, що й при ручному введенні, тому
некоректні рядки не додаються, а потрапляють у перелік помилок з номером рядка.

Рекомендований порядок імпорту:
лікарі → дільниці → адреси дільниць → діагнози → пацієнти → прийоми та виклики →
диспансерний облік → листки непрацездатності.
"""
import csv
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from . import models as m
from . import validators as v
from .errors import AppError, StorageError, ValidationError

# вид даних -> (назва для користувача, обов'язкові колонки)
KINDS = {
    "doctors": ("Лікарі", ["прізвище", "імя", "спеціальність"]),
    "districts": ("Дільниці", ["номер"]),
    "addresses": ("Адреси дільниць", ["дільниця", "вулиця", "будинки"]),
    "diagnoses": ("Діагнози МКХ-10", ["код", "назва"]),
    "patients": ("Пацієнти", ["мед. карта", "прізвище", "імя", "дата народження", "стать", "вулиця", "будинок"]),
    "visits": ("Прийоми та виклики", ["мед. карта", "дата", "тип"]),
    "dispensary": ("Диспансерний облік", ["мед. карта", "діагноз", "дата взяття", "періодичність, міс."]),
    "sick_leaves": ("Листки непрацездатності", ["мед. карта", "номер", "дата відкриття", "діагноз"]),
}


@dataclass
class ImportResult:
    kind: str
    added: int = 0
    errors: List[Tuple[int, str]] = field(default_factory=list)

    def summary(self, limit: int = 12) -> str:
        text = f"{KINDS[self.kind][0]}: додано {self.added}, помилок {len(self.errors)}."
        if self.errors:
            text += "\n\n" + "\n".join(f"рядок {line}: {msg}" for line, msg in self.errors[:limit])
            if len(self.errors) > limit:
                text += f"\n… і ще {len(self.errors) - limit}"
        return text


def _norm(name: str) -> str:
    """Нормалізація назви колонки: нижній регістр, без апострофів і зайвих пробілів."""
    return " ".join(str(name or "").lower().replace("'", "").replace("’", "").replace("ʼ", "").split())


def read_rows(path: str) -> List[Dict[str, str]]:
    """Читає CSV у список словників {нормалізована_колонка: значення}."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            text = fh.read()
    except UnicodeDecodeError:
        raise ValidationError("Файл має бути у кодуванні UTF-8 (у Excel: «CSV UTF-8»)") from None
    except OSError as exc:
        raise StorageError(f"Не вдалося відкрити файл: {exc}") from exc
    lines = text.splitlines()
    if not lines:
        raise ValidationError("Файл порожній")
    delimiter = ";" if lines[0].count(";") >= lines[0].count(",") else ","
    reader = csv.reader(lines, delimiter=delimiter)
    header = [_norm(h) for h in next(reader)]
    rows = []
    for values in reader:
        if not any(x.strip() for x in values):
            rows.append(None)  # порожній рядок — пропускаємо, але зберігаємо нумерацію
            continue
        rows.append({header[i]: values[i].strip() for i in range(min(len(header), len(values)))})
    return header, rows


def _yes(value: str) -> bool:
    return _norm(value) in ("так", "1", "true", "yes", "+", "х")


class Importer:
    def __init__(self, ctx):
        self.ctx = ctx

    def import_file(self, kind: str, path: str) -> ImportResult:
        header, rows = read_rows(path)
        missing = [c for c in KINDS[kind][1] if c not in header]
        if missing:
            raise ValidationError(f"У файлі немає обов'язкових колонок: {', '.join(missing)}.\n"
                                  f"Знайдено колонки: {', '.join(header)}")
        result = ImportResult(kind)
        handler = getattr(self, "_" + kind)
        for line, row in enumerate(rows, start=2):
            if row is None:
                continue
            try:
                handler(row)
                result.added += 1
            except AppError as exc:
                result.errors.append((line, str(exc)))
        return result

    # ---------- допоміжні пошуки ----------
    def _patient(self, card: str) -> m.Patient:
        found = self.ctx.db.find(m.Patient, "card_number = ?", (v.require(card, "Мед. карта"),))
        if not found:
            raise ValidationError(f"Пацієнта з медичною картою №{card} не знайдено")
        return found[0]

    def _district_id(self, number: str) -> int:
        num = v.validate_positive_int(number, "Дільниця", 999)
        for d in self.ctx.refs.districts():
            if d.number == num:
                return d.id
        raise ValidationError(f"Дільницю №{num} не знайдено — спочатку імпортуйте дільниці")

    # ---------- обробники рядків ----------
    def _doctors(self, r):
        doctor = m.Doctor(r.get("прізвище", ""), r.get("імя", ""), r.get("по батькові", ""),
                          r.get("спеціальність", ""), r.get("телефон", ""))
        for d in self.ctx.refs.doctors():
            if (d.last_name, d.first_name, d.middle_name) == (doctor.last_name, doctor.first_name,
                                                             doctor.middle_name):
                raise ValidationError(f"Лікар {d.short_name} вже є в довіднику")
        self.ctx.refs.add_doctor(doctor)

    def _districts(self, r):
        doctor_id = None
        name = r.get("лікар (прізвище)", r.get("лікар", ""))
        if name:
            matches = [d for d in self.ctx.refs.doctors() if d.last_name.lower() == name.lower()]
            if len(matches) != 1:
                raise ValidationError(f"Лікаря «{name}» не знайдено (або знайдено кілька)")
            doctor_id = matches[0].id
        self.ctx.refs.add_district(m.District(r.get("номер", ""), doctor_id, r.get("медсестра", ""),
                                              r.get("опис", "")))

    def _addresses(self, r):
        self.ctx.refs.add_address(m.Address(self._district_id(r.get("дільниця", "")), r.get("вулиця", ""),
                                            r.get("будинки", "") or "*"))

    def _diagnoses(self, r):
        self.ctx.refs.add_diagnosis(m.Diagnosis(r.get("код", ""), r.get("назва", ""), _yes(r.get("хронічне", ""))))

    def _patients(self, r):
        district = r.get("дільниця", "")
        self.ctx.patients.register(m.Patient(
            card_number=r.get("мед. карта", ""), last_name=r.get("прізвище", ""), first_name=r.get("імя", ""),
            middle_name=r.get("по батькові", ""), birth_date=r.get("дата народження", ""),
            sex=r.get("стать", "").upper(), street=r.get("вулиця", ""), house=r.get("будинок", ""),
            apartment=r.get("квартира", ""), phone=r.get("телефон", ""), blood_group=r.get("група крові", ""),
            allergies=r.get("алергії", ""), benefit=r.get("пільги", ""),
            district_id=self._district_id(district) if district else None))

    def _visits(self, r):
        patient = self._patient(r.get("мед. карта", ""))
        kind = r.get("тип", "").capitalize()
        code = r.get("діагноз", "").upper()
        status = r.get("стан", "")
        if kind == "Прийом":
            self.ctx.visits.register_appointment(m.Visit(patient.id, r.get("дата", ""), "Прийом",
                                                         complaints=r.get("скарги", ""), diagnosis_code=code,
                                                         prescriptions=r.get("призначення", "")))
        elif kind == "Виклик":
            call = self.ctx.visits.register_call(m.Visit(patient.id, r.get("дата", ""), "Виклик",
                                                         complaints=r.get("скарги", "")))
            if status == m.STATUS_DONE or (code and status != m.STATUS_CANCELLED):
                self.ctx.visits.complete_call(call.id, code, r.get("призначення", ""))
            elif status == m.STATUS_CANCELLED:
                self.ctx.visits.cancel_call(call.id, r.get("призначення", "") or "Скасовано")
        else:
            raise ValidationError(f"Тип має бути «Прийом» або «Виклик», а не «{kind}»")

    def _dispensary(self, r):
        patient = self._patient(r.get("мед. карта", ""))
        self.ctx.dispensary.register(m.DispensaryRecord(
            patient.id, r.get("діагноз", ""), r.get("дата взяття", ""), r.get("періодичність, міс.", ""),
            r.get("останній огляд", "") or None))

    def _sick_leaves(self, r):
        patient = self._patient(r.get("мед. карта", ""))
        leave = self.ctx.sick_leaves.open(m.SickLeave(patient.id, r.get("номер", ""), r.get("дата відкриття", ""),
                                                      r.get("діагноз", "")))
        if r.get("дата закриття", ""):
            self.ctx.sick_leaves.close(leave.id, r.get("дата закриття", ""))
