"""Пакет «Бібліотека інтерфейсних елементів» — візуальна тема програми.

Палітра: яскравий трав'янисто-зелений, рожевий + латунний.
Заокруглені кнопки, поля введення, вкладки, картки та смуги прокрутки
малюються як згладжені зображення (без сторонніх бібліотек) і підключаються
до ttk як елементи типу «image».
"""
import tkinter as tk
from tkinter import ttk

# ---------- палітра ----------
GRENADIN = "#E27F79"   # акцент (основні дії)
GRENADIN_DARK = "#CF6A64"
CAMEO = "#F2B6A8"      # попереджувальні дії
CAMEO_DARK = "#E9A091"
PAPAYA = "#F3C9B1"     # підсвічування
MOOS = "#B4B5A7"       # рамки, неактивні елементи
OASE = "#C9D5BD"       # другорядні кнопки, смуги таблиць
OASE_LIGHT = "#EEF2E8"
MALACHIT = "#70957C"   # наведення, виділення
PATINA = "#1F4D48"     # заголовки, основний текст
CURCUMA = "#E5D18E"    # латунний акцент

BG = "#F5F0E8"         # тло вікна
CARD = "#FFFDF9"       # тло карток
TEXT = "#24413D"
TEXT_MUTED = "#6B7A72"
OVERDUE_BG = "#FBE4DE"
OVERDUE_FG = "#B4473F"

FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI Light", 20)
FONT_SUBTITLE = ("Segoe UI", 10, "bold")
FONT_SECTION = ("Segoe UI Semibold", 12)

_images = []  # тримаємо посилання, щоб зображення не знищив збирач сміття


def _rgb(color):
    color = {"white": "#FFFFFF"}.get(color, color).lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _coverage(x, y, w, h, r, corners):
    """Частка пікселя (x, y), що потрапляє в заокруглений прямокутник (згладжування)."""
    px, py = x + 0.5, y + 0.5
    cx = cy = None
    if px < r and py < r and "nw" in corners:
        cx, cy = r, r
    elif px > w - r and py < r and "ne" in corners:
        cx, cy = w - r, r
    elif px < r and py > h - r and "sw" in corners:
        cx, cy = r, h - r
    elif px > w - r and py > h - r and "se" in corners:
        cx, cy = w - r, h - r
    if cx is None:
        return 1.0
    dist = ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5
    return max(0.0, min(1.0, r - dist + 0.5))


def rounded(w, h, r, fill, bg, border=None, bw=1, corners=("nw", "ne", "sw", "se")):
    """Створює PhotoImage заокругленого прямокутника, накладеного на колір тла bg."""
    fill_c, bg_c = _rgb(fill), _rgb(bg)
    border_c = _rgb(border) if border else fill_c
    bw = bw if border else 0
    img = tk.PhotoImage(width=w, height=h)
    # 1) суцільні області заливаються одним викликом (швидко навіть для великих картинок)
    if bw:
        img.put(border, to=(0, 0, w, h))
        img.put(fill, to=(bw, bw, w - bw, h - bw))
    else:
        img.put(fill, to=(0, 0, w, h))

    # 2) згладжені кути рахуються попіксельно
    def pixel(x, y):
        outer = _coverage(x, y, w, h, r, corners)
        if bw:
            inner = _coverage(x - bw, y - bw, w - 2 * bw, h - 2 * bw, max(r - bw, 1), corners) \
                if bw <= x < w - bw and bw <= y < h - bw else 0.0
            col = _mix(border_c, fill_c, inner)
        else:
            col = fill_c
        return "#%02x%02x%02x" % _mix(bg_c, col, outer)

    size = r + 1
    origins = {"nw": (0, 0), "ne": (w - size, 0), "sw": (0, h - size), "se": (w - size, h - size)}
    for corner in corners:
        ox, oy = origins[corner]
        data = " ".join("{" + " ".join(pixel(ox + i, oy + j) for i in range(size)) + "}" for j in range(size))
        img.put(data, to=(ox, oy))
    _images.append(img)
    return img


def apply(root):
    """Застосовує тему до кореневого вікна та всіх ttk-віджетів."""
    root.configure(bg=BG)
    style = ttk.Style(root)
    style.theme_use("clam")

    # базові налаштування
    style.configure(".", background=CARD, foreground=TEXT, font=FONT, bordercolor=MOOS,
                    focuscolor=CARD, troughcolor=OASE_LIGHT, selectbackground=MALACHIT,
                    selectforeground="white")
    style.configure("TFrame", background=CARD)
    style.configure("Bg.TFrame", background=BG)
    style.configure("TLabel", background=CARD, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=TEXT_MUTED)
    style.configure("Section.TLabel", font=FONT_SECTION, foreground=PATINA)

    # ---------- кнопки ----------
    def button(name, fill, hover, press, fg, fg_hover="white"):
        imgs = [rounded(200, 40, 9, c, CARD) for c in (fill, hover, press, OASE_LIGHT)]
        style.element_create(f"{name}.border", "image", imgs[0], ("disabled", imgs[3]),
                             ("pressed", imgs[2]), ("active", imgs[1]), width=12, height=12, border=10, sticky="nsew")
        style.layout(f"{name}.TButton" if name != "R" else "TButton", [
            (f"{name}.border", {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
        cls = f"{name}.TButton" if name != "R" else "TButton"
        style.configure(cls, padding=(8, 0), foreground=fg, font=FONT_BOLD, anchor="center")
        style.map(cls, foreground=[("disabled", MOOS), ("pressed", fg_hover), ("active", fg_hover)])

    button("R", OASE, MALACHIT, PATINA, PATINA)
    button("Accent", GRENADIN, GRENADIN_DARK, "#B95852", "white")
    button("Warn", CAMEO, CAMEO_DARK, GRENADIN, PATINA)

    # ---------- поля введення ----------
    field = rounded(400, 34, 8, "white", CARD, MOOS, 1)
    field_focus = rounded(400, 34, 8, "white", CARD, MALACHIT, 2)
    style.element_create("RField.field", "image", field, ("focus", field_focus), width=12, height=12, border=9, sticky="nsew")
    style.layout("TEntry", [("RField.field", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    style.configure("TEntry", padding=(0, 0), foreground=TEXT, insertcolor=PATINA)
    style.layout("TCombobox", [("RField.field", {"sticky": "nswe", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
            ("Combobox.textarea", {"sticky": "nswe"})]})]})])
    style.configure("TCombobox", padding=(0, 0), arrowcolor=MALACHIT, background="white",
                    bordercolor="white", lightcolor="white", darkcolor="white", arrowsize=14)
    style.map("TCombobox", fieldbackground=[("readonly", "white")], selectbackground=[("readonly", "white")],
              selectforeground=[("readonly", TEXT)], background=[("active", "white")],
              arrowcolor=[("active", PATINA)])
    root.option_add("*TCombobox*Listbox.background", "white")
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", OASE)
    root.option_add("*TCombobox*Listbox.selectForeground", PATINA)
    root.option_add("*TCombobox*Listbox.font", FONT)
    root.option_add("*TCombobox*Listbox.relief", "flat")

    # ---------- вкладки ----------
    tab = rounded(220, 40, 10, BG, BG, corners=("nw", "ne"))
    tab_hover = rounded(220, 40, 10, OASE, BG, corners=("nw", "ne"))
    tab_sel = rounded(220, 40, 10, PATINA, BG, corners=("nw", "ne"))
    style.element_create("RTab.tab", "image", tab, ("selected", tab_sel), ("active", tab_hover),
                         width=12, height=12, border=11, sticky="nsew")
    client = rounded(1400, 900, 14, CARD, BG, corners=("ne", "sw", "se"))
    style.element_create("RNotebook.client", "image", client, width=12, height=12, border=15, sticky="nsew")
    style.layout("TNotebook", [("RNotebook.client", {"sticky": "nswe"})])
    style.layout("TNotebook.Tab", [("RTab.tab", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])
    style.configure("TNotebook", background=BG, tabmargins=(0, 6, 0, 0), padding=0)
    style.configure("TNotebook.Tab", padding=(10, 2), foreground=MALACHIT, font=FONT_BOLD)
    style.map("TNotebook.Tab", foreground=[("selected", "white"), ("active", PATINA)])
    # вкладені блокноти (медична карта) — на білому тлі
    tab_c = rounded(220, 40, 10, CARD, CARD, corners=("nw", "ne"))
    tab_c_hover = rounded(220, 40, 10, OASE_LIGHT, CARD, corners=("nw", "ne"))
    tab_c_sel = rounded(220, 40, 10, MALACHIT, CARD, corners=("nw", "ne"))
    style.element_create("RTabC.tab", "image", tab_c, ("selected", tab_c_sel), ("active", tab_c_hover),
                         width=12, height=12, border=11, sticky="nsew")
    client_c = rounded(1000, 700, 12, CARD, CARD, OASE, 2, corners=("ne", "sw", "se"))
    style.element_create("RNotebookC.client", "image", client_c, width=12, height=12, border=13, sticky="nsew")
    style.layout("Inner.TNotebook", [("RNotebookC.client", {"sticky": "nswe"})])
    style.layout("Inner.TNotebook.Tab", [("RTabC.tab", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])
    style.configure("Inner.TNotebook", background=CARD, tabmargins=(0, 4, 0, 0))
    style.configure("Inner.TNotebook.Tab", padding=(8, 1), foreground=MALACHIT, font=FONT_BOLD)
    style.map("Inner.TNotebook.Tab", foreground=[("selected", "white"), ("active", PATINA)])

    # ---------- картка-рамка (LabelFrame) ----------
    card = rounded(900, 800, 14, CARD, CARD, OASE, 2)
    style.element_create("RCard.border", "image", card, width=12, height=12, border=15, sticky="nsew")
    style.layout("TLabelframe", [("RCard.border", {"sticky": "nswe"})])
    style.configure("TLabelframe", background=CARD, padding=10)
    style.configure("TLabelframe.Label", background=CARD, foreground=PATINA, font=FONT_SECTION)

    # ---------- таблиці ----------
    style.configure("Treeview", background="white", fieldbackground="white", foreground=TEXT,
                    rowheight=28, borderwidth=0, relief="flat", font=FONT)
    style.map("Treeview", background=[("selected", MALACHIT)], foreground=[("selected", "white")])
    style.configure("Treeview.Heading", background=PATINA, foreground="white", font=FONT_BOLD,
                    relief="flat", borderwidth=0, padding=(6, 6), lightcolor=PATINA, darkcolor=PATINA,
                    bordercolor=PATINA)
    style.map("Treeview.Heading", background=[("active", MALACHIT)])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    # рамка навколо таблиці
    frame_img = rounded(1400, 900, 12, "white", CARD, OASE, 2)
    style.element_create("RTable.border", "image", frame_img, width=12, height=12, border=13, sticky="nsew")
    style.layout("Table.TFrame", [("RTable.border", {"sticky": "nswe"})])
    style.configure("Table.TFrame", padding=6)

    # ---------- смуга прокрутки ----------
    thumb = rounded(10, 300, 5, MOOS, "white")
    thumb_hover = rounded(10, 300, 5, MALACHIT, "white")
    style.element_create("RScroll.thumb", "image", thumb, ("active", thumb_hover), ("pressed", thumb_hover),
                         width=12, height=12, border=(4, 6), sticky="nsew")
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("RScroll.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Vertical.TScrollbar", troughcolor="white", background="white", bordercolor="white",
                    lightcolor="white", darkcolor="white", width=10, arrowsize=0, gripcount=0)

    # ---------- прапорці ----------
    style.configure("TCheckbutton", background=CARD, foreground=TEXT, indicatorbackground="white",
                    indicatorforeground="white", indicatormargin=(0, 0, 6, 0), focuscolor=CARD)
    style.map("TCheckbutton", indicatorbackground=[("selected", MALACHIT), ("active", OASE_LIGHT)],
              background=[("active", CARD)])

    # стандартні (не ttk) віджети
    root.option_add("*Text.background", "white")
    root.option_add("*Text.foreground", TEXT)
    root.option_add("*Text.relief", "flat")
    root.option_add("*Text.highlightThickness", 1)
    root.option_add("*Text.highlightBackground", MOOS)
    root.option_add("*Text.highlightColor", MALACHIT)
    root.option_add("*Text.insertBackground", PATINA)
    root.option_add("*Text.font", FONT)
    root.option_add("*Toplevel.background", CARD)
    return style
