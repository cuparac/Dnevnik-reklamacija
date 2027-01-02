"""Zajedničke komponente: bočna navigacija, kartice, forme, virtuelna tabela, poruke."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any, TypeVar

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.core.contact import sort_contact
from reklamacije.core.errors import DomainError
from reklamacije.infrastructure.remote.http import ConnectionLost

log = logging.getLogger("reklamacije.gui")
T = TypeVar("T")


# ------------------------------------------------------------------ zaključan program
def conceal_windows(main: wx.Window) -> Callable[[], None]:
    """Sakrije sadržaj svih otvorenih prozora osim glavnog; vraća radnju koja ih prikaže kakvi su bili, sa svim što je upisano.

    Prozor se ne sakriva sa ``Hide()``: wx time zatvara modalni prozor, pa bi se nesačuvan unos izgubio.
    """
    focused = wx.Window.FindFocus()
    hidden: list[tuple[wx.TopLevelWindow, str, list[wx.Window]]] = []
    for w in wx.GetTopLevelWindows():  # pyright: ignore[reportCallIssue] – greška u wx stub-u
        if w is main or not isinstance(w, wx.TopLevelWindow) or not w.IsShown():
            continue
        children = [x for x in w.GetChildren() if not x.IsTopLevel() and x.IsShown()]
        for x in children:
            x.Hide()
        hidden.append((w, w.GetTitle(), children))
        w.SetTitle(_("Program je zaključan"))
        if w.CanSetTransparent():
            w.SetTransparent(0)

    def show() -> None:
        for w, title, children in hidden:
            if not w:  # zatvoren u međuvremenu
                continue
            for x in children:
                if x:
                    x.Show()
            w.SetTitle(title)
            if w.CanSetTransparent():
                w.SetTransparent(255)
            w.Layout()
            w.Refresh()
        if hidden and hidden[-1][0]:
            hidden[-1][0].Raise()
        if focused:
            focused.SetFocus()
    return show


# ------------------------------------------------------------------ prozori na manjim ekranima
def display_area(win: wx.Window) -> wx.Rect:
    """Upotrebljiv deo ekrana (bez trake zadataka) na kome je prozor."""
    idx = wx.Display.GetFromWindow(win)
    return wx.Display(idx if idx != wx.NOT_FOUND else 0).GetClientArea()


def place_dialog(dlg: wx.Dialog) -> None:
    """Centrira prozor, smanji ga na veličinu ekrana i ne da da vrh (naslov, dugmad) izađe iz ekrana."""
    parent = dlg.GetParent()
    area = display_area(parent if parent is not None and parent.IsShown() else dlg)
    size = dlg.GetSize()
    w, h = min(size.width, area.width), min(size.height, area.height)
    if (w, h) != (size.width, size.height):
        low = dlg.GetMinSize()
        dlg.SetMinSize(wx.Size(min(low.width, w), min(low.height, h)))
        dlg.SetSize(wx.Size(w, h))
    dlg.CentreOnParent()
    pos = dlg.GetPosition()
    dlg.SetPosition(wx.Point(max(area.x, min(pos.x, area.x + area.width - w)),
                             max(area.y, min(pos.y, area.y + area.height - h))))


# ------------------------------------------------------------------ poruke i greške
def _win(parent: wx.Window | None) -> wx.Window:
    """wx prihvata None kao roditelja poruke; stubovi tipova to ne opisuju."""
    return parent  # type: ignore[return-value]


def show_error(parent: wx.Window | None, message: str, title: str = "Greška") -> None:
    wx.MessageBox(message, _(title), wx.OK | wx.ICON_ERROR, _win(parent))


def show_info(parent: wx.Window | None, message: str, title: str = "Obaveštenje") -> None:
    wx.MessageBox(message, _(title), wx.OK | wx.ICON_INFORMATION, _win(parent))


def confirm(parent: wx.Window | None, message: str, title: str = "Potvrda") -> bool:
    return wx.MessageBox(message, _(title), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, _win(parent)) == wx.YES


def run_action(parent: wx.Window | None, fn: Callable[[], T]) -> T | None:
    """Izvrši radnju servisa; greške prikaže korisniku razumljivo, a tehničke detalje upiše u log."""
    try:
        with wx.BusyCursor():
            return fn()
    except DomainError as exc:
        show_error(parent, str(exc))
    except ConnectionLost as exc:  # serverski režim (ADR-028): server nije dostupan
        show_error(parent, str(exc) + _("\nProverite mrežu; bez veze je moguć samo pregled."))
    except Exception as exc:  # noqa: BLE001 – korisnik mora dobiti poruku, ne pad programa
        log.exception("Neočekivana greška u radnji interfejsa")
        show_error(parent, _("Radnja nije izvršena zbog neočekivane greške "
                             f"({type(exc).__name__}). Detalji su upisani u dnevnik programa."))
    return None


def read_file(parent: wx.Window | None, path: Path) -> bytes | None:
    """Sadržaj izabranog fajla; ``None`` – nije mogao da se pročita (izvađen USB, prekinuta mreža, nema dozvole)."""
    try:
        with wx.BusyCursor():
            return path.read_bytes()
    except OSError as exc:
        show_error(parent, _(f"Fajl „{path.name}“ nije mogao da se pročita: {exc.strerror or type(exc).__name__}."))
        return None


# ------------------------------------------------------------------ bočna navigacija
class Sidebar(wx.Panel):
    def __init__(self, parent: wx.Window, title: str, on_select: Callable[[str], None]) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.SIDEBAR_BG))
        self.SetMinSize(wx.Size(220, -1))
        self._on_select = on_select
        self._buttons: dict[str, wx.Panel] = {}
        self._labels: dict[str, wx.StaticText] = {}
        self._base_text: dict[str, str] = {}
        self.active = ""
        self.sizer = wx.BoxSizer(wx.VERTICAL)
        logo = wx.StaticText(self, label=title)
        logo.SetForegroundColour(wx.WHITE)
        logo.SetFont(theme.font(15, bold=True))
        self.sizer.Add(logo, 0, wx.ALL, 18)
        self.SetSizer(self.sizer)

    def add_footer(self, text_label: wx.StaticText, action: wx.Button,
                   extra: tuple[wx.StaticText, wx.Button] | None = None) -> None:
        """Dno navigacije: (izabrani prodavac i promena – ADR-038), prijavljeni korisnik i odjava."""
        self.sizer.AddStretchSpacer()
        if extra is not None:
            label, button_ = extra
            label.SetForegroundColour(theme.colour(theme.SIDEBAR_TEXT))
            label.SetFont(theme.font(11, bold=True))
            self.sizer.Add(label, 0, wx.LEFT | wx.RIGHT, 18)
            self.sizer.Add(button_, 0, wx.LEFT | wx.TOP | wx.BOTTOM, 14)
        text_label.SetForegroundColour(theme.colour(theme.SIDEBAR_TEXT))
        self.sizer.Add(text_label, 0, wx.LEFT | wx.RIGHT, 18)
        self.sizer.Add(action, 0, wx.ALL, 14)

    def add_section(self, text: str) -> None:
        t = wx.StaticText(self, label=text.upper())
        t.SetForegroundColour(theme.colour(theme.SIDEBAR_SECTION))
        t.SetFont(theme.font(9, bold=True))
        self.sizer.Add(t, 0, wx.LEFT | wx.TOP, 18)
        self.sizer.AddSpacer(4)

    def add(self, key: str, text: str) -> None:
        p = wx.Panel(self)
        p.SetBackgroundColour(theme.colour(theme.SIDEBAR_BG))
        label = wx.StaticText(p, label=text)
        label.SetForegroundColour(theme.colour(theme.SIDEBAR_TEXT))
        label.SetFont(theme.font(12))
        s = wx.BoxSizer(wx.HORIZONTAL)
        s.Add(label, 1, wx.ALL, 10)
        p.SetSizer(s)
        for w in (p, label):
            w.Bind(wx.EVT_LEFT_UP, lambda _e, k=key: self.select(k))
            w.SetCursor(wx.Cursor(wx.CURSOR_HAND))
            w.Bind(wx.EVT_ENTER_WINDOW, lambda _e, k=key: self._hover(k, True))
            w.Bind(wx.EVT_LEAVE_WINDOW, lambda _e, k=key: self._hover(k, False))
        self._buttons[key], self._labels[key], self._base_text[key] = p, label, text
        self.sizer.Add(p, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

    def set_badge(self, key: str, count: int) -> None:
        if key in self._labels:
            base = self._base_text[key]
            self._labels[key].SetLabel(f"{base}  ({count})" if count else base)

    def show_item(self, key: str, visible: bool) -> None:
        if key in self._buttons:
            self._buttons[key].Show(visible)
            self.Layout()

    def _hover(self, key: str, inside: bool) -> None:
        if key == self.active:
            return
        self._buttons[key].SetBackgroundColour(theme.colour(theme.SIDEBAR_HOVER if inside else theme.SIDEBAR_BG))
        self._buttons[key].Refresh()

    def select(self, key: str, notify: bool = True) -> None:
        self.active = key
        for k, p in self._buttons.items():
            p.SetBackgroundColour(theme.colour(theme.SIDEBAR_ACTIVE if k == key else theme.SIDEBAR_BG))
            self._labels[k].SetForegroundColour(wx.WHITE if k == key else theme.colour(theme.SIDEBAR_TEXT))
            p.Refresh()
        if notify:
            self._on_select(key)


# ------------------------------------------------------------------ kartice sa brojkama
class StatCard(wx.Panel):
    def __init__(self, parent: wx.Window, title: str, accent: str = "",
                 on_click: Callable[[], None] | None = None) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.CARD_BG))
        bar = wx.Panel(self, size=wx.Size(4, -1))
        bar.SetBackgroundColour(theme.colour(accent or theme.ACCENT))
        inner = wx.BoxSizer(wx.VERTICAL)
        t = theme.muted(self, title)
        self.value = wx.StaticText(self, label="–")
        self.value.SetFont(theme.font(20, bold=True))
        self.value.SetForegroundColour(theme.colour(theme.TEXT))
        inner.Add(t, 0, wx.LEFT | wx.TOP | wx.RIGHT, 10)
        inner.Add(self.value, 0, wx.ALL, 10)
        s = wx.BoxSizer(wx.HORIZONTAL)
        s.Add(bar, 0, wx.EXPAND)
        s.Add(inner, 1, wx.EXPAND)
        self.SetSizer(s)
        self.SetMinSize(wx.Size(150, 76))
        if on_click is not None:
            for w in (self, t, self.value):
                w.SetCursor(wx.Cursor(wx.CURSOR_HAND))
                w.Bind(wx.EVT_LEFT_UP, lambda _e: on_click())

    def set(self, value: int) -> None:
        self.value.SetLabel(str(value))


# ------------------------------------------------------------------ datum
class CalendarDialog(wx.Dialog):
    """Mali kalendar za izbor datuma mišem (dvoklik ili „Izaberi“)."""

    def __init__(self, parent: wx.Window, initial: date | None) -> None:
        import wx.adv

        super().__init__(parent, title=_("Izaberite datum"))
        self.cal = wx.adv.GenericCalendarCtrl(
            self, style=wx.adv.CAL_MONDAY_FIRST | wx.adv.CAL_SHOW_HOLIDAYS | wx.adv.CAL_SHOW_SURROUNDING_WEEKS)
        d = initial or date.today()
        self.cal.SetDate(wx.DateTime.FromDMY(d.day, d.month - 1, d.year))
        self.cal.Bind(wx.adv.EVT_CALENDAR, lambda _e: self.EndModal(wx.ID_OK))
        btns = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, _("Izaberi"))
        ok.SetDefault()
        btns.AddButton(ok)
        btns.AddButton(wx.Button(self, wx.ID_CANCEL, _("Otkaži")))
        btns.Realize()
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.cal, 0, wx.ALL, 10)
        s.Add(btns, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        self.SetSizerAndFit(s)
        place_dialog(self)

    def value(self) -> date:
        dt = self.cal.GetDate()
        return date(dt.GetYear(), dt.GetMonth() + 1, dt.GetDay())


class DateInput(wx.Panel):
    """Polje za datum: tačke se dodaju same dok se kucaju cifre, a dugme otvara kalendar."""

    def __init__(self, parent: wx.Window, value: str = "", width: int = 110, hint: str = "DD.MM.GGGG") -> None:
        super().__init__(parent)
        self.SetBackgroundColour(parent.GetBackgroundColour())
        self.text = wx.TextCtrl(self, value=value, size=wx.Size(width, -1))
        self.text.SetHint(hint)
        self.text.SetMaxLength(10)
        self.text.Bind(wx.EVT_TEXT, self._on_text)
        self.text.Bind(wx.EVT_KILL_FOCUS, self._on_leave)
        self._last = value
        self._typed = value  # šta je korisnik otkucao (bez tačaka dodatih pri kucanju)
        btn = wx.Button(self, label="📅", size=wx.Size(34, -1), style=wx.BU_EXACTFIT)
        btn.SetToolTip(_("Izaberite datum iz kalendara"))
        btn.Bind(wx.EVT_BUTTON, self._pick)
        s = wx.BoxSizer(wx.HORIZONTAL)
        s.Add(self.text, 1, wx.ALIGN_CENTER_VERTICAL)
        s.Add(btn, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 3)
        self.SetSizer(s)

    def _on_leave(self, evt: wx.FocusEvent) -> None:
        raw = self.text.GetValue()
        fixed = self.GetValue()
        if fixed != raw:
            self.text.ChangeValue(fixed)
            self._last = self._typed = fixed
        evt.Skip()

    def _on_text(self, evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.presenters import auto_date

        raw = self.text.GetValue()
        if len(raw) > len(self._last) and raw.startswith(self._last):
            self._typed += raw[len(self._last):]  # kucanje na kraju
        elif self._last.startswith(raw) and self._typed.isdigit():  # brisanje sa kraja
            removed = sum(c.isdigit() for c in self._last) - sum(c.isdigit() for c in raw)
            self._typed = self._typed[:max(0, len(self._typed) - removed)]
        else:
            self._typed = raw  # izmena u sredini, nalepljen tekst
        fixed = auto_date(raw, growing=len(raw) > len(self._last))
        if fixed != raw:
            self.text.ChangeValue(fixed)
            self.text.SetInsertionPointEnd()
        self._last = fixed
        evt.Skip()  # roditelj (npr. izveštaji) i dalje dobija EVT_TEXT

    def _pick(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.presenters import fmt_date, parse_date

        try:
            initial = parse_date(self.text.GetValue(), required=False)
        except DomainError:
            initial = None
        dlg = CalendarDialog(self, initial)
        if dlg.ShowModal() == wx.ID_OK:
            self.SetValue(fmt_date(dlg.value()))
        dlg.Destroy()
        self.text.SetFocus()

    def GetValue(self) -> str:  # noqa: N802 – isto ime kao wx.TextCtrl
        """Datum u punom obliku (i kad se „Sačuvaj“ pritisne bez napuštanja polja)."""
        from reklamacije.apps.desktop.presenters import resolve_date_input

        return resolve_date_input(self.text.GetValue(), self._typed)

    def SetValue(self, value: str) -> None:  # noqa: N802
        self._last = self._typed = value
        self.text.SetValue(value)

    def ChangeValue(self, value: str) -> None:  # noqa: N802
        self._last = value
        self.text.ChangeValue(value)

    def SetHint(self, hint: str) -> bool:  # noqa: N802
        return self.text.SetHint(hint)


# ------------------------------------------------------------------ forme
class Form:
    """Dvokolonska forma: oznaka + polje. Polja se čitaju po ključu."""

    def __init__(self, parent: wx.Window, cols: int = 2) -> None:
        self.parent = parent
        self.grid = wx.FlexGridSizer(cols=cols * 2, vgap=8, hgap=10)
        for i in range(cols):
            self.grid.AddGrowableCol(i * 2 + 1, 1)
        self.fields: dict[str, wx.Window] = {}

    def _label(self, text: str, required: bool) -> wx.StaticText:
        lbl = wx.StaticText(self.parent, label=text + (" *" if required else ""))
        return lbl

    def text(self, key: str, label: str, value: str = "", *, required: bool = False, multiline: bool = False,
             hint: str = "", width: int = 220, password: bool = False, readonly: bool = False,
             on_enter: Callable[[], None] | None = None) -> wx.TextCtrl:
        """``on_enter``: Enter u polju poziva ovu radnju umesto podrazumevanog dugmeta (potvrde) prozora."""
        style = (wx.TE_MULTILINE if multiline else 0) | (wx.TE_PASSWORD if password else 0) | \
            (wx.TE_READONLY if readonly else 0) | (wx.TE_PROCESS_ENTER if on_enter else 0)
        ctrl = wx.TextCtrl(self.parent, value=value, style=style,
                           size=wx.Size(width, 64 if multiline else -1))
        if hint:
            ctrl.SetHint(hint)
        if on_enter is not None:
            ctrl.Bind(wx.EVT_TEXT_ENTER, lambda _e: on_enter())
        self._add(key, label, ctrl, required)
        return ctrl

    def time(self, key: str, label: str, value: str = "", *, required: bool = False) -> wx.TextCtrl:
        """Vreme: prihvata 930, 9.30, 9 …; pri napuštanju polja postaje SS:MM."""
        from reklamacije.apps.desktop.presenters import normalize_time

        ctrl = wx.TextCtrl(self.parent, value=value, size=wx.Size(80, -1))
        ctrl.SetHint("SS:MM")
        ctrl.SetMaxLength(5)

        def fix(evt: wx.FocusEvent) -> None:
            evt.Skip()
            fixed = normalize_time(ctrl.GetValue())
            if fixed != ctrl.GetValue():
                ctrl.ChangeValue(fixed)

        ctrl.Bind(wx.EVT_KILL_FOCUS, fix)
        self._add(key, label, ctrl, required)
        return ctrl

    def date(self, key: str, label: str, value: str = "", *, required: bool = False,
             hint: str = "DD.MM.GGGG") -> DateInput:
        """Datum sa automatskim tačkama i kalendarom; ``get(key)`` vraća tekst kao kod običnog polja."""
        ctrl = DateInput(self.parent, value, hint=hint)
        self._add(key, label, ctrl, required)
        return ctrl

    def choice(self, key: str, label: str, items: Sequence[tuple[Any, str]], selected: Any = None, *,
               required: bool = False) -> wx.Choice:
        ctrl = wx.Choice(self.parent, choices=[t for _v, t in items])
        ctrl.values = [v for v, _t in items]  # type: ignore[attr-defined]
        idx = ctrl.values.index(selected) if selected in ctrl.values else 0  # type: ignore[attr-defined]
        if items:
            ctrl.SetSelection(idx)
        self._add(key, label, ctrl, required)
        return ctrl

    def combo(self, key: str, label: str, items: Sequence[str], value: str = "") -> wx.ComboBox:
        """Izbor sa spiska ili ručni unos; ``get(key)`` vraća tekst."""
        ctrl = wx.ComboBox(self.parent, value=value, choices=list(items), style=wx.CB_DROPDOWN)
        self._add(key, label, ctrl, False)
        return ctrl

    def check(self, key: str, label: str, value: bool = False) -> wx.CheckBox:
        ctrl = wx.CheckBox(self.parent, label="")
        ctrl.SetValue(value)
        self._add(key, label, ctrl, False)
        return ctrl

    def spacer(self) -> None:
        self.grid.AddSpacer(0)
        self.grid.AddSpacer(0)

    def _add(self, key: str, label: str, ctrl: wx.Window, required: bool) -> None:
        self.grid.Add(self._label(label, required), 0, wx.ALIGN_CENTER_VERTICAL | wx.ALIGN_RIGHT)
        if isinstance(ctrl, wx.TextCtrl) and ctrl.IsMultiLine():
            self.grid.Add(ctrl, 1, wx.EXPAND)
        else:
            # jednoredna polja ne razvlače se po visini kada je susedno polje u redu višeredno
            box = wx.BoxSizer(wx.VERTICAL)
            box.Add(ctrl, 0, wx.EXPAND)
            self.grid.Add(box, 1, wx.EXPAND)
        self.fields[key] = ctrl
        if key in ("phone", "email") and "phone" in self.fields and "email" in self.fields:
            self._link_contact()

    def _link_contact(self) -> None:
        """Telefon i e-mail: vrednost upisana u pogrešno polje prelazi u svoje čim korisnik izađe iz polja
        (isto pravilo se primenjuje i pri čuvanju – ``core.contact``)."""
        phone, email = self.fields["phone"], self.fields["email"]
        if not (isinstance(phone, wx.TextCtrl) and isinstance(email, wx.TextCtrl)):
            return

        def fix(evt: wx.FocusEvent) -> None:
            evt.Skip()
            new_phone, new_email = sort_contact(phone.GetValue(), email.GetValue())
            if (new_phone, new_email) != (phone.GetValue(), email.GetValue()):
                phone.ChangeValue(new_phone)
                email.ChangeValue(new_email)

        phone.Bind(wx.EVT_KILL_FOCUS, fix)
        email.Bind(wx.EVT_KILL_FOCUS, fix)

    def get(self, key: str) -> str:
        ctrl = self.fields[key]
        assert isinstance(ctrl, wx.TextCtrl | wx.ComboBox | DateInput)
        return ctrl.GetValue().strip()

    def value(self, key: str) -> Any:
        ctrl = self.fields[key]
        if isinstance(ctrl, wx.Choice):
            sel = ctrl.GetSelection()
            return ctrl.values[sel] if sel != wx.NOT_FOUND else None  # type: ignore[attr-defined]
        if isinstance(ctrl, wx.CheckBox):
            return ctrl.GetValue()
        assert isinstance(ctrl, wx.TextCtrl | DateInput)
        return ctrl.GetValue().strip()


class FormDialog(wx.Dialog):
    """Dijalog sa formom i dugmadima Sačuvaj/Otkaži. ``submit`` vraća True ako je sačuvano."""

    def __init__(self, parent: wx.Window | None, title: str, cols: int = 2) -> None:
        super().__init__(parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        if parent is None:  # samostalan prozor (prijava, prvo pokretanje) – ikonica u traci zadataka
            from reklamacije.apps.desktop.icons import apply_icon

            apply_icon(self)
        self.body = wx.Panel(self)
        self.form = Form(self.body, cols)
        self.extra = wx.BoxSizer(wx.VERTICAL)

    def finish(self, ok_label: str = "Sačuvaj", note: str = "") -> None:
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.form.grid, 0, wx.EXPAND | wx.ALL, 16)
        s.Add(self.extra, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 16)
        if note:
            s.Add(theme.muted(self.body, note), 0, wx.LEFT | wx.RIGHT | wx.TOP, 16)
        self.body.SetSizer(s)
        btns = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, _(ok_label))
        ok.SetDefault()
        btns.AddButton(ok)
        btns.AddButton(wx.Button(self, wx.ID_CANCEL, _("Otkaži")))
        btns.Realize()
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(self.body, 1, wx.EXPAND)
        outer.Add(btns, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        self.SetSizerAndFit(outer)
        self.SetMinSize(self.GetSize())
        place_dialog(self)
        ok.Bind(wx.EVT_BUTTON, self._on_ok)

    def _on_ok(self, _evt: wx.CommandEvent) -> None:
        if run_action(self, self.submit):
            self.EndModal(wx.ID_OK)

    def submit(self) -> bool:  # pragma: no cover – nadjačavaju podklase
        return True


# ------------------------------------------------------------------ virtuelna tabela (veliki broj redova)
class Column:
    def __init__(self, title: str, width: int, getter: Callable[[Any], str], sort_key: str = "") -> None:
        self.title, self.width, self.getter, self.sort_key = title, width, getter, sort_key


class VirtualTable(wx.ListCtrl):
    """Prikazuje samo vidljive redove; sortiranje i stranice radi servis (SQL)."""

    def __init__(self, parent: wx.Window, columns: list[Column],
                 row_attr: Callable[[Any], wx.ItemAttr | None] | None = None,
                 on_sort: Callable[[str], None] | None = None) -> None:
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_VIRTUAL | wx.LC_SINGLE_SEL | wx.BORDER_THEME)
        self.columns = columns
        self.rows: list[Any] = []
        self._row_attr = row_attr
        self._on_sort = on_sort
        self.sort_key, self.sort_desc = "", True
        for i, c in enumerate(columns):
            self.InsertColumn(i, c.title, width=c.width)
        self.Bind(wx.EVT_LIST_COL_CLICK, self._col_click)

    def set_rows(self, rows: list[Any]) -> None:
        """Označena ostaje ista reklamacija, a ne isti red – spisak se osvežava i sam, kad stignu promene."""
        old, index = self.selected(), self.GetFirstSelected()
        new = next((i for i, r in enumerate(rows) if old is not None and r.id == old.id), -1)
        self.rows = rows
        if index not in (-1, new):
            self.Select(index, False)
        self.SetItemCount(len(rows))
        if new not in (-1, index):
            self.Select(new)
            self.SetItemState(new, wx.LIST_STATE_FOCUSED, wx.LIST_STATE_FOCUSED)  # ``Focus`` bi i pomerio spisak
        self.Refresh()

    def selected(self) -> Any | None:
        i = self.GetFirstSelected()
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def OnGetItemText(self, item: int, column: int) -> str:  # noqa: N802 – wx API
        try:
            return self.columns[column].getter(self.rows[item])
        except IndexError:
            return ""

    def OnGetItemAttr(self, item: int) -> wx.ItemAttr | None:  # type: ignore[override]  # noqa: N802
        if self._row_attr is None or item >= len(self.rows):
            return None
        return self._row_attr(self.rows[item])

    def _col_click(self, evt: wx.ListEvent) -> None:
        key = self.columns[evt.GetColumn()].sort_key
        if not key or self._on_sort is None:
            return
        self.sort_desc = not self.sort_desc if key == self.sort_key else False
        self.sort_key = key
        self._on_sort(f"{key}_{'desc' if self.sort_desc else 'asc'}")


class SimpleList(wx.ListCtrl):
    """Mala tabela (desetine redova) – podešavanja, korisnici, prodavnice."""

    def __init__(self, parent: wx.Window, columns: list[tuple[str, int]]) -> None:
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_THEME)
        for i, (title, width) in enumerate(columns):
            self.InsertColumn(i, title, width=width)
        self.data: list[Any] = []

    def set_rows(self, rows: list[tuple[Any, Sequence[str]]]) -> None:
        self.DeleteAllItems()
        self.data = []
        for obj, cells in rows:
            idx = self.InsertItem(self.GetItemCount(), cells[0])
            for c, text in enumerate(cells[1:], start=1):
                self.SetItem(idx, c, text)
            self.data.append(obj)

    def selected(self) -> Any | None:
        i = self.GetFirstSelected()
        return self.data[i] if 0 <= i < len(self.data) else None

    def fit_rows(self, max_rows: int = 6) -> None:
        """Visina po broju redova (zaglavlje + redovi, najviše ``max_rows``; dalje se lista pomera);
        prazna lista se ne prikazuje."""
        n = self.GetItemCount()
        self.Show(n > 0)
        if n == 0:
            return
        rect = self.GetItemRect(0)
        row = rect.height or self.GetCharHeight() + 8
        header = rect.y if rect.y > 0 else row + 6
        self.SetMinSize(wx.Size(-1, header + min(n, max_rows) * row + 6))


def button(parent: wx.Window, label: str, handler: Callable[[wx.CommandEvent], None],
           primary: bool = False) -> wx.Button:
    b = wx.Button(parent, label=label)
    if primary:
        b.SetDefault()
    b.Bind(wx.EVT_BUTTON, handler)
    return b


def on_search(ctrl: wx.SearchCtrl, fn: Callable[[], None]) -> None:
    """Pretraga na Enter i na dugme lupe. Na Windows-u Enter u polju pretrage šalje samo događaj
    pretrage (wxEVT_SEARCH), ne i Enter u tekstu (prijava vlasnika, 14.12.2026); na macOS-u stižu oba –
    jedan pritisak pokreće pretragu samo jednom."""
    pending = {"on": False}

    def run() -> None:
        pending["on"] = False
        fn()

    def handler(evt: wx.CommandEvent) -> None:
        if not pending["on"]:
            pending["on"] = True
            wx.CallAfter(run)

    ctrl.Bind(wx.EVT_TEXT_ENTER, handler)
    ctrl.Bind(wx.EVT_SEARCH, handler)
