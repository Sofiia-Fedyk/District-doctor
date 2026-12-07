"""Пакет «Інтерфейс користувача» (граничні класи).

Головне вікно АС «Дільничний лікар» побудоване на Tkinter/ttk.
Всі дії користувача передаються керуючим об'єктам (services.AppContext),
а помилки AppError показуються у вигляді повідомлень.
"""
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk

from . import models as m
from . import theme as th
from . import validators as v
from .errors import AppError
from .importer import KINDS, Importer
from .services import AppContext

APP_TITLE = "АС «Дільничний лікар»"


class FormDialog(tk.Toplevel):
    """Універсальне модальне вікно введення даних.

    fields — список кортежів (ключ, підпис, вид, значення_за_замовчуванням, варіанти),
    де вид: 'entry' | 'combo' | 'text' | 'check'.
    Після закриття кнопкою «Зберегти» результат доступний у self.result (dict).
    """

    def __init__(self, parent, title, fields, on_submit=None):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.result = None
        self.on_submit = on_submit
        self.widgets = {}
        self.configure(bg=th.CARD)
        frame = ttk.Frame(self, padding=(20, 16))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=title, style="Section.TLabel").grid(row=0, column=0, columnspan=2, sticky="w",
                                                                 pady=(0, 10))
        for row, (key, label, kind, default, options) in enumerate(fields, start=1):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="nw", padx=(0, 12), pady=5)
            if kind == "combo":
                widget = ttk.Combobox(frame, values=options, width=38, state="readonly" if options else "normal")
                widget.set(default or "")
            elif kind == "text":
                widget = tk.Text(frame, width=40, height=3, padx=8, pady=6)
                widget.insert("1.0", default or "")
            elif kind == "check":
                var = tk.BooleanVar(value=bool(default))
                widget = ttk.Checkbutton(frame, variable=var)
                widget.var = var
            else:
                widget = ttk.Entry(frame, width=41)
                widget.insert(0, "" if default is None else str(default))
            widget.grid(row=row, column=1, sticky="we", pady=5)
            self.widgets[key] = (kind, widget)
        buttons = ttk.Frame(frame)
        buttons.grid(row=len(fields) + 1, column=0, columnspan=2, pady=(14, 0), sticky="e")
        ttk.Button(buttons, text="Скасувати", command=self.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Зберегти", style="Accent.TButton", command=self._submit).pack(side="left")
        self.bind("<Return>", lambda e: self._submit() if not isinstance(e.widget, tk.Text) else None)
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def values(self) -> dict:
        data = {}
        for key, (kind, widget) in self.widgets.items():
            if kind == "text":
                data[key] = widget.get("1.0", "end").strip()
            elif kind == "check":
                data[key] = widget.var.get()
            else:
                data[key] = widget.get().strip()
        return data

    def _submit(self):
        data = self.values()
        if self.on_submit:
            try:
                self.on_submit(data)
            except AppError as exc:
                messagebox.showerror("Помилка введення", str(exc), parent=self)
                return
        self.result = data
        self.destroy()


def make_tree(parent, columns, widths=None, height=10):
    """Таблиця ttk.Treeview зі смугою прокрутки."""
    frame = ttk.Frame(parent, style="Table.TFrame")
    tree = ttk.Treeview(frame, columns=columns, show="headings", height=height, selectmode="browse")
    tree.tag_configure("odd", background=th.OASE_LIGHT)
    tree.tag_configure("even", background="white")
    tree.tag_configure("overdue", background=th.OVERDUE_BG, foreground=th.OVERDUE_FG)
    for i, col in enumerate(columns):
        tree.heading(col, text=col)
        tree.column(col, width=(widths[i] if widths else 110), anchor="w")
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y", padx=(4, 0))
    return frame, tree


def fill_tree(tree, rows, ids=None):
    tree.delete(*tree.get_children())
    for i, row in enumerate(rows):
        tree.insert("", "end", iid=str(ids[i]) if ids else None, values=row,
                    tags=("odd" if i % 2 else "even",))


class MainWindow(tk.Tk):
    """Головне вікно програми."""

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.title(APP_TITLE)
        self.geometry("1280x740")
        self.minsize(960, 580)
        th.apply(self)
        self._build_menu()
        self._build_header()
        self.status = tk.StringVar(value="Готово")
        tk.Label(self, textvariable=self.status, anchor="w", bg=th.PATINA, fg=th.OASE, font=th.FONT,
                 padx=16, pady=5).pack(fill="x", side="bottom")
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=16, pady=(10, 12))
        self.tabs = {}
        for name, builder in [("Пацієнти", self._tab_patients), ("Прийоми та виклики", self._tab_visits),
                              ("Диспансерний облік", self._tab_dispensary),
                              ("Листки непрацездатності", self._tab_sick), ("Звіти", self._tab_reports),
                              ("Довідники", self._tab_refs)]:
            frame = ttk.Frame(self.notebook, padding=(16, 14))
            self.notebook.add(frame, text=name)
            builder(frame)
            self.tabs[name] = frame
        self.notebook.bind("<<NotebookTabChanged>>", lambda e: self.refresh_all())
        self.refresh_all()

    def _build_header(self):
        """Шапка вікна: назва системи на тлі Patina та латунна смуга."""
        header = tk.Frame(self, bg=th.PATINA, padx=22, pady=12)
        header.pack(fill="x")
        tk.Label(header, text="АС «Дільничний лікар»", bg=th.PATINA, fg="white",
                 font=th.FONT_TITLE).pack(side="left")
        tk.Label(header, text="  робоче місце дільничного лікаря-терапевта", bg=th.PATINA, fg=th.CURCUMA,
                 font=th.FONT_SUBTITLE).pack(side="left", pady=(10, 0))
        months = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня",
                  "жовтня", "листопада", "грудня"]
        today = date.today()
        tk.Label(header, text=f"{today.day} {months[today.month - 1]} {today.year}", bg=th.PATINA,
                 fg=th.OASE, font=th.FONT_BOLD).pack(side="right")
        tk.Frame(self, bg=th.CURCUMA, height=4).pack(fill="x")

    # ---------- службові ----------
    def safe(self, action, success_msg=None):
        """Виконує дію, перехоплюючи помилки системи (обробка виключень)."""
        try:
            result = action()
        except AppError as exc:
            messagebox.showerror("Помилка", str(exc), parent=self)
            self.status.set("Помилка: " + str(exc))
            return None
        if success_msg:
            self.status.set(success_msg)
        self.refresh_all()
        return result

    def _patient_choices(self):
        return [f"{p.id}: {p.full_name} ({p.card_number})" for p in self.ctx.patients.search()]

    def _diag_choices(self):
        return [f"{d.code} {d.name}" for d in self.ctx.refs.diagnoses()]

    @staticmethod
    def _id_from(choice):
        if not choice:
            return None
        return int(choice.split(":", 1)[0])

    @staticmethod
    def _code_from(choice):
        return choice.split(" ", 1)[0] if choice else ""

    def _district_choices(self):
        return ["Всі"] + [f"{d.number}" for d in self.ctx.refs.districts()]

    def _district_id(self, number_text):
        for d in self.ctx.refs.districts():
            if str(d.number) == number_text:
                return d.id
        return None

    def _selected(self, tree):
        sel = tree.selection()
        if not sel:
            messagebox.showinfo(APP_TITLE, "Спочатку виберіть запис у таблиці", parent=self)
            return None
        return int(sel[0])

    # ---------- меню ----------
    def _build_menu(self):
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=False)
        import_menu = tk.Menu(file_menu, tearoff=False)
        for i, (kind, (title, _)) in enumerate(KINDS.items(), 1):
            import_menu.add_command(label=f"{i}. {title}…", command=lambda k=kind: self._import(k))
        file_menu.add_cascade(label="Імпорт з CSV", menu=import_menu)
        file_menu.add_separator()
        file_menu.add_command(label="Резервна копія бази даних…", command=self._backup)
        file_menu.add_separator()
        file_menu.add_command(label="Вихід", command=self.destroy)
        menu.add_cascade(label="Файл", menu=file_menu)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label="Довідка", command=self._help)
        help_menu.add_command(label="Про програму", command=lambda: messagebox.showinfo(
            "Про програму", f"{APP_TITLE}\nВерсія 1.0\nАвтоматизоване робоче місце дільничного лікаря-терапевта."))
        menu.add_cascade(label="Довідка", menu=help_menu)
        self.config(menu=menu)

    def _import(self, kind):
        """Імпорт даних вибраного виду з CSV-файлу (кожен рядок перевіряється як при ручному введенні)."""
        path = filedialog.askopenfilename(title=f"Імпорт: {KINDS[kind][0]}",
                                          filetypes=[("CSV-файли", "*.csv"), ("Усі файли", "*.*")])
        if not path:
            return
        result = self.safe(lambda: Importer(self.ctx).import_file(kind, path))
        if result is None:
            return
        show = messagebox.showwarning if result.errors else messagebox.showinfo
        show("Імпорт з CSV", result.summary(), parent=self)
        self.status.set(f"Імпорт «{KINDS[kind][0]}»: додано {result.added}, помилок {len(result.errors)}")

    def _backup(self):
        path = filedialog.asksaveasfilename(defaultextension=".db", filetypes=[("База SQLite", "*.db")],
                                            initialfile=f"backup_{date.today():%Y%m%d}.db")
        if path:
            self.safe(lambda: self.ctx.db.backup(path), f"Резервну копію збережено: {path}")

    def _help(self):
        messagebox.showinfo("Довідка", (
            "Пацієнти — реєстр населення дільниці; дільниця визначається за адресою автоматично.\n"
            "Прийоми та виклики — облік прийомів у поліклініці та викликів додому.\n"
            "Диспансерний облік — хронічні хворі та планові огляди.\n"
            "Листки непрацездатності — відкриття і закриття ЕЛН.\n"
            "Звіти — формування звітів і експорт у CSV.\n"
            "Дати вводяться у форматі ДД.ММ.РРРР."))

    # ---------- вкладка «Пацієнти» ----------
    def _tab_patients(self, tab):
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 12))
        ttk.Label(bar, text="Пошук:").pack(side="left")
        self.p_search = ttk.Entry(bar, width=22)
        self.p_search.pack(side="left", padx=4)
        self.p_search.bind("<KeyRelease>", lambda e: self.refresh_patients())
        ttk.Label(bar, text="Дільниця:").pack(side="left", padx=(10, 0))
        self.p_district = ttk.Combobox(bar, width=6, state="readonly")
        self.p_district.pack(side="left", padx=4)
        self.p_district.bind("<<ComboboxSelected>>", lambda e: self.refresh_patients())
        for text, cmd, st in [("Медична карта", self._patient_card, "TButton"),
                              ("Вибуття", self._patient_deregister, "Warn.TButton"),
                              ("Редагувати", self._patient_edit, "TButton"),
                              ("Додати", self._patient_add, "Accent.TButton")]:
            ttk.Button(bar, text=text, command=cmd, style=st).pack(side="right", padx=(6, 0))
        cols = ("Мед. карта", "ПІБ", "Дата народж.", "Вік", "Стать", "Адреса", "Телефон", "Дільниця")
        frame, self.p_tree = make_tree(tab, cols, [80, 230, 95, 45, 50, 230, 120, 70])
        frame.pack(fill="both", expand=True)
        self.p_tree.bind("<Double-1>", lambda e: self._patient_card())

    def refresh_patients(self):
        if not self.p_district.get():
            self.p_district["values"] = self._district_choices()
            self.p_district.set("Всі")
        district_id = self._district_id(self.p_district.get())
        patients = self.ctx.patients.search(self.p_search.get(), district_id)
        numbers = {d.id: d.number for d in self.ctx.refs.districts()}
        fill_tree(self.p_tree, [(p.card_number, p.full_name, v.format_date(p.birth_date), p.age(), p.sex,
                                 p.address, p.phone, numbers.get(p.district_id, "")) for p in patients],
                  [p.id for p in patients])
        self.status.set(f"Пацієнтів: {len(patients)}")

    def _patient_fields(self, p=None):
        return [("card_number", "Номер мед. карти*", "entry", p and p.card_number, None),
                ("last_name", "Прізвище*", "entry", p and p.last_name, None),
                ("first_name", "Ім'я*", "entry", p and p.first_name, None),
                ("middle_name", "По батькові", "entry", p and p.middle_name, None),
                ("birth_date", "Дата народження*", "entry", p and v.format_date(p.birth_date), None),
                ("sex", "Стать*", "combo", p and p.sex, list(m.SEXES)),
                ("street", "Вулиця*", "entry", p and p.street, None),
                ("house", "Будинок*", "entry", p and p.house, None),
                ("apartment", "Квартира", "entry", p and p.apartment, None),
                ("phone", "Телефон", "entry", p and p.phone, None),
                ("blood_group", "Група крові", "combo", p and p.blood_group, list(m.BLOOD_GROUPS)),
                ("allergies", "Алергії", "text", p and p.allergies, None),
                ("benefit", "Пільгова категорія", "entry", p and p.benefit, None)]

    def _patient_add(self):
        def submit(data):
            self.ctx.patients.register(m.Patient(**data))
        FormDialog(self, "Новий пацієнт", self._patient_fields(), submit).wait_window()
        self.refresh_all()

    def _patient_edit(self):
        pid = self._selected(self.p_tree)
        if pid is None:
            return
        old = self.ctx.patients.get(pid)

        def submit(data):
            self.ctx.patients.update(m.Patient(id=pid, district_id=None, is_active=old.is_active, **data))
        FormDialog(self, "Редагування пацієнта", self._patient_fields(old), submit).wait_window()
        self.refresh_all()

    def _patient_deregister(self):
        pid = self._selected(self.p_tree)
        if pid and messagebox.askyesno(APP_TITLE, "Зняти пацієнта з обліку дільниці?", parent=self):
            self.safe(lambda: self.ctx.patients.deregister(pid), "Пацієнта знято з обліку")

    def _patient_card(self):
        pid = self._selected(self.p_tree)
        if pid is None:
            return
        card = self.ctx.patients.medical_card(pid)
        p = card["patient"]
        win = tk.Toplevel(self)
        win.title(f"Медична карта №{p.card_number} — {p.full_name}")
        win.geometry("820x520")
        info = (f"Дата народження: {v.format_date(p.birth_date)} ({p.age()} р.), стать {p.sex}\n"
                f"Адреса: {p.address}; тел.: {p.phone or '—'}; група крові: {p.blood_group or '—'}\n"
                f"Алергії: {p.allergies or 'не виявлено'}; пільги: {p.benefit or '—'}")
        win.configure(bg=th.CARD)
        ttk.Label(win, text=p.full_name, style="Section.TLabel", padding=(16, 12, 16, 0)).pack(fill="x")
        ttk.Label(win, text=info, padding=(16, 4, 16, 8), justify="left").pack(fill="x")
        nb = ttk.Notebook(win, style="Inner.TNotebook")
        nb.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        for title, cols, rows in [
            ("Відвідування", ("Дата", "Тип", "Стан", "Скарги", "Діагноз", "Призначення"),
             [(v.format_date(x.visit_date), x.visit_type, x.status, x.complaints, x.diagnosis_code,
               x.prescriptions) for x in card["visits"]]),
            ("Диспансерний облік", ("Діагноз", "З", "Періодичність", "Останній огляд", "Наступний", "Знято"),
             [(r.diagnosis_code, v.format_date(r.start_date), f"{r.period_months} міс.",
               v.format_date(r.last_exam_date), v.format_date(r.next_exam_date()) if r.is_active else "",
               v.format_date(r.end_date)) for r in card["dispensary"]]),
            ("Листки непрацездатності", ("Номер", "Відкрито", "Закрито", "Днів", "Діагноз"),
             [(s.number, v.format_date(s.open_date), v.format_date(s.close_date), s.duration_days(),
               s.diagnosis_code) for s in card["sick_leaves"]])]:
            frame = ttk.Frame(nb, padding=8)
            nb.add(frame, text=title)
            tframe, tree = make_tree(frame, cols, [110] * len(cols), height=12)
            tframe.pack(fill="both", expand=True)
            fill_tree(tree, rows)

    # ---------- вкладка «Прийоми та виклики» ----------
    def _tab_visits(self, tab):
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 12))
        ttk.Label(bar, text="Тип:").pack(side="left")
        self.v_type = ttk.Combobox(bar, values=["Всі", "Прийом", "Виклик"], width=8, state="readonly")
        self.v_type.set("Всі")
        self.v_type.pack(side="left", padx=4)
        ttk.Label(bar, text="Стан:").pack(side="left")
        self.v_status = ttk.Combobox(bar, values=["Всі"] + list(m.VISIT_STATUSES), width=12, state="readonly")
        self.v_status.set("Всі")
        self.v_status.pack(side="left", padx=4)
        for w in (self.v_type, self.v_status):
            w.bind("<<ComboboxSelected>>", lambda e: self.refresh_visits())
        for text, cmd, st in [("Скасувати виклик", self._call_cancel, "Warn.TButton"),
                              ("Виконати виклик", self._call_complete, "TButton"),
                              ("Новий виклик", self._call_add, "Accent.TButton"),
                              ("Новий прийом", self._appointment_add, "Accent.TButton")]:
            ttk.Button(bar, text=text, command=cmd, style=st).pack(side="right", padx=(6, 0))
        cols = ("Дата", "Тип", "Стан", "Пацієнт", "Скарги", "Діагноз", "Призначення")
        frame, self.v_tree = make_tree(tab, cols, [85, 65, 95, 180, 220, 70, 260])
        frame.pack(fill="both", expand=True)

    def refresh_visits(self):
        vtype = "" if self.v_type.get() == "Всі" else self.v_type.get()
        status = "" if self.v_status.get() == "Всі" else self.v_status.get()
        visits = self.ctx.visits.list(visit_type=vtype, status=status)
        names = {p.id: p.full_name for p in self.ctx.patients.search(active_only=False)}
        fill_tree(self.v_tree, [(v.format_date(x.visit_date), x.visit_type, x.status, names.get(x.patient_id, ""),
                                 x.complaints, x.diagnosis_code, x.prescriptions) for x in visits],
                  [x.id for x in visits])

    def _appointment_add(self):
        fields = [("patient", "Пацієнт*", "combo", "", self._patient_choices()),
                  ("visit_date", "Дата прийому*", "entry", v.format_date(date.today()), None),
                  ("complaints", "Скарги", "text", "", None),
                  ("diagnosis", "Діагноз (МКХ-10)*", "combo", "", self._diag_choices()),
                  ("prescriptions", "Призначення", "text", "", None)]

        def submit(d):
            self.ctx.visits.register_appointment(m.Visit(self._id_from(d["patient"]), d["visit_date"], "Прийом",
                                                         complaints=d["complaints"],
                                                         diagnosis_code=self._code_from(d["diagnosis"]),
                                                         prescriptions=d["prescriptions"]))
        FormDialog(self, "Новий прийом", fields, submit).wait_window()
        self.refresh_all()

    def _call_add(self):
        fields = [("patient", "Пацієнт*", "combo", "", self._patient_choices()),
                  ("visit_date", "Дата виклику*", "entry", v.format_date(date.today()), None),
                  ("complaints", "Причина виклику*", "text", "", None)]

        def submit(d):
            self.ctx.visits.register_call(m.Visit(self._id_from(d["patient"]), d["visit_date"], "Виклик",
                                                  complaints=d["complaints"]))
        FormDialog(self, "Новий виклик додому", fields, submit).wait_window()
        self.refresh_all()

    def _call_complete(self):
        vid = self._selected(self.v_tree)
        if vid is None:
            return
        fields = [("diagnosis", "Діагноз (МКХ-10)*", "combo", "", self._diag_choices()),
                  ("prescriptions", "Призначення", "text", "", None),
                  ("notes", "Примітки", "text", "", None)]

        def submit(d):
            self.ctx.visits.complete_call(vid, self._code_from(d["diagnosis"]), d["prescriptions"], d["notes"])
        FormDialog(self, "Результат обслуговування виклику", fields, submit).wait_window()
        self.refresh_all()

    def _call_cancel(self):
        vid = self._selected(self.v_tree)
        if vid is None:
            return
        FormDialog(self, "Скасування виклику", [("reason", "Причина*", "text", "", None)],
                   lambda d: self.ctx.visits.cancel_call(vid, d["reason"])).wait_window()
        self.refresh_all()

    # ---------- вкладка «Диспансерний облік» ----------
    def _tab_dispensary(self, tab):
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 12))
        self.d_overdue = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Лише прострочені огляди", variable=self.d_overdue,
                        command=self.refresh_dispensary).pack(side="left")
        for text, cmd, st in [("Зняти з обліку", self._disp_remove, "Warn.TButton"),
                              ("Огляд проведено", self._disp_exam, "TButton"),
                              ("Взяти на облік", self._disp_add, "Accent.TButton")]:
            ttk.Button(bar, text=text, command=cmd, style=st).pack(side="right", padx=(6, 0))
        cols = ("Пацієнт", "Діагноз", "На обліку з", "Періодичність", "Останній огляд", "Наступний огляд", "Стан")
        frame, self.d_tree = make_tree(tab, cols, [220, 260, 95, 95, 110, 115, 110])
        frame.pack(fill="both", expand=True)

    def refresh_dispensary(self):
        records = self.ctx.dispensary.overdue() if self.d_overdue.get() else self.ctx.dispensary.list()
        names = {p.id: p.full_name for p in self.ctx.patients.search(active_only=False)}
        diags = {d.code: d.name for d in self.ctx.refs.diagnoses()}
        self.d_tree.delete(*self.d_tree.get_children())
        for i, r in enumerate(records):
            overdue = r.is_overdue()
            stripe = "odd" if i % 2 else "even"
            self.d_tree.insert("", "end", iid=str(r.id), tags=("overdue",) if overdue else (stripe,), values=(
                names.get(r.patient_id, ""), f"{r.diagnosis_code} {diags.get(r.diagnosis_code, '')}",
                v.format_date(r.start_date), f"{r.period_months} міс.", v.format_date(r.last_exam_date),
                v.format_date(r.next_exam_date()), "ПРОСТРОЧЕНО" if overdue else "за планом"))

    def _disp_add(self):
        fields = [("patient", "Пацієнт*", "combo", "", self._patient_choices()),
                  ("diagnosis", "Діагноз*", "combo", "",
                   [f"{d.code} {d.name}" for d in self.ctx.refs.diagnoses() if d.chronic]),
                  ("start_date", "Дата взяття*", "entry", v.format_date(date.today()), None),
                  ("period", "Огляд кожні (міс.)*", "entry", "6", None)]

        def submit(d):
            self.ctx.dispensary.register(m.DispensaryRecord(self._id_from(d["patient"]),
                                                            self._code_from(d["diagnosis"]),
                                                            d["start_date"], d["period"]))
        FormDialog(self, "Взяття на диспансерний облік", fields, submit).wait_window()
        self.refresh_all()

    def _disp_exam(self):
        rid = self._selected(self.d_tree)
        if rid is None:
            return
        FormDialog(self, "Плановий огляд", [("date", "Дата огляду*", "entry", v.format_date(date.today()), None)],
                   lambda d: self.ctx.dispensary.record_exam(rid, d["date"])).wait_window()
        self.refresh_all()

    def _disp_remove(self):
        rid = self._selected(self.d_tree)
        if rid is None:
            return
        FormDialog(self, "Зняття з диспансерного обліку",
                   [("date", "Дата зняття*", "entry", v.format_date(date.today()), None),
                    ("reason", "Причина*", "combo", "", ["Одужання", "Вибуття з дільниці", "Смерть", "Інше"])],
                   lambda d: self.ctx.dispensary.remove(rid, d["date"], d["reason"])).wait_window()
        self.refresh_all()

    # ---------- вкладка «Листки непрацездатності» ----------
    def _tab_sick(self, tab):
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 12))
        self.s_open = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Лише відкриті", variable=self.s_open,
                        command=self.refresh_sick).pack(side="left")
        ttk.Button(bar, text="Закрити листок", command=self._sick_close).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Відкрити листок", command=self._sick_open,
                   style="Accent.TButton").pack(side="right", padx=(6, 0))
        cols = ("Номер", "Пацієнт", "Відкрито", "Закрито", "Днів", "Діагноз")
        frame, self.s_tree = make_tree(tab, cols, [150, 250, 100, 100, 60, 300])
        frame.pack(fill="both", expand=True)

    def refresh_sick(self):
        leaves = self.ctx.sick_leaves.list(self.s_open.get())
        names = {p.id: p.full_name for p in self.ctx.patients.search(active_only=False)}
        diags = {d.code: d.name for d in self.ctx.refs.diagnoses()}
        fill_tree(self.s_tree, [(s.number, names.get(s.patient_id, ""), v.format_date(s.open_date),
                                 v.format_date(s.close_date) or "відкритий", s.duration_days(),
                                 f"{s.diagnosis_code} {diags.get(s.diagnosis_code, '')}") for s in leaves],
                  [s.id for s in leaves])

    def _sick_open(self):
        fields = [("patient", "Пацієнт*", "combo", "", self._patient_choices()),
                  ("number", "Номер ЕЛН*", "entry", "ЕЛН-", None),
                  ("open_date", "Дата відкриття*", "entry", v.format_date(date.today()), None),
                  ("diagnosis", "Діагноз*", "combo", "", self._diag_choices())]

        def submit(d):
            self.ctx.sick_leaves.open(m.SickLeave(self._id_from(d["patient"]), d["number"], d["open_date"],
                                                  self._code_from(d["diagnosis"])))
        FormDialog(self, "Відкриття листка непрацездатності", fields, submit).wait_window()
        self.refresh_all()

    def _sick_close(self):
        sid = self._selected(self.s_tree)
        if sid is None:
            return
        FormDialog(self, "Закриття листка", [("date", "Дата закриття*", "entry", v.format_date(date.today()), None)],
                   lambda d: self.ctx.sick_leaves.close(sid, d["date"])).wait_window()
        self.refresh_all()

    # ---------- вкладка «Звіти» ----------
    def _tab_reports(self, tab):
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 12))
        ttk.Label(bar, text="Звіт:").pack(side="left")
        self.r_name = ttk.Combobox(bar, values=list(self.ctx.reports.REPORTS), width=40, state="readonly")
        self.r_name.current(0)
        self.r_name.pack(side="left", padx=4)
        ttk.Label(bar, text="з").pack(side="left")
        self.r_from = ttk.Entry(bar, width=11)
        self.r_from.insert(0, v.format_date(date(date.today().year, 1, 1)))
        self.r_from.pack(side="left", padx=2)
        ttk.Label(bar, text="по").pack(side="left")
        self.r_to = ttk.Entry(bar, width=11)
        self.r_to.insert(0, v.format_date(date.today()))
        self.r_to.pack(side="left", padx=2)
        ttk.Label(bar, text="Дільниця:").pack(side="left", padx=(8, 0))
        self.r_district = ttk.Combobox(bar, width=5, state="readonly")
        self.r_district.pack(side="left", padx=2)
        ttk.Button(bar, text="Експорт CSV", command=self._report_export).pack(side="right", padx=(6, 0))
        ttk.Button(bar, text="Сформувати", command=self._report_build,
                   style="Accent.TButton").pack(side="right", padx=(6, 0))
        self.r_title = tk.StringVar()
        ttk.Label(tab, textvariable=self.r_title, style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        self.r_frame = ttk.Frame(tab)
        self.r_frame.pack(fill="both", expand=True)
        self.r_summary = tk.StringVar()
        ttk.Label(tab, textvariable=self.r_summary, style="Muted.TLabel").pack(anchor="w", pady=(6, 0))
        self.r_report = None

    def _report_build(self):
        report = self.safe(lambda: self.ctx.reports.build(
            self.r_name.get(), self.r_from.get(), self.r_to.get(), self._district_id(self.r_district.get())))
        if report is None:
            return
        self.r_report = report
        for child in self.r_frame.winfo_children():
            child.destroy()
        # ширина колонки — за найдовшим значенням (у межах 60..330 пікселів)
        widths = [min(330, max(60, 8 * max([len(str(h))] + [len(str(r[i])) for r in report.rows])))
                  for i, h in enumerate(report.headers)]
        frame, tree = make_tree(self.r_frame, report.headers, widths)
        frame.pack(fill="both", expand=True)
        fill_tree(tree, report.rows)
        self.r_title.set(report.title)
        self.r_summary.set(report.summary)

    def _report_export(self):
        if not self.r_report:
            messagebox.showinfo(APP_TITLE, "Спочатку сформуйте звіт", parent=self)
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if path:
            self.safe(lambda: self.ctx.reports.export_csv(self.r_report, path), f"Звіт збережено у {path}")

    # ---------- вкладка «Довідники» ----------
    def _tab_refs(self, tab):
        left = ttk.LabelFrame(tab, text="Дільниці та адреси")
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        frame, self.a_tree = make_tree(left, ("Дільниця", "Лікар", "Медсестра", "Вулиця", "Будинки"),
                                       [65, 120, 100, 120, 80])
        frame.pack(fill="both", expand=True)
        lbar = ttk.Frame(left)
        lbar.pack(anchor="e", pady=(8, 0))
        ttk.Button(lbar, text="Додати лікаря", command=self._doctor_add).pack(side="left", padx=2)
        ttk.Button(lbar, text="Додати дільницю", command=self._district_add).pack(side="left", padx=2)
        ttk.Button(lbar, text="Додати адресу", command=self._address_add,
                   style="Accent.TButton").pack(side="left", padx=2)
        right = ttk.LabelFrame(tab, text="Діагнози МКХ-10")
        right.pack(side="left", fill="both", expand=True)
        frame, self.g_tree = make_tree(right, ("Код", "Назва", "Хронічне"), [60, 300, 70])
        frame.pack(fill="both", expand=True)
        ttk.Button(right, text="Додати діагноз", command=self._diag_add,
                   style="Accent.TButton").pack(anchor="e", pady=(8, 0))

    def refresh_refs(self):
        districts = {d.id: d for d in self.ctx.refs.districts()}
        doctors = {d.id: d.short_name for d in self.ctx.refs.doctors()}
        rows = []
        for a in sorted(self.ctx.refs.addresses(), key=lambda a: (districts[a.district_id].number, a.street)):
            d = districts[a.district_id]
            rows.append((d.number, doctors.get(d.doctor_id, ""), d.nurse, a.street, a.houses))
        fill_tree(self.a_tree, rows)
        fill_tree(self.g_tree, [(d.code, d.name, "так" if d.chronic else "") for d in self.ctx.refs.diagnoses()])

    def _doctor_add(self):
        fields = [("last_name", "Прізвище*", "entry", "", None), ("first_name", "Ім'я*", "entry", "", None),
                  ("middle_name", "По батькові", "entry", "", None),
                  ("specialty", "Спеціальність*", "entry", "Терапевт дільничний", None),
                  ("phone", "Телефон", "entry", "", None)]
        FormDialog(self, "Новий лікар", fields,
                   lambda d: self.ctx.refs.add_doctor(m.Doctor(**d))).wait_window()
        self.refresh_all()

    def _district_add(self):
        doctors = self.ctx.refs.doctors()
        fields = [("number", "Номер дільниці*", "entry", "", None),
                  ("doctor", "Лікар", "combo", "", [f"{d.id}: {d.short_name}" for d in doctors]),
                  ("nurse", "Медична сестра", "entry", "", None), ("description", "Опис", "entry", "", None)]
        FormDialog(self, "Нова дільниця", fields, lambda d: self.ctx.refs.add_district(
            m.District(d["number"], self._id_from(d["doctor"]), d["nurse"], d["description"]))).wait_window()
        self.refresh_all()

    def _address_add(self):
        fields = [("district", "Дільниця №*", "combo", "", self._district_choices()[1:]),
                  ("street", "Вулиця*", "entry", "", None),
                  ("houses", "Будинки* (напр. 1-25, 31 або *)", "entry", "*", None)]
        FormDialog(self, "Нова адреса дільниці", fields, lambda d: self.ctx.refs.add_address(
            m.Address(self._district_id(d["district"]), d["street"], d["houses"]))).wait_window()
        self.refresh_all()

    def _diag_add(self):
        fields = [("code", "Код МКХ-10*", "entry", "", None), ("name", "Назва*", "entry", "", None),
                  ("chronic", "Хронічне захворювання", "check", False, None)]
        FormDialog(self, "Новий діагноз", fields, lambda d: self.ctx.refs.add_diagnosis(
            m.Diagnosis(d["code"], d["name"], d["chronic"]))).wait_window()
        self.refresh_all()

    def refresh_all(self):
        self.p_district["values"] = self._district_choices()
        self.r_district["values"] = ["Всі"] + self._district_choices()[1:]
        if not self.r_district.get():
            self.r_district.set("Всі")
        self.refresh_patients()
        self.refresh_visits()
        self.refresh_dispensary()
        self.refresh_sick()
        self.refresh_refs()
