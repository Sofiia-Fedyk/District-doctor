"""Пакет «Об'єкти керування» — формування звітів та довідок.

Кожен звіт повертає об'єкт Report (заголовок, назви колонок, рядки),
який інтерфейс показує в таблиці і може експортувати у CSV.
"""
import csv
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

from . import models as m
from . import validators as v
from .database import Database
from .errors import StorageError, ValidationError

AGE_GROUPS = [(0, 17, "0–17"), (18, 39, "18–39"), (40, 59, "40–59"), (60, 74, "60–74"), (75, 200, "75 і старші")]


@dataclass
class Report:
    title: str
    headers: List[str]
    rows: List[list] = field(default_factory=list)
    summary: str = ""


def _period(date_from, date_to):
    start = v.parse_date(date_from, "Дата з")
    end = v.parse_date(date_to, "Дата по")
    if start > end:
        raise ValidationError("Початок періоду пізніше за його кінець")
    return start, end


class ReportService:
    # назва звіту -> (метод, які параметри потрібні: p = період, d = дільниця, o = дата «на»)
    REPORTS = {
        "Список пацієнтів дільниці": ("district_patients", "do"),
        "Вікова структура населення дільниці": ("age_structure", "do"),
        "Журнал прийомів і викликів за період": ("visits_journal", "pd"),
        "Захворюваність за діагнозами за період": ("morbidity", "pd"),
        "Прострочені диспансерні огляди": ("dispensary_overdue", "o"),
        "Невиконані виклики додому": ("active_calls", ""),
        "Навантаження лікарів за період": ("doctor_workload", "p"),
        "Листки непрацездатності за період": ("sick_leaves", "p"),
    }

    def __init__(self, db: Database):
        self.db = db

    def build(self, name: str, date_from=None, date_to=None, district_id=None, on: Optional[date] = None) -> Report:
        """Формує звіт за назвою (використовується інтерфейсом)."""
        method_name, needs = self.REPORTS[name]
        kwargs = {}
        if "p" in needs:
            kwargs.update(date_from=date_from, date_to=date_to)
        if "d" in needs:
            kwargs["district_id"] = district_id
        if "o" in needs:
            kwargs["on"] = on
        return getattr(self, method_name)(**kwargs)

    # ---------- звіти ----------
    def district_patients(self, district_id=None, on: Optional[date] = None) -> Report:
        on = on or date.today()
        where, params = "is_active = 1", []
        if district_id:
            where += " AND district_id = ?"
            params.append(district_id)
        patients = self.db.find(m.Patient, where, params, "last_name, first_name")
        report = Report("Список пацієнтів дільниці",
                        ["№", "Мед. карта", "ПІБ", "Дата народж.", "Вік", "Стать", "Адреса", "Телефон"])
        for i, p in enumerate(patients, 1):
            report.rows.append([i, p.card_number, p.full_name, v.format_date(p.birth_date),
                                p.age(on), p.sex, p.address, p.phone])
        report.summary = f"Всього пацієнтів: {len(patients)}"
        return report

    def age_structure(self, district_id=None, on: Optional[date] = None) -> Report:
        on = on or date.today()
        where, params = "is_active = 1", []
        if district_id:
            where += " AND district_id = ?"
            params.append(district_id)
        patients = self.db.find(m.Patient, where, params)
        report = Report("Вікова структура населення дільниці", ["Вікова група", "Чоловіки", "Жінки", "Всього", "Частка, %"])
        total = len(patients)
        for lo, hi, label in AGE_GROUPS:
            group = [p for p in patients if lo <= p.age(on) <= hi]
            men = sum(1 for p in group if p.sex == "Ч")
            share = round(100 * len(group) / total, 1) if total else 0.0
            report.rows.append([label, men, len(group) - men, len(group), share])
        report.rows.append(["Разом", sum(r[1] for r in report.rows), sum(r[2] for r in report.rows), total,
                            100.0 if total else 0.0])
        return report

    def visits_journal(self, date_from, date_to, district_id=None) -> Report:
        start, end = _period(date_from, date_to)
        sql = """SELECT v.visit_date, v.visit_type, v.status, p.last_name || ' ' || p.first_name AS patient,
                        IFNULL(v.diagnosis_code, '') AS code, IFNULL(d.name, '') AS dname,
                        IFNULL(doc.last_name, '') AS doctor
                 FROM visit v JOIN patient p ON p.id = v.patient_id
                 LEFT JOIN diagnosis d ON d.code = v.diagnosis_code
                 LEFT JOIN doctor doc ON doc.id = v.doctor_id
                 WHERE v.visit_date BETWEEN ? AND ?"""
        params = [start.isoformat(), end.isoformat()]
        if district_id:
            sql += " AND p.district_id = ?"
            params.append(district_id)
        sql += " ORDER BY v.visit_date, v.id"
        report = Report(f"Журнал прийомів і викликів {v.format_date(start)}–{v.format_date(end)}",
                        ["Дата", "Тип", "Пацієнт", "Діагноз", "Стан", "Лікар"])
        for r in self.db.query(sql, params):
            diag = f"{r['code']} {r['dname']}".strip()
            report.rows.append([v.format_date(r["visit_date"]), r["visit_type"], r["patient"], diag,
                                r["status"], r["doctor"]])
        report.summary = f"Записів: {len(report.rows)}"
        return report

    def morbidity(self, date_from, date_to, district_id=None) -> Report:
        """Структура захворюваності: кількість звернень і пацієнтів за кожним діагнозом."""
        start, end = _period(date_from, date_to)
        sql = """SELECT v.diagnosis_code AS code, d.name AS name, d.chronic AS chronic,
                        COUNT(*) AS cnt, COUNT(DISTINCT v.patient_id) AS patients
                 FROM visit v JOIN diagnosis d ON d.code = v.diagnosis_code
                 JOIN patient p ON p.id = v.patient_id
                 WHERE v.status = 'Виконано' AND v.visit_date BETWEEN ? AND ?"""
        params = [start.isoformat(), end.isoformat()]
        if district_id:
            sql += " AND p.district_id = ?"
            params.append(district_id)
        sql += " GROUP BY v.diagnosis_code ORDER BY cnt DESC, code"
        rows = self.db.query(sql, params)
        total = sum(r["cnt"] for r in rows)
        report = Report(f"Захворюваність {v.format_date(start)}–{v.format_date(end)}",
                        ["Код МКХ-10", "Діагноз", "Хронічне", "Звернень", "Пацієнтів", "Частка, %"])
        for r in rows:
            report.rows.append([r["code"], r["name"], "так" if r["chronic"] else "ні", r["cnt"], r["patients"],
                                round(100 * r["cnt"] / total, 1)])
        report.summary = f"Всього звернень з діагнозом: {total}"
        return report

    def dispensary_overdue(self, on: Optional[date] = None) -> Report:
        on = on or date.today()
        report = Report(f"Прострочені диспансерні огляди на {v.format_date(on)}",
                        ["Пацієнт", "Телефон", "Діагноз", "На обліку з", "Останній огляд", "Наступний огляд",
                         "Прострочено, днів"])
        for rec in self.db.find(m.DispensaryRecord, "end_date IS NULL", (), "start_date"):
            if rec.is_overdue(on):
                p = self.db.get(m.Patient, rec.patient_id)
                nxt = rec.next_exam_date()
                report.rows.append([p.full_name, p.phone, rec.diagnosis_code, v.format_date(rec.start_date),
                                    v.format_date(rec.last_exam_date), v.format_date(nxt), (on - nxt).days])
        report.rows.sort(key=lambda r: -r[-1])
        report.summary = f"Пацієнтів з простроченим оглядом: {len(report.rows)}"
        return report

    def active_calls(self) -> Report:
        report = Report("Невиконані виклики додому", ["Дата", "Пацієнт", "Адреса", "Телефон", "Причина виклику"])
        for visit in self.db.find(m.Visit, "visit_type = 'Виклик' AND status = 'Заплановано'", (), "visit_date"):
            p = self.db.get(m.Patient, visit.patient_id)
            report.rows.append([v.format_date(visit.visit_date), p.full_name, p.address, p.phone, visit.complaints])
        report.summary = f"Невиконаних викликів: {len(report.rows)}"
        return report

    def doctor_workload(self, date_from, date_to) -> Report:
        start, end = _period(date_from, date_to)
        sql = """SELECT doc.last_name || ' ' || substr(doc.first_name,1,1) || '.' AS doctor,
                        SUM(v.visit_type = 'Прийом' AND v.status = 'Виконано') AS appts,
                        SUM(v.visit_type = 'Виклик' AND v.status = 'Виконано') AS calls,
                        SUM(v.status = 'Скасовано') AS cancelled
                 FROM doctor doc LEFT JOIN visit v ON v.doctor_id = doc.id AND v.visit_date BETWEEN ? AND ?
                 GROUP BY doc.id ORDER BY doc.last_name"""
        report = Report(f"Навантаження лікарів {v.format_date(start)}–{v.format_date(end)}",
                        ["Лікар", "Прийомів", "Викликів виконано", "Викликів скасовано", "Всього виконано"])
        for r in self.db.query(sql, [start.isoformat(), end.isoformat()]):
            appts, calls = r["appts"] or 0, r["calls"] or 0
            report.rows.append([r["doctor"], appts, calls, r["cancelled"] or 0, appts + calls])
        return report

    def sick_leaves(self, date_from, date_to) -> Report:
        start, end = _period(date_from, date_to)
        report = Report(f"Листки непрацездатності {v.format_date(start)}–{v.format_date(end)}",
                        ["№ листка", "Пацієнт", "Відкрито", "Закрито", "Днів", "Діагноз"])
        leaves = self.db.find(m.SickLeave, "open_date <= ? AND (close_date IS NULL OR close_date >= ?)",
                              (end.isoformat(), start.isoformat()), "open_date")
        total_days = 0
        for leave in leaves:
            p = self.db.get(m.Patient, leave.patient_id)
            days = leave.duration_days(end)
            total_days += days
            report.rows.append([leave.number, p.full_name, v.format_date(leave.open_date),
                                v.format_date(leave.close_date) or "відкритий", days, leave.diagnosis_code])
        report.summary = f"Листків: {len(leaves)}, днів непрацездатності: {total_days}"
        return report

    # ---------- експорт ----------
    @staticmethod
    def export_csv(report: Report, path: str) -> None:
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh, delimiter=";")
                writer.writerow([report.title])
                writer.writerow(report.headers)
                writer.writerows(report.rows)
                if report.summary:
                    writer.writerow([report.summary])
        except OSError as exc:
            raise StorageError(f"Не вдалося записати файл «{path}»: {exc}") from exc
