"""Пакет «Об'єкти керування».

Керуючі класи реалізують сценарії варіантів використання (лаб. роб. №2):
реєстрацію пацієнтів, облік прийомів і викликів, диспансерний облік,
облік листків непрацездатності. Тут перевіряються правила предметної області.
"""
from datetime import date
from typing import List, Optional

from . import models as m
from . import validators as v
from .database import Database
from .errors import BusinessRuleError, NotFoundError, ValidationError


class ReferenceService:
    """Довідники: лікарі, дільниці, адреси дільниць, діагнози МКХ-10."""

    def __init__(self, db: Database):
        self.db = db

    # --- лікарі ---
    def add_doctor(self, doctor: m.Doctor) -> m.Doctor:
        doctor.validate()
        return self.db.insert(doctor)

    def doctors(self) -> List[m.Doctor]:
        return self.db.find(m.Doctor, order="last_name")

    # --- дільниці ---
    def add_district(self, district: m.District) -> m.District:
        district.validate()
        if self.db.find(m.District, "number = ?", (district.number,)):
            raise BusinessRuleError(f"Дільниця №{district.number} вже існує")
        if district.doctor_id:
            self.db.get(m.Doctor, district.doctor_id)
        return self.db.insert(district)

    def districts(self) -> List[m.District]:
        return self.db.find(m.District, order="number")

    def district_doctor(self, district_id: int) -> Optional[m.Doctor]:
        district = self.db.get(m.District, district_id)
        return self.db.get(m.Doctor, district.doctor_id) if district.doctor_id else None

    # --- адреси ---
    def add_address(self, address: m.Address) -> m.Address:
        address.validate()
        self.db.get(m.District, address.district_id)
        return self.db.insert(address)

    def addresses(self, district_id: Optional[int] = None) -> List[m.Address]:
        if district_id:
            return self.db.find(m.Address, "district_id = ?", (district_id,), "street")
        return self.db.find(m.Address, order="street")

    def find_district_for(self, street: str, house: str) -> Optional[int]:
        """Визначає дільницю за адресою проживання (вулиця + будинок)."""
        for address in self.db.find(m.Address, "ulower(street) = ulower(?)", (street.strip(),)):
            if address.serves(street, house):
                return address.district_id
        return None

    # --- діагнози ---
    def add_diagnosis(self, diagnosis: m.Diagnosis) -> m.Diagnosis:
        diagnosis.validate()
        try:
            self.db.get(m.Diagnosis, diagnosis.code)
        except NotFoundError:
            return self.db.insert(diagnosis)
        raise BusinessRuleError(f"Діагноз з кодом {diagnosis.code} вже є в довіднику")

    def diagnoses(self) -> List[m.Diagnosis]:
        return self.db.find(m.Diagnosis, order="code")

    def require_diagnosis(self, code: str) -> m.Diagnosis:
        code = v.validate_icd(code)
        try:
            return self.db.get(m.Diagnosis, code)
        except NotFoundError:
            raise ValidationError(f"Діагноз {code} відсутній у довіднику МКХ-10") from None


class PatientService:
    """Варіант використання «Ведення реєстру пацієнтів дільниці»."""

    def __init__(self, db: Database, refs: ReferenceService):
        self.db = db
        self.refs = refs

    def register(self, patient: m.Patient, today: Optional[date] = None) -> m.Patient:
        """Реєструє нового пацієнта; дільниця визначається автоматично за адресою."""
        patient.validate(today)
        if self.db.find(m.Patient, "card_number = ?", (patient.card_number,)):
            raise BusinessRuleError(f"Медична карта №{patient.card_number} вже існує")
        self._assign_district(patient)
        return self.db.insert(patient)

    def update(self, patient: m.Patient, today: Optional[date] = None) -> m.Patient:
        patient.validate(today)
        duplicates = self.db.find(m.Patient, "card_number = ? AND id <> ?", (patient.card_number, patient.id))
        if duplicates:
            raise BusinessRuleError(f"Медична карта №{patient.card_number} вже існує")
        self._assign_district(patient)
        return self.db.update(patient)

    def _assign_district(self, patient: m.Patient) -> None:
        found = self.refs.find_district_for(patient.street, patient.house)
        if patient.district_id is None:
            if found is None:
                raise BusinessRuleError(
                    f"Адреса «{patient.address}» не обслуговується жодною дільницею. "
                    "Додайте адресу в довідник або виберіть дільницю вручну.")
            patient.district_id = found
        else:
            self.db.get(m.District, patient.district_id)

    def deregister(self, patient_id: int) -> m.Patient:
        """Вибуття пацієнта з дільниці (зміна місця проживання, смерть тощо)."""
        patient = self.get(patient_id)
        if not patient.is_active:
            raise BusinessRuleError("Пацієнт уже знятий з обліку дільниці")
        open_leaves = self.db.find(m.SickLeave, "patient_id = ? AND close_date IS NULL", (patient_id,))
        if open_leaves:
            raise BusinessRuleError("Неможливо зняти пацієнта: є відкритий листок непрацездатності")
        patient.is_active = False
        return self.db.update(patient)

    def get(self, patient_id: int) -> m.Patient:
        return self.db.get(m.Patient, patient_id)

    def search(self, text: str = "", district_id: Optional[int] = None,
               active_only: bool = True) -> List[m.Patient]:
        conditions, params = [], []
        if text:
            like = f"%{text.strip().lower()}%"
            conditions.append("(ulower(last_name) LIKE ? OR ulower(first_name) LIKE ? "
                              "OR card_number LIKE ? OR ulower(street) LIKE ?)")
            params += [like, like, like, like]
        if district_id:
            conditions.append("district_id = ?")
            params.append(district_id)
        if active_only:
            conditions.append("is_active = 1")
        return self.db.find(m.Patient, " AND ".join(conditions), params, "last_name, first_name")

    def medical_card(self, patient_id: int) -> dict:
        """Зведена медична карта: пацієнт, відвідування, диспансерний облік, лікарняні."""
        return {
            "patient": self.get(patient_id),
            "visits": self.db.find(m.Visit, "patient_id = ?", (patient_id,), "visit_date DESC"),
            "dispensary": self.db.find(m.DispensaryRecord, "patient_id = ?", (patient_id,), "start_date"),
            "sick_leaves": self.db.find(m.SickLeave, "patient_id = ?", (patient_id,), "open_date DESC"),
        }


class VisitService:
    """Варіанти використання «Прийом пацієнта» та «Обслуговування виклику додому»."""

    def __init__(self, db: Database, refs: ReferenceService):
        self.db = db
        self.refs = refs

    def _active_patient(self, patient_id: int) -> m.Patient:
        patient = self.db.get(m.Patient, patient_id)
        if not patient.is_active:
            raise BusinessRuleError(f"Пацієнт {patient.full_name} знятий з обліку дільниці")
        return patient

    def _default_doctor(self, patient: m.Patient) -> Optional[int]:
        return self.db.get(m.District, patient.district_id).doctor_id if patient.district_id else None

    def register_appointment(self, visit: m.Visit, today: Optional[date] = None) -> m.Visit:
        """Реєструє проведений прийом у поліклініці (стан «Виконано»)."""
        today = today or date.today()
        visit.visit_type = "Прийом"
        visit.status = m.STATUS_DONE
        visit.validate()
        if visit.visit_date > today:
            raise ValidationError("Дата проведеного прийому не може бути в майбутньому")
        patient = self._active_patient(visit.patient_id)
        self.refs.require_diagnosis(visit.diagnosis_code)
        visit.doctor_id = visit.doctor_id or self._default_doctor(patient)
        return self.db.insert(visit)

    def register_call(self, visit: m.Visit) -> m.Visit:
        """Реєструє виклик лікаря додому (стан «Заплановано»)."""
        visit.visit_type = "Виклик"
        visit.status = m.STATUS_PLANNED
        visit.diagnosis_code = visit.diagnosis_code or ""
        visit.validate()
        patient = self._active_patient(visit.patient_id)
        visit.doctor_id = visit.doctor_id or self._default_doctor(patient)
        return self.db.insert(visit)

    def _change_status(self, visit_id: int, new_status: str) -> m.Visit:
        visit = self.db.get(m.Visit, visit_id)
        if not visit.can_change_to(new_status):
            raise BusinessRuleError(f"Неможливо перевести відвідування зі стану «{visit.status}» у «{new_status}»")
        return visit

    def complete_call(self, visit_id: int, diagnosis_code: str, prescriptions: str = "",
                      notes: str = "") -> m.Visit:
        """Фіксує результат обслуговування виклику: Заплановано -> Виконано."""
        visit = self._change_status(visit_id, m.STATUS_DONE)
        self.refs.require_diagnosis(diagnosis_code)
        visit.status = m.STATUS_DONE
        visit.diagnosis_code = v.validate_icd(diagnosis_code)
        visit.prescriptions = prescriptions
        visit.notes = notes or visit.notes
        visit.validate()
        return self.db.update(visit)

    def cancel_call(self, visit_id: int, reason: str) -> m.Visit:
        """Скасування виклику: Заплановано -> Скасовано."""
        visit = self._change_status(visit_id, m.STATUS_CANCELLED)
        visit.status = m.STATUS_CANCELLED
        visit.notes = "Скасовано: " + v.require(reason, "Причина скасування")
        return self.db.update(visit)

    def list(self, date_from=None, date_to=None, visit_type: str = "", status: str = "",
             district_id: Optional[int] = None) -> List[m.Visit]:
        conditions, params = [], []
        if date_from:
            conditions.append("visit_date >= ?")
            params.append(v.parse_date(date_from, "Дата з").isoformat())
        if date_to:
            conditions.append("visit_date <= ?")
            params.append(v.parse_date(date_to, "Дата по").isoformat())
        if visit_type:
            conditions.append("visit_type = ?")
            params.append(visit_type)
        if status:
            conditions.append("status = ?")
            params.append(status)
        if district_id:
            conditions.append("patient_id IN (SELECT id FROM patient WHERE district_id = ?)")
            params.append(district_id)
        return self.db.find(m.Visit, " AND ".join(conditions), params, "visit_date DESC, id DESC")


class DispensaryService:
    """Варіант використання «Диспансерний облік хронічних хворих»."""

    def __init__(self, db: Database, refs: ReferenceService):
        self.db = db
        self.refs = refs

    def register(self, record: m.DispensaryRecord) -> m.DispensaryRecord:
        record.validate()
        patient = self.db.get(m.Patient, record.patient_id)
        if not patient.is_active:
            raise BusinessRuleError("Пацієнт знятий з обліку дільниці")
        self.refs.require_diagnosis(record.diagnosis_code)
        existing = self.db.find(m.DispensaryRecord,
                                "patient_id = ? AND diagnosis_code = ? AND end_date IS NULL",
                                (record.patient_id, record.diagnosis_code))
        if existing:
            raise BusinessRuleError("Пацієнт уже перебуває на диспансерному обліку з цим діагнозом")
        return self.db.insert(record)

    def record_exam(self, record_id: int, exam_date) -> m.DispensaryRecord:
        """Фіксує проведений плановий огляд; обчислюється наступний."""
        record = self.db.get(m.DispensaryRecord, record_id)
        if not record.is_active:
            raise BusinessRuleError("Запис диспансерного обліку закрито")
        exam = v.parse_date(exam_date, "Дата огляду")
        if exam < record.start_date:
            raise ValidationError("Огляд не може бути раніше дати взяття на облік")
        record.last_exam_date = exam
        return self.db.update(record)

    def remove(self, record_id: int, end_date, reason: str) -> m.DispensaryRecord:
        record = self.db.get(m.DispensaryRecord, record_id)
        if not record.is_active:
            raise BusinessRuleError("Пацієнта вже знято з диспансерного обліку")
        record.end_date = v.parse_date(end_date, "Дата зняття")
        record.end_reason = v.require(reason, "Причина зняття")
        record.validate()
        return self.db.update(record)

    def list(self, active_only: bool = True) -> List[m.DispensaryRecord]:
        return self.db.find(m.DispensaryRecord, "end_date IS NULL" if active_only else "", (), "start_date")

    def overdue(self, on: Optional[date] = None) -> List[m.DispensaryRecord]:
        on = on or date.today()
        return [r for r in self.list(True) if r.is_overdue(on)]


class SickLeaveService:
    """Варіант використання «Облік листків непрацездатності»."""

    def __init__(self, db: Database, refs: ReferenceService):
        self.db = db
        self.refs = refs

    def open(self, leave: m.SickLeave, today: Optional[date] = None) -> m.SickLeave:
        today = today or date.today()
        leave.close_date = None
        leave.validate()
        if leave.open_date > today:
            raise ValidationError("Листок непрацездатності не можна відкрити майбутньою датою")
        patient = self.db.get(m.Patient, leave.patient_id)
        if not patient.is_active:
            raise BusinessRuleError("Пацієнт знятий з обліку дільниці")
        if patient.age(leave.open_date) < 14:
            raise BusinessRuleError("Листок непрацездатності не видається особам молодше 14 років")
        self.refs.require_diagnosis(leave.diagnosis_code)
        if self.db.find(m.SickLeave, "patient_id = ? AND close_date IS NULL", (leave.patient_id,)):
            raise BusinessRuleError("У пацієнта вже є відкритий листок непрацездатності")
        if self.db.find(m.SickLeave, "number = ?", (leave.number,)):
            raise BusinessRuleError(f"Листок №{leave.number} вже зареєстровано")
        return self.db.insert(leave)

    def close(self, leave_id: int, close_date) -> m.SickLeave:
        leave = self.db.get(m.SickLeave, leave_id)
        if not leave.is_open:
            raise BusinessRuleError("Листок непрацездатності вже закрито")
        leave.close_date = v.parse_date(close_date, "Дата закриття")
        leave.validate()
        return self.db.update(leave)

    def list(self, open_only: bool = False) -> List[m.SickLeave]:
        return self.db.find(m.SickLeave, "close_date IS NULL" if open_only else "", (), "open_date DESC")


class AppContext:
    """Фасад: створює всі керуючі об'єкти над однією базою даних."""

    def __init__(self, db: Database):
        from .reports import ReportService  # уникаємо циклічного імпорту
        self.db = db
        self.refs = ReferenceService(db)
        self.patients = PatientService(db, self.refs)
        self.visits = VisitService(db, self.refs)
        self.dispensary = DispensaryService(db, self.refs)
        self.sick_leaves = SickLeaveService(db, self.refs)
        self.reports = ReportService(db)
