"""Модульні тести: валідація даних і класи предметної області."""
import unittest
from datetime import date

from district_doctor import models as m
from district_doctor import validators as v
from district_doctor.errors import ValidationError


class ValidatorTests(unittest.TestCase):
    def test_parse_date_formats(self):
        """ТК-01: дата приймається у форматах ДД.ММ.РРРР та РРРР-ММ-ДД"""
        self.assertEqual(v.parse_date("05.03.2026"), date(2026, 3, 5))
        self.assertEqual(v.parse_date("2026-03-05"), date(2026, 3, 5))

    def test_parse_date_invalid(self):
        """ТК-02: неіснуюча дата 31.02.2026 та порожнє поле відхиляються"""
        with self.assertRaises(ValidationError):
            v.parse_date("31.02.2026")
        with self.assertRaises(ValidationError):
            v.parse_date("  ")

    def test_icd_code(self):
        """ТК-03: перевірка формату коду МКХ-10 (I10, j06.9 -> J06.9; 'ABC' — помилка)"""
        self.assertEqual(v.validate_icd("I10"), "I10")
        self.assertEqual(v.validate_icd("j06.9"), "J06.9")
        with self.assertRaises(ValidationError):
            v.validate_icd("ABC")

    def test_phone(self):
        """ТК-04: номер телефону: +380501234567 — коректний, '12ab' — помилка, порожній — допустимий"""
        self.assertEqual(v.validate_phone("+380501234567"), "+380501234567")
        self.assertEqual(v.validate_phone(""), "")
        with self.assertRaises(ValidationError):
            v.validate_phone("12ab")

    def test_age_boundary(self):
        """ТК-05: вік обчислюється в повних роках (день народження — граничне значення)"""
        self.assertEqual(v.age_on(date(2000, 11, 23), date(2026, 11, 22)), 25)
        self.assertEqual(v.age_on(date(2000, 11, 23), date(2026, 11, 23)), 26)

    def test_add_months_end_of_month(self):
        """ТК-06: додавання місяців до 31.08 дає останній день лютого (високосний рік)"""
        self.assertEqual(v.add_months(date(2027, 8, 31), 6), date(2028, 2, 29))
        self.assertEqual(v.add_months(date(2026, 11, 15), 3), date(2027, 2, 15))

    def test_house_ranges(self):
        """ТК-07: розбір переліку будинків дільниці '1-25, 31, 40-48' та '*'"""
        self.assertEqual(v.parse_house_ranges("1-25, 31, 40-48"), [(1, 25), (31, 31), (40, 48)])
        self.assertIsNone(v.parse_house_ranges("*"))
        self.assertTrue(v.house_in_spec("12А", "1-25"))
        self.assertTrue(v.house_in_spec("44/2", "40-48"))
        self.assertFalse(v.house_in_spec("26", "1-25, 31"))

    def test_house_ranges_invalid(self):
        """ТК-08: некоректний діапазон будинків '30-10' відхиляється"""
        with self.assertRaises(ValidationError):
            v.parse_house_ranges("30-10")


class ModelTests(unittest.TestCase):
    def make_patient(self, **kw):
        data = dict(card_number="1", last_name="Іваненко", first_name="Іван", birth_date="01.01.1980",
                    sex="Ч", street="Головна", house="1")
        data.update(kw)
        return m.Patient(**data)

    def test_patient_valid(self):
        """ТК-09: коректні дані пацієнта проходять перевірку, дата перетворюється у date"""
        p = self.make_patient()
        p.validate(date(2026, 11, 23))
        self.assertEqual(p.birth_date, date(1980, 1, 1))
        self.assertEqual(p.age(date(2026, 11, 23)), 46)

    def test_patient_future_birth(self):
        """ТК-10: дата народження в майбутньому відхиляється"""
        with self.assertRaises(ValidationError):
            self.make_patient(birth_date="01.01.2030").validate(date(2026, 11, 23))

    def test_patient_bad_name_and_sex(self):
        """ТК-11: прізвище з цифрами та невідома стать відхиляються"""
        with self.assertRaises(ValidationError):
            self.make_patient(last_name="Іван0в").validate()
        with self.assertRaises(ValidationError):
            self.make_patient(sex="X").validate()

    def test_visit_state_machine(self):
        """ТК-12: допустимі переходи станів відвідування (Заплановано -> Виконано/Скасовано)"""
        visit = m.Visit(1, date(2026, 11, 1), "Виклик", complaints="t")
        self.assertTrue(visit.can_change_to(m.STATUS_DONE))
        self.assertTrue(visit.can_change_to(m.STATUS_CANCELLED))
        visit.status = m.STATUS_DONE
        self.assertFalse(visit.can_change_to(m.STATUS_CANCELLED))

    def test_dispensary_next_exam_and_overdue(self):
        """ТК-13: дата наступного диспансерного огляду та ознака прострочення"""
        r = m.DispensaryRecord(1, "I10", date(2026, 1, 10), 6, date(2026, 3, 1))
        self.assertEqual(r.next_exam_date(), date(2026, 9, 1))
        self.assertTrue(r.is_overdue(date(2026, 9, 2)))
        self.assertFalse(r.is_overdue(date(2026, 9, 1)))

    def test_sick_leave_duration(self):
        """ТК-14: тривалість листка непрацездатності включає день відкриття і закриття"""
        s = m.SickLeave(1, "N1", date(2026, 10, 2), "J06.9", date(2026, 10, 8))
        self.assertEqual(s.duration_days(), 7)
        with self.assertRaises(ValidationError):
            m.SickLeave(1, "N1", date(2026, 10, 2), "J06.9", date(2026, 10, 1)).validate()


if __name__ == "__main__":
    unittest.main()
