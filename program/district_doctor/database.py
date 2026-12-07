"""Пакет «Інтерфейс з базою даних».

Клас Database інкапсулює роботу з SQLite: створення схеми,
перетворення рядків таблиць в об'єкти предметної області і навпаки.
Решта системи не використовує SQL напряму.
"""
import sqlite3
from dataclasses import asdict, fields
from datetime import date
from typing import Iterable, List, Optional, Type

from . import models as m
from .errors import NotFoundError, StorageError

SCHEMA = """
CREATE TABLE IF NOT EXISTS doctor (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    last_name   TEXT NOT NULL,
    first_name  TEXT NOT NULL,
    middle_name TEXT NOT NULL DEFAULT '',
    specialty   TEXT NOT NULL DEFAULT 'Терапевт',
    phone       TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS district (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    number      INTEGER NOT NULL UNIQUE,
    doctor_id   INTEGER REFERENCES doctor(id) ON DELETE SET NULL,
    nurse       TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS address (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    district_id INTEGER NOT NULL REFERENCES district(id) ON DELETE CASCADE,
    street      TEXT NOT NULL,
    houses      TEXT NOT NULL DEFAULT '*'
);
CREATE TABLE IF NOT EXISTS diagnosis (
    code        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    chronic     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS patient (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    card_number TEXT NOT NULL UNIQUE,
    last_name   TEXT NOT NULL,
    first_name  TEXT NOT NULL,
    middle_name TEXT NOT NULL DEFAULT '',
    birth_date  TEXT NOT NULL,
    sex         TEXT NOT NULL CHECK (sex IN ('Ч','Ж')),
    street      TEXT NOT NULL,
    house       TEXT NOT NULL,
    apartment   TEXT NOT NULL DEFAULT '',
    phone       TEXT NOT NULL DEFAULT '',
    district_id INTEGER REFERENCES district(id),
    blood_group TEXT NOT NULL DEFAULT '',
    allergies   TEXT NOT NULL DEFAULT '',
    benefit     TEXT NOT NULL DEFAULT '',
    is_active   INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS visit (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id     INTEGER NOT NULL REFERENCES patient(id) ON DELETE CASCADE,
    doctor_id      INTEGER REFERENCES doctor(id),
    visit_date     TEXT NOT NULL,
    visit_type     TEXT NOT NULL CHECK (visit_type IN ('Прийом','Виклик')),
    status         TEXT NOT NULL CHECK (status IN ('Заплановано','Виконано','Скасовано')),
    complaints     TEXT NOT NULL DEFAULT '',
    diagnosis_code TEXT REFERENCES diagnosis(code),
    prescriptions  TEXT NOT NULL DEFAULT '',
    notes          TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS dispensary (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id     INTEGER NOT NULL REFERENCES patient(id) ON DELETE CASCADE,
    diagnosis_code TEXT NOT NULL REFERENCES diagnosis(code),
    start_date     TEXT NOT NULL,
    period_months  INTEGER NOT NULL DEFAULT 6,
    last_exam_date TEXT,
    end_date       TEXT,
    end_reason     TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sick_leave (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id     INTEGER NOT NULL REFERENCES patient(id) ON DELETE CASCADE,
    number         TEXT NOT NULL UNIQUE,
    open_date      TEXT NOT NULL,
    close_date     TEXT,
    diagnosis_code TEXT NOT NULL REFERENCES diagnosis(code)
);
CREATE INDEX IF NOT EXISTS ix_patient_district ON patient(district_id);
CREATE INDEX IF NOT EXISTS ix_visit_patient ON visit(patient_id);
CREATE INDEX IF NOT EXISTS ix_visit_date ON visit(visit_date);
"""

# Відповідність класів предметної області таблицям БД
TABLES = {
    m.Doctor: "doctor",
    m.District: "district",
    m.Address: "address",
    m.Diagnosis: "diagnosis",
    m.Patient: "patient",
    m.Visit: "visit",
    m.DispensaryRecord: "dispensary",
    m.SickLeave: "sick_leave",
}
DATE_FIELDS = {"birth_date", "visit_date", "start_date", "last_exam_date",
               "end_date", "open_date", "close_date"}
BOOL_FIELDS = {"chronic", "is_active"}


def _key_field(cls) -> str:
    return "code" if cls is m.Diagnosis else "id"


class Database:
    """Інтерфейс з базою даних SQLite."""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        try:
            self.conn = sqlite3.connect(path)
        except sqlite3.Error as exc:
            raise StorageError(f"Неможливо відкрити базу даних «{path}»: {exc}") from exc
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        # Вбудована функція SQLite lower() не перетворює кирилицю,
        # тому реєструємо власну функцію ulower() на основі str.lower().
        self.conn.create_function("ulower", 1, lambda s: s.lower() if isinstance(s, str) else s,
                                  deterministic=True)
        self.conn.executescript(SCHEMA)

    # ---------- службові перетворення ----------
    @staticmethod
    def _to_row(obj) -> dict:
        row = asdict(obj)
        for key, value in row.items():
            if isinstance(value, date):
                row[key] = value.isoformat()
            elif isinstance(value, bool):
                row[key] = int(value)
            elif key == "diagnosis_code" and value == "":
                row[key] = None
        return row

    @staticmethod
    def _from_row(cls, row: sqlite3.Row):
        data = {}
        names = {f.name for f in fields(cls)}
        for key in row.keys():
            if key not in names:
                continue
            value = row[key]
            if key in DATE_FIELDS and value:
                value = date.fromisoformat(value)
            elif key in BOOL_FIELDS:
                value = bool(value)
            elif key == "diagnosis_code" and value is None:
                value = ""
            data[key] = value
        return cls(**data)

    # ---------- загальні операції CRUD ----------
    def insert(self, obj):
        cls = type(obj)
        row = self._to_row(obj)
        if _key_field(cls) == "id":
            row.pop("id", None)
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        try:
            with self.conn:
                cur = self.conn.execute(f"INSERT INTO {TABLES[cls]} ({cols}) VALUES ({marks})",
                                        list(row.values()))
        except sqlite3.IntegrityError as exc:
            raise StorageError(f"Порушення цілісності даних: {exc}") from exc
        if _key_field(cls) == "id":
            obj.id = cur.lastrowid
        return obj

    def update(self, obj):
        cls = type(obj)
        key = _key_field(cls)
        row = self._to_row(obj)
        key_value = row.pop(key)
        sets = ", ".join(f"{c} = ?" for c in row)
        try:
            with self.conn:
                cur = self.conn.execute(f"UPDATE {TABLES[cls]} SET {sets} WHERE {key} = ?",
                                        list(row.values()) + [key_value])
        except sqlite3.IntegrityError as exc:
            raise StorageError(f"Порушення цілісності даних: {exc}") from exc
        if cur.rowcount == 0:
            raise NotFoundError(f"Запис {TABLES[cls]} #{key_value} не знайдено")
        return obj

    def delete(self, cls: Type, key_value) -> None:
        try:
            with self.conn:
                cur = self.conn.execute(f"DELETE FROM {TABLES[cls]} WHERE {_key_field(cls)} = ?",
                                        (key_value,))
        except sqlite3.IntegrityError as exc:
            raise StorageError(f"Запис використовується в інших таблицях: {exc}") from exc
        if cur.rowcount == 0:
            raise NotFoundError(f"Запис {TABLES[cls]} #{key_value} не знайдено")

    def get(self, cls: Type, key_value):
        row = self.conn.execute(f"SELECT * FROM {TABLES[cls]} WHERE {_key_field(cls)} = ?",
                                (key_value,)).fetchone()
        if row is None:
            raise NotFoundError(f"Запис {TABLES[cls]} #{key_value} не знайдено")
        return self._from_row(cls, row)

    def find(self, cls: Type, where: str = "", params: Iterable = (), order: str = "") -> List:
        sql = f"SELECT * FROM {TABLES[cls]}"
        if where:
            sql += f" WHERE {where}"
        if order:
            sql += f" ORDER BY {order}"
        return [self._from_row(cls, r) for r in self.conn.execute(sql, tuple(params))]

    def query(self, sql: str, params: Iterable = ()) -> List[sqlite3.Row]:
        """Довільний запит на читання (використовується модулем звітів)."""
        return list(self.conn.execute(sql, tuple(params)))

    def backup(self, target_path: str) -> None:
        """Резервна копія бази даних у файл."""
        try:
            dst = sqlite3.connect(target_path)
            with dst:
                self.conn.backup(dst)
            dst.close()
        except (sqlite3.Error, OSError) as exc:
            raise StorageError(f"Не вдалося створити резервну копію: {exc}") from exc

    def close(self) -> None:
        self.conn.close()

    def is_empty(self) -> bool:
        return self.conn.execute("SELECT COUNT(*) FROM doctor").fetchone()[0] == 0


