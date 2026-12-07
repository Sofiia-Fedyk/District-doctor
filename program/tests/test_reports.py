"""Тести модуля звітів (на демонстраційних даних)."""
import csv
import os
import tempfile
import unittest
from datetime import date

from district_doctor.database import Database
from district_doctor.errors import ValidationError
from district_doctor.seed import seed
from district_doctor.services import AppContext

TODAY = date(2026, 11, 23)


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = AppContext(Database(":memory:"))
        seed(cls.ctx)
        cls.r = cls.ctx.reports

    def test_district_patients(self):
        """ТК-41: список пацієнтів дільниці №1 містить лише її мешканців (8 осіб)"""
        d1 = self.ctx.refs.districts()[0]
        rep = self.r.district_patients(d1.id, TODAY)
        self.assertEqual(len(rep.rows), 8)
        self.assertEqual(rep.summary, "Всього пацієнтів: 8")

    def test_age_structure_totals(self):
        """ТК-42: сума вікових груп дорівнює загальній кількості пацієнтів"""
        rep = self.r.age_structure(None, TODAY)
        total = rep.rows[-1]
        self.assertEqual(total[3], 12)
        self.assertEqual(sum(r[3] for r in rep.rows[:-1]), 12)
        self.assertEqual(total[1] + total[2], 12)

    def test_morbidity(self):
        """ТК-43: захворюваність — J06.9 найчастіший діагноз, частки в сумі ≈100 %"""
        rep = self.r.morbidity("01.01.2026", "23.11.2026")
        self.assertEqual(rep.rows[0][0], "J06.9")
        self.assertEqual(rep.rows[0][3], 3)
        self.assertAlmostEqual(sum(r[5] for r in rep.rows), 100, delta=0.5)

    def test_period_validation(self):
        """ТК-44: початок періоду пізніше кінця — помилка введення"""
        with self.assertRaises(ValidationError):
            self.r.visits_journal("30.11.2026", "01.11.2026")

    def test_overdue_and_calls(self):
        """ТК-45: звіти про прострочені огляди (3) та невиконані виклики (2)"""
        self.assertEqual(len(self.r.dispensary_overdue(TODAY).rows), 3)
        self.assertEqual(len(self.r.active_calls().rows), 2)

    def test_doctor_workload(self):
        """ТК-46: навантаження лікаря Коваленко: 8 прийомів, 1 виклик, 1 скасований"""
        rows = {r[0]: r for r in self.r.doctor_workload("01.01.2026", "23.11.2026").rows}
        self.assertEqual(rows["Коваленко І."][1:], [8, 1, 1, 9])

    def test_export_csv(self):
        """ТК-47: експорт звіту у CSV (UTF-8, роздільник ';')"""
        rep = self.r.sick_leaves("01.10.2026", "31.10.2026")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.csv")
            self.r.export_csv(rep, path)
            with open(path, encoding="utf-8-sig") as fh:
                lines = list(csv.reader(fh, delimiter=";"))
        self.assertEqual(lines[1], rep.headers)
        self.assertEqual(len(lines), 2 + len(rep.rows) + 1)

    def test_build_dispatch(self):
        """ТК-48: всі звіти меню «Звіти» формуються без помилок"""
        for name in self.r.REPORTS:
            rep = self.r.build(name, "01.01.2026", "23.11.2026", None, TODAY)
            self.assertTrue(rep.headers)


if __name__ == "__main__":
    unittest.main()
