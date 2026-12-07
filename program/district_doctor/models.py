"""Пакет «Об'єкти предметної області» (класи-сутності).

Кожен клас відповідає сутності діаграми «сутність-зв'язок» (лаб. роб. №4)
і має метод validate(), що перевіряє коректність атрибутів.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from . import validators as v
from .errors import ValidationError

VISIT_TYPES = ("Прийом", "Виклик")
# Стани об'єкта «Відвідування» (див. діаграму станів, лаб. роб. №3)
STATUS_PLANNED = "Заплановано"
STATUS_DONE = "Виконано"
STATUS_CANCELLED = "Скасовано"
VISIT_STATUSES = (STATUS_PLANNED, STATUS_DONE, STATUS_CANCELLED)
# Дозволені переходи між станами
VISIT_TRANSITIONS = {
    STATUS_PLANNED: {STATUS_DONE, STATUS_CANCELLED},
    STATUS_DONE: set(),
    STATUS_CANCELLED: set(),
}
SEXES = ("Ч", "Ж")
BLOOD_GROUPS = ("", "O(I) Rh+", "O(I) Rh-", "A(II) Rh+", "A(II) Rh-",
                "B(III) Rh+", "B(III) Rh-", "AB(IV) Rh+", "AB(IV) Rh-")


@dataclass
class Doctor:
    """Лікар (дільничний терапевт / сімейний лікар)."""
    last_name: str
    first_name: str
    middle_name: str = ""
    specialty: str = "Терапевт"
    phone: str = ""
    id: Optional[int] = None

    @property
    def short_name(self) -> str:
        initials = f"{self.first_name[:1]}." + (f"{self.middle_name[:1]}." if self.middle_name else "")
        return f"{self.last_name} {initials}"

    def validate(self) -> None:
        self.last_name = v.validate_name(self.last_name, "Прізвище")
        self.first_name = v.validate_name(self.first_name, "Ім'я")
        self.specialty = v.require(self.specialty, "Спеціальність")
        self.phone = v.validate_phone(self.phone)


@dataclass
class District:
    """Терапевтична дільниця."""
    number: int
    doctor_id: Optional[int] = None
    nurse: str = ""
    description: str = ""
    id: Optional[int] = None

    def validate(self) -> None:
        self.number = v.validate_positive_int(self.number, "Номер дільниці", 999)


@dataclass
class Address:
    """Вулиця (з переліком будинків), що обслуговується дільницею."""
    district_id: int
    street: str
    houses: str = "*"
    id: Optional[int] = None

    def validate(self) -> None:
        if not self.district_id:
            raise ValidationError("Не вказано дільницю")
        self.street = v.require(self.street, "Вулиця")
        v.parse_house_ranges(self.houses)

    def serves(self, street: str, house: str) -> bool:
        """Чи обслуговує ця адреса будинок house на вулиці street."""
        return (self.street.strip().lower() == str(street).strip().lower()
                and v.house_in_spec(house, self.houses))


@dataclass
class Diagnosis:
    """Діагноз за Міжнародною класифікацією хвороб (МКХ-10)."""
    code: str
    name: str
    chronic: bool = False

    def validate(self) -> None:
        self.code = v.validate_icd(self.code)
        self.name = v.require(self.name, "Назва діагнозу")


@dataclass
class Patient:
    """Пацієнт, закріплений за дільницею."""
    card_number: str
    last_name: str
    first_name: str
    birth_date: date
    sex: str
    street: str
    house: str
    middle_name: str = ""
    apartment: str = ""
    phone: str = ""
    district_id: Optional[int] = None
    blood_group: str = ""
    allergies: str = ""
    benefit: str = ""
    is_active: bool = True
    id: Optional[int] = None

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.last_name, self.first_name, self.middle_name) if p)

    @property
    def address(self) -> str:
        text = f"вул. {self.street}, {self.house}"
        return text + (f", кв. {self.apartment}" if self.apartment else "")

    def age(self, on: Optional[date] = None) -> int:
        return v.age_on(self.birth_date, on or date.today())

    def validate(self, today: Optional[date] = None) -> None:
        today = today or date.today()
        self.card_number = v.require(self.card_number, "Номер медичної карти")
        self.last_name = v.validate_name(self.last_name, "Прізвище")
        self.first_name = v.validate_name(self.first_name, "Ім'я")
        if self.middle_name:
            self.middle_name = v.validate_name(self.middle_name, "По батькові")
        self.birth_date = v.parse_date(self.birth_date, "Дата народження")
        if self.birth_date > today:
            raise ValidationError("Дата народження не може бути в майбутньому")
        if v.age_on(self.birth_date, today) > 120:
            raise ValidationError("Вік пацієнта перевищує 120 років — перевірте дату народження")
        if self.sex not in SEXES:
            raise ValidationError("Стать має бути «Ч» або «Ж»")
        self.street = v.require(self.street, "Вулиця")
        v.house_number(v.require(self.house, "Будинок"))
        self.phone = v.validate_phone(self.phone)
        if self.blood_group not in BLOOD_GROUPS:
            raise ValidationError(f"Невідома група крові «{self.blood_group}»")


@dataclass
class Visit:
    """Відвідування: прийом у поліклініці або виклик лікаря додому."""
    patient_id: int
    visit_date: date
    visit_type: str
    doctor_id: Optional[int] = None
    status: str = STATUS_PLANNED
    complaints: str = ""
    diagnosis_code: str = ""
    prescriptions: str = ""
    notes: str = ""
    id: Optional[int] = None

    def validate(self) -> None:
        if not self.patient_id:
            raise ValidationError("Не вибрано пацієнта")
        self.visit_date = v.parse_date(self.visit_date, "Дата відвідування")
        if self.visit_type not in VISIT_TYPES:
            raise ValidationError("Тип відвідування має бути «Прийом» або «Виклик»")
        if self.status not in VISIT_STATUSES:
            raise ValidationError(f"Невідомий стан «{self.status}»")
        if self.status == STATUS_DONE and not self.diagnosis_code:
            raise ValidationError("Для виконаного відвідування потрібно вказати діагноз")
        if self.visit_type == "Виклик" and self.status != STATUS_DONE and not self.complaints:
            raise ValidationError("Для виклику додому потрібно вказати причину (скарги)")

    def can_change_to(self, new_status: str) -> bool:
        return new_status in VISIT_TRANSITIONS.get(self.status, set())


@dataclass
class DispensaryRecord:
    """Запис диспансерного обліку хронічного хворого."""
    patient_id: int
    diagnosis_code: str
    start_date: date
    period_months: int = 6
    last_exam_date: Optional[date] = None
    end_date: Optional[date] = None
    end_reason: str = ""
    id: Optional[int] = None

    @property
    def is_active(self) -> bool:
        return self.end_date is None

    def next_exam_date(self) -> date:
        """Дата наступного планового огляду."""
        base = self.last_exam_date or self.start_date
        return v.add_months(base, self.period_months)

    def is_overdue(self, on: Optional[date] = None) -> bool:
        return self.is_active and self.next_exam_date() < (on or date.today())

    def validate(self) -> None:
        if not self.patient_id:
            raise ValidationError("Не вибрано пацієнта")
        self.diagnosis_code = v.validate_icd(self.diagnosis_code)
        self.start_date = v.parse_date(self.start_date, "Дата взяття на облік")
        self.period_months = v.validate_positive_int(self.period_months, "Періодичність оглядів (міс.)", 24)
        self.last_exam_date = v.parse_optional_date(self.last_exam_date, "Дата останнього огляду")
        self.end_date = v.parse_optional_date(self.end_date, "Дата зняття з обліку")
        if self.last_exam_date and self.last_exam_date < self.start_date:
            raise ValidationError("Огляд не може бути раніше дати взяття на облік")
        if self.end_date and self.end_date < self.start_date:
            raise ValidationError("Дата зняття з обліку раніша за дату взяття")


@dataclass
class SickLeave:
    """Листок (електронний) непрацездатності."""
    patient_id: int
    number: str
    open_date: date
    diagnosis_code: str
    close_date: Optional[date] = None
    id: Optional[int] = None

    @property
    def is_open(self) -> bool:
        return self.close_date is None

    def duration_days(self, on: Optional[date] = None) -> int:
        end = self.close_date or on or date.today()
        return (end - self.open_date).days + 1

    def validate(self) -> None:
        if not self.patient_id:
            raise ValidationError("Не вибрано пацієнта")
        self.number = v.require(self.number, "Номер листка")
        self.open_date = v.parse_date(self.open_date, "Дата відкриття")
        self.diagnosis_code = v.validate_icd(self.diagnosis_code)
        self.close_date = v.parse_optional_date(self.close_date, "Дата закриття")
        if self.close_date and self.close_date < self.open_date:
            raise ValidationError("Дата закриття листка раніша за дату відкриття")
