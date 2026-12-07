"""Інтеграційні тести: керуючі об'єкти + база даних SQLite (у пам'яті)."""
import os
import tempfile
import unittest
from datetime import date

from district_doctor import models as m
from district_doctor.database import Database
from district_doctor.errors import BusinessRuleError, NotFoundError, StorageError, ValidationError
from district_doctor.services import AppContext

TODAY = date(2026, 11, 23)


class BaseCase(unittest.TestCase):
    """Тестове оточення: 1 лікар, 2 дільниці, адреси, 3 діагнози, 2 пацієнти."""

    def setUp(self):
        self.ctx = AppContext(Database(":memory:"))
        refs = self.ctx.refs
        self.doc = refs.add_doctor(m.Doctor("Коваленко", "Ірина", "Петрівна"))
        self.d1 = refs.add_district(m.District(1, self.doc.id))
        self.d2 = refs.add_district(m.District(2))
        refs.add_address(m.Address(self.d1.id, "Головна", "1-60"))
        refs.add_address(m.Address(self.d2.id, "Головна", "61-250"))
        refs.add_address(m.Address(self.d2.id, "Руська", "*"))
        for code, name, chronic in [("I10", "Гіпертензія", True), ("J06.9", "ГРВІ", False), ("E11", "Діабет", True)]:
            refs.add_diagnosis(m.Diagnosis(code, name, chronic))
        self.p1 = self.add_patient("0001", "Бондаренко", "Головна", "12")
        self.p2 = self.add_patient("0002", "Гнатюк", "Руська", "5", birth="02.11.1949", sex="Ж")

    def tearDown(self):
        self.ctx.db.close()

    def add_patient(self, card, last, street, house, birth="14.03.1958", sex="Ч"):
        return self.ctx.patients.register(m.Patient(card, last, "Тест", birth, sex, street, house), today=TODAY)


class PatientServiceTests(BaseCase):
    def test_district_assigned_by_address(self):
        """ТК-15: дільниця визначається автоматично за вулицею та номером будинку"""
        self.assertEqual(self.p1.district_id, self.d1.id)
        p = self.add_patient("0003", "Савчук", "Головна", "61")
        self.assertEqual(p.district_id, self.d2.id)
        self.assertEqual(self.p2.district_id, self.d2.id)

    def test_unserved_address_rejected(self):
        """ТК-16: реєстрація пацієнта з адресою, що не обслуговується, відхиляється"""
        with self.assertRaises(BusinessRuleError):
            self.add_patient("0003", "Савчук", "Невідома", "1")

    def test_duplicate_card_rejected(self):
        """ТК-17: повторний номер медичної карти відхиляється"""
        with self.assertRaises(BusinessRuleError):
            self.add_patient("0001", "Інший", "Головна", "1")

    def test_search(self):
        """ТК-18: пошук пацієнтів за частиною прізвища та фільтр за дільницею"""
        self.assertEqual([p.id for p in self.ctx.patients.search("бонд")], [self.p1.id])
        self.assertEqual([p.id for p in self.ctx.patients.search(district_id=self.d2.id)], [self.p2.id])

    def test_update_reassigns_district(self):
        """ТК-19: зміна адреси пацієнта змінює дільницю"""
        p = self.ctx.patients.get(self.p1.id)
        p.street, p.house, p.district_id = "Руська", "7", None
        self.ctx.patients.update(p, TODAY)
        self.assertEqual(self.ctx.patients.get(self.p1.id).district_id, self.d2.id)

    def test_deregister(self):
        """ТК-20: вибуття пацієнта — пацієнт зникає з активного реєстру, повторне вибуття заборонене"""
        self.ctx.patients.deregister(self.p1.id)
        self.assertNotIn(self.p1.id, [p.id for p in self.ctx.patients.search()])
        with self.assertRaises(BusinessRuleError):
            self.ctx.patients.deregister(self.p1.id)

    def test_deregister_blocked_by_open_sick_leave(self):
        """ТК-21: не можна зняти з обліку пацієнта з відкритим листком непрацездатності"""
        self.ctx.sick_leaves.open(m.SickLeave(self.p1.id, "ЕЛН-1", date(2026, 11, 20), "J06.9"), TODAY)
        with self.assertRaises(BusinessRuleError):
            self.ctx.patients.deregister(self.p1.id)

    def test_get_missing_patient(self):
        """ТК-22: звернення до неіснуючого пацієнта генерує NotFoundError"""
        with self.assertRaises(NotFoundError):
            self.ctx.patients.get(999)


class VisitServiceTests(BaseCase):
    def test_register_appointment(self):
        """ТК-23: прийом реєструється у стані «Виконано», лікар береться з дільниці"""
        v = self.ctx.visits.register_appointment(
            m.Visit(self.p1.id, "20.11.2026", "Прийом", complaints="Головний біль", diagnosis_code="I10"), TODAY)
        self.assertEqual(v.status, m.STATUS_DONE)
        self.assertEqual(v.doctor_id, self.doc.id)

    def test_appointment_requires_known_diagnosis(self):
        """ТК-24: прийом без діагнозу або з діагнозом поза довідником відхиляється"""
        with self.assertRaises(ValidationError):
            self.ctx.visits.register_appointment(m.Visit(self.p1.id, "20.11.2026", "Прийом"), TODAY)
        with self.assertRaises(ValidationError):
            self.ctx.visits.register_appointment(
                m.Visit(self.p1.id, "20.11.2026", "Прийом", diagnosis_code="Z99.9"), TODAY)

    def test_appointment_future_date(self):
        """ТК-25: прийом майбутньою датою відхиляється"""
        with self.assertRaises(ValidationError):
            self.ctx.visits.register_appointment(
                m.Visit(self.p1.id, "24.11.2026", "Прийом", diagnosis_code="I10"), TODAY)

    def test_call_lifecycle_complete(self):
        """ТК-26: виклик: Заплановано -> Виконано з діагнозом і призначеннями"""
        call = self.ctx.visits.register_call(m.Visit(self.p2.id, "23.11.2026", "Виклик", complaints="Тиск 180/100"))
        self.assertEqual(call.status, m.STATUS_PLANNED)
        done = self.ctx.visits.complete_call(call.id, "I10", "Каптоприл")
        self.assertEqual(done.status, m.STATUS_DONE)
        self.assertEqual(self.ctx.db.get(m.Visit, call.id).diagnosis_code, "I10")

    def test_call_cancel_and_forbidden_transition(self):
        """ТК-27: скасований виклик не можна виконати (недопустимий перехід станів)"""
        call = self.ctx.visits.register_call(m.Visit(self.p2.id, "23.11.2026", "Виклик", complaints="Слабкість"))
        self.ctx.visits.cancel_call(call.id, "Пацієнт прийшов сам")
        with self.assertRaises(BusinessRuleError):
            self.ctx.visits.complete_call(call.id, "I10")

    def test_call_without_complaints(self):
        """ТК-28: виклик без причини (скарг) відхиляється"""
        with self.assertRaises(ValidationError):
            self.ctx.visits.register_call(m.Visit(self.p2.id, "23.11.2026", "Виклик"))

    def test_visit_for_inactive_patient(self):
        """ТК-29: не можна зареєструвати відвідування пацієнта, знятого з обліку"""
        self.ctx.patients.deregister(self.p1.id)
        with self.assertRaises(BusinessRuleError):
            self.ctx.visits.register_call(m.Visit(self.p1.id, "23.11.2026", "Виклик", complaints="t"))

    def test_list_filters(self):
        """ТК-30: фільтрація журналу відвідувань за періодом, типом та станом"""
        self.ctx.visits.register_appointment(m.Visit(self.p1.id, "01.10.2026", "Прийом", diagnosis_code="I10"), TODAY)
        self.ctx.visits.register_call(m.Visit(self.p2.id, "23.11.2026", "Виклик", complaints="t"))
        self.assertEqual(len(self.ctx.visits.list("01.11.2026", "30.11.2026")), 1)
        self.assertEqual(len(self.ctx.visits.list(visit_type="Прийом")), 1)
        self.assertEqual(len(self.ctx.visits.list(status=m.STATUS_PLANNED)), 1)


class DispensaryAndSickLeaveTests(BaseCase):
    def test_dispensary_register_and_exam(self):
        """ТК-31: взяття на диспансерний облік і фіксація огляду переносить наступний огляд"""
        rec = self.ctx.dispensary.register(m.DispensaryRecord(self.p1.id, "I10", "01.02.2026", 6))
        self.assertEqual(rec.next_exam_date(), date(2026, 8, 1))
        self.assertEqual([r.id for r in self.ctx.dispensary.overdue(TODAY)], [rec.id])
        rec = self.ctx.dispensary.record_exam(rec.id, "20.11.2026")
        self.assertEqual(rec.next_exam_date(), date(2027, 5, 20))
        self.assertEqual(self.ctx.dispensary.overdue(TODAY), [])

    def test_dispensary_duplicate(self):
        """ТК-32: повторне взяття на облік з тим самим діагнозом заборонене"""
        self.ctx.dispensary.register(m.DispensaryRecord(self.p1.id, "I10", "01.02.2026", 6))
        with self.assertRaises(BusinessRuleError):
            self.ctx.dispensary.register(m.DispensaryRecord(self.p1.id, "I10", "01.03.2026", 6))

    def test_dispensary_remove(self):
        """ТК-33: зняття з диспансерного обліку; повторне зняття заборонене"""
        rec = self.ctx.dispensary.register(m.DispensaryRecord(self.p1.id, "I10", "01.02.2026", 6))
        self.ctx.dispensary.remove(rec.id, "01.11.2026", "Вибуття з дільниці")
        self.assertEqual(self.ctx.dispensary.list(), [])
        with self.assertRaises(BusinessRuleError):
            self.ctx.dispensary.remove(rec.id, "02.11.2026", "Інше")

    def test_dispensary_period_bounds(self):
        """ТК-34: періодичність оглядів поза межами 1..24 місяці відхиляється"""
        with self.assertRaises(ValidationError):
            self.ctx.dispensary.register(m.DispensaryRecord(self.p1.id, "I10", "01.02.2026", 0))
        with self.assertRaises(ValidationError):
            self.ctx.dispensary.register(m.DispensaryRecord(self.p1.id, "I10", "01.02.2026", 25))

    def test_sick_leave_open_close(self):
        """ТК-35: відкриття та закриття листка непрацездатності"""
        s = self.ctx.sick_leaves.open(m.SickLeave(self.p1.id, "ЕЛН-1", "10.11.2026", "J06.9"), TODAY)
        self.assertTrue(s.is_open)
        s = self.ctx.sick_leaves.close(s.id, "16.11.2026")
        self.assertEqual(s.duration_days(), 7)
        with self.assertRaises(BusinessRuleError):
            self.ctx.sick_leaves.close(s.id, "17.11.2026")

    def test_second_open_sick_leave(self):
        """ТК-36: другий відкритий листок для того самого пацієнта заборонений"""
        self.ctx.sick_leaves.open(m.SickLeave(self.p1.id, "ЕЛН-1", "10.11.2026", "J06.9"), TODAY)
        with self.assertRaises(BusinessRuleError):
            self.ctx.sick_leaves.open(m.SickLeave(self.p1.id, "ЕЛН-2", "12.11.2026", "J06.9"), TODAY)

    def test_sick_leave_minor(self):
        """ТК-37: листок непрацездатності не видається особі молодше 14 років"""
        child = self.add_patient("0009", "Дитина", "Руська", "1", birth="01.01.2015")
        with self.assertRaises(BusinessRuleError):
            self.ctx.sick_leaves.open(m.SickLeave(child.id, "ЕЛН-3", "10.11.2026", "J06.9"), TODAY)


class ReferenceAndStorageTests(BaseCase):
    def test_duplicate_district_and_diagnosis(self):
        """ТК-38: дублікати номера дільниці та коду діагнозу відхиляються"""
        with self.assertRaises(BusinessRuleError):
            self.ctx.refs.add_district(m.District(1))
        with self.assertRaises(BusinessRuleError):
            self.ctx.refs.add_diagnosis(m.Diagnosis("I10", "Дубль"))

    def test_storage_integrity(self):
        """ТК-39: СУБД блокує запис з посиланням на неіснуючого пацієнта (цілісність даних)"""
        with self.assertRaises(StorageError):
            self.ctx.db.insert(m.SickLeave(999, "X-1", date(2026, 1, 1), "I10"))

    def test_persistence_and_backup(self):
        """ТК-40: дані зберігаються у файлі БД і відновлюються з резервної копії"""
        with tempfile.TemporaryDirectory() as tmp:
            path, backup = os.path.join(tmp, "a.db"), os.path.join(tmp, "b.db")
            db = Database(path)
            ctx = AppContext(db)
            ctx.refs.add_diagnosis(m.Diagnosis("I10", "Гіпертензія", True))
            db.backup(backup)
            db.close()
            restored = Database(backup)
            self.assertEqual(restored.get(m.Diagnosis, "I10").name, "Гіпертензія")
            restored.close()


if __name__ == "__main__":
    unittest.main()
