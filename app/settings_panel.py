"""The settings screen on the panel, opened with Space on the Pi's keyboard.

The display owns /dev/fb0 and holds no terminal, so `musalla-admin` (curses) cannot
appear here. This draws the same fields — from `settings_model.py`, the one
place they are defined — straight onto the framebuffer in the current theme.

    Space / Esc   open and close
    Up / Down     move between rows
    Left / Right  change a value (toggle, cycle, ±1)
    Enter         toggle or apply; on a text row, edit it
    Tab           jump to the next section

Editing a text row: the current value is shown and the first character typed
replaces it (`Backspace` edits, `Enter` saves, `Esc` cancels). Nothing is held
in memory: every change goes through `Config`, so the timetable repaints the
moment the panel closes.

Rendering is one function per screen, sized from the canvas, so the same code
covers 1080x1920 and 1920x1080, and the theme's own colours and contrast are
reused (accent text must clear 4.5:1 exactly as in the timetable).
"""
import render_common as rc
import wifi
from settings_model import SettingsModel
from themes import THEMES, ScreenPalette

TOP = 118          # header band height, in 1x units
FOOTER = 150       # hint band height
ROW = 66           # one setting row
SECTION_GAP = 26   # extra space above a section title
MARGIN = 56

HINTS = "UP/DOWN move    LEFT/RIGHT change    ENTER select    SPACE/Esc close"
EDIT_HINTS = "TYPE to replace    BACKSPACE edit    ENTER save    ESC cancel"


def _scale(size):
    """One unit is 1 px on a 1080-wide panel, whichever way round it is."""
    return min(size[0], size[1]) / 1080.0


class SettingsPanel:
    def __init__(self, cfg, size, theme, locale="english"):
        self.cfg = cfg
        self.size = size
        self.theme = theme
        self.locale = locale
        self.model = SettingsModel(cfg)
        self.sel = (self.model.tab, self.model.index)
        self.scroll = 0
        self.editing = None          # (field, buffer)
        self.notice = ""
        self.palette = ScreenPalette.from_theme(theme)
        # Built now, not at first paint: keys can arrive before a render
        # (and `--keys ...` applies them before the first frame).
        self.rows = self._visible_fields()
        self.visible = 1
        # Scanning is started by the caller (`start_scan`) rather than here, so
        # rendering the panel from a tool does not touch the radio.
        self.scan_job = None
        self.connect_job = None

    # ------------------------------------------------------------------ model

    def rebuild(self):
        """Re-read the field list (it caches labels and value getters)."""
        self.model.build()
        self.rows = self._visible_fields()

    def field_at(self, tab, index):
        fields = self.model.sections[tab][1]
        return fields[max(0, min(index, len(fields) - 1))]

    def current(self):
        return self.field_at(*self.sel)

    def _visible_fields(self):
        """Every panel-eligible field as ('section'|'field', ...) rows."""
        rows = []
        for tab, (title, fields) in enumerate(self.model.sections):
            usable = [(i, f) for i, f in enumerate(fields) if f.panel]
            if not usable:
                continue
            rows.append(("section", title))
            for index, field in usable:
                rows.append(("field", tab, index, field))
        return rows

    @staticmethod
    def _end(start, heights, available):
        """First row index that no longer fits from `start`."""
        used, index = 0, start
        while index < len(heights) and used + heights[index] <= available:
            used += heights[index]
            index += 1
        return index

    def _window(self, rule_y, top, row_h, gap):
        """Rows to draw, keeping the selection visible *and* the tail on screen.

        Section titles are taller than rows, so counting rows and multiplying
        does not add up: the last page used to stop short and cut off the very
        rows the Wi-Fi section had just added.
        """
        heights = [row_h + (gap if row[0] == "section" else 0) for row in self.rows]
        available = rule_y - top
        selected = self._sel_row()

        start = self.scroll
        if selected < start:
            start = selected
        end = self._end(start, heights, available)
        while selected >= end and start <= selected:
            start += 1
            end = self._end(start, heights, available)

        # If the window cannot reach the end of the list, pull it up — but never
        # past the selection.
        end = self._end(start, heights, available)
        while end < len(self.rows) and start > 0 and start - 1 <= selected:
            shorter = self._end(start - 1, heights, available)
            if shorter <= end:
                break
            start -= 1
            end = shorter
        return start, end

    def _sel_row(self):
        for position, row in enumerate(self.rows):
            if row[0] == "field" and (row[1], row[2]) == self.sel:
                return position
        return 0

    def _move(self, delta):
        rows = self.rows
        position = self._sel_row()
        step = 1 if delta > 0 else -1
        position += step
        while 0 <= position < len(rows):
            row = rows[position]
            if row[0] == "field":
                self.sel = (row[1], row[2])
                return
            position += step
        # Past the ends: wrap.
        order = range(len(rows)) if delta > 0 else range(len(rows) - 1, -1, -1)
        for position in order:
            row = rows[position]
            if row[0] == "field":
                self.sel = (row[1], row[2])
                return

    def _jump_section(self, delta):
        """Tab: next/previous section, with its title brought to the top."""
        self._jump_to(lambda position, row: row[0] == "field" and row[2] == 0,
                      delta)

    def _jump_to(self, match, delta):
        rows = self.rows
        start = self._sel_row()
        order = (range(start + 1, len(rows)) if delta > 0
                 else range(start - 1, -1, -1))
        for position in order:
            row = rows[position]
            if match(position, row):
                self.sel = (row[1], row[2] if len(row) > 2 else 0)
                # Anchor the jump: a section title starts its own page.
                self.scroll = position - 1 if row[0] == "field" else position
                self.scroll = max(0, self.scroll)
                return
        limit = list(range(len(rows))) if delta > 0 else list(range(len(rows) - 1, -1, -1))
        for position in limit:
            row = rows[position]
            if match(position, row):
                self.sel = (row[1], row[2] if len(row) > 2 else 0)
                self.scroll = position - 1 if row[0] == "field" else position
                self.scroll = max(0, self.scroll)
                return

    def _page(self, delta):
        for _ in range(max(1, self.visible - 2)):
            self._move(delta)

    def _change(self, delta):
        field = self.current()
        self.model.status = ""
        # Left/Right both mean "the other way" on a yes/no.
        self.model.change_field(field, delta)
        if field.kind == "bool":
            self.notice = "%s %s" % (" ".join(field.label.split()).lower(),
                                     "on" if field.get() else "off")
        else:
            self.notice = self.model.status or ""
        self._after_change(field)

    def _activate(self):
        field = self.current()
        if field.kind == "wifi":
            if field.net is not None and field.net.secured:
                self.editing = (field, "")  # password, masked
            else:
                self._connect(field, None)
            return
        if field.kind == "text":
            self.editing = (field, "")      # first keystroke replaces
            return
        self.model.activate_field(field)
        self.notice = self.model.status or (
            "%s saved" % field.label.strip() if field.kind != "action"
            else field.label.strip())
        self._after_change(field)

    def start_scan(self):
        """Scan in the background; the list appears when it lands."""
        if not wifi.available():
            return False
        self.scan_job = wifi.Job(wifi.scan)
        self.notice = "scanning for networks…"
        return True

    def _poll_jobs(self):
        """Pick up a finished scan or connection. True if the rows changed."""
        if self.scan_job is not None and self.scan_job.done:
            found = self.scan_job.result or []
            self.scan_job = None
            self.rebuild()
            self.notice = ("%d networks" % len(found) if found
                           else (wifi.last_error() or "no networks found"))
            return True
        if self.connect_job is not None and self.connect_job.done:
            result = self.connect_job.result
            self.connect_job = None
            self.rebuild()
            self.notice = str(result or self.model.status or "done")
            return True
        return False

    def _after_change(self, field):
        """A theme / language change repaints the panel in the new colours."""
        if not field.label.startswith(("Theme", "Layout", "Language")):
            return
        self.rebuild()
        self.sel = (min(self.sel[0], len(self.model.sections) - 1), self.sel[1])
        self.theme = THEMES.for_locale(int(self.cfg.prefs.get("theme", 0)),
                                       self.cfg.prefs.get("locale", "english"))
        self.palette = ScreenPalette.from_theme(self.theme)

    def _connect(self, field, password):
        """Join in the background, so the screen keeps drawing while it tries."""
        self.notice = "connecting to %s…" % field.label
        self.connect_job = wifi.Job(field.set, password)

    # ------------------------------------------------------------------- keys

    def key(self, name):
        """Apply one key. Returns 'close', 'repaint' or None (ignore)."""
        if self.editing is not None:
            return self._edit_key(name)

        if name in ("space", "esc"):
            return "close"
        if name in ("down", "j"):
            self._move(1)
        elif name in ("up", "k"):
            self._move(-1)
        elif name in ("left", "h"):
            self._change(-1)
        elif name in ("right", "l"):
            self._change(1)
        elif name in ("enter", "return"):
            self._activate()
        elif name == "tab":
            self._jump_section(1)
        elif name == "pagedown":
            self._page(1)
        elif name == "pageup":
            self._page(-1)
        elif name == "home":
            self._jump_to(lambda position, row: position == 0, 1)
            self.scroll = 0
        elif name == "end":
            self._jump_to(lambda position, row: position == len(self.rows) - 1, -1)
        else:
            return None
        return "repaint"

    def _edit_key(self, name):
        field, buffer = self.editing
        if name in ("esc",):
            self.editing = None
            self.notice = "cancelled"
            return "repaint"
        if name in ("enter", "return"):
            self.editing = None
            value = buffer.strip()
            if field.kind == "wifi":
                self._connect(field, value or None)
                return "repaint"
            if value:
                field.set(value)
                self.notice = self.model.status or "saved"
            else:
                self.notice = "unchanged"
            return "repaint"
        if name == "backspace":
            self.editing = (field, buffer[:-1])
            return "repaint"
        if name == "space":
            self.editing = (field, buffer + " ")
            return "repaint"
        if len(name) == 1:
            self.editing = (field, buffer + name)
            return "repaint"
        return None

    # ------------------------------------------------------------------- paint

    # Stored values that read badly on a panel.
    WORDS = {"afterthis": "after this", "fixed": "fixed time"}

    def value_of(self, field):
        if field.kind == "bool":
            return "ON" if field.get() else "OFF"
        if self.editing is not None and self.editing[0] is field:
            if field.kind == "wifi":
                return "\u2022" * len(self.editing[1])
            return self.editing[1]
        value = field.get()
        if value is None:
            return ""
        return self.WORDS.get(str(value), str(value))

    def render(self, now=None):
        self._poll_jobs()
        width, height = self.size
        k = _scale(self.size)
        palette = self.palette

        image, draw = rc.new_canvas((width, height), palette.bg)
        margin = int(MARGIN * k)

        # ---- header
        rc.text(draw, (margin, int(34 * k)), "SETTINGS",
                rc.font("Lato-Bold", int(34 * k)), palette.accent_text)
        if now is not None:
            rc.text(draw, (width - margin, int(30 * k)), now.strftime("%H:%M:%S"),
                    rc.font("Lato-Black", int(40 * k)), palette.fg, anchor="ra")
        rc.rule(draw, margin, int(TOP * k) - int(18 * k), width - margin,
                palette.accent_bar, max(2, int(4 * k)))

        # ---- rows
        self.rows = self._visible_fields()
        row_h = int(ROW * k)
        gap = int(SECTION_GAP * k)
        top = int(TOP * k)
        footer = int(FOOTER * k)
        rule_y = height - footer

        start, end = self._window(rule_y, top, row_h, gap)
        self.scroll = start
        self.visible = max(1, end - start)

        y = top
        for row in self.rows[start:end]:
            height_of = row_h + (gap if row[0] == "section" else 0)
            if row[0] == "section":
                y += gap
                rc.text(draw, (margin, y + int(4 * k)), row[1].upper(),
                        rc.font("Lato-Bold", int(26 * k)), palette.accent_text)
                y += row_h
                continue

            _kind, tab, index, field = row
            is_sel = (tab, index) == self.sel
            colour = palette.accent_bar if is_sel else palette.fg
            label = " ".join(field.label.split())
            label_font = rc.fit(draw, label, "Lato-Bold", int(34 * k), int(22 * k),
                                width - 2 * margin - int(260 * k))
            rc.text(draw, (margin, y + row_h / 2.0), label, label_font, colour,
                    anchor="lm")

            value = self.value_of(field)
            editing = self.editing is not None and self.editing[0] is field
            value_font = rc.fit(draw, value,
                                "Lato-Bold" if field.kind == "bool" else "Lato-Regular",
                                int(32 * k), int(20 * k),
                                width - 2 * margin - int(300 * k))
            if editing:
                # A text field is edited from the left so the caret has room to
                # travel; a right-aligned caret would sit outside the rule.
                left = margin + int(0.42 * (width - 2 * margin))
                rc.text(draw, (left, y + row_h / 2.0), value, value_font,
                        colour, anchor="lm")
                caret_x = left + rc.measure(draw, value, value_font)[0] + int(6 * k)
                draw.rectangle([caret_x, y + row_h / 2.0 - int(22 * k),
                                caret_x + int(4 * k), y + row_h / 2.0 + int(22 * k)],
                               fill=rc.fill(palette.accent_bar))
            else:
                rc.text(draw, (width - margin, y + row_h / 2.0), value, value_font,
                        colour, anchor="rm")

            if is_sel:
                # Same rule as the timetable's next row: accent text between
                # two accent rules, no fill.
                rc.rule(draw, margin, y, width - margin, palette.accent_bar, 2)
                rc.rule(draw, margin, y + row_h - 2, width - margin,
                        palette.accent_bar, 2)
            y += row_h

        # ---- footer
        rc.rule(draw, margin, rule_y, width - margin, palette.rule, 2)
        hint = EDIT_HINTS if self.editing is not None else HINTS
        rc.text(draw, (margin, rule_y + int(22 * k)), hint,
                rc.font("Lato-Regular", int(24 * k)), palette.muted)
        if self.notice:
            rc.text(draw, (margin, rule_y + int(70 * k)),
                    "\u00b7 " + self.notice,
                    rc.font("Lato-Bold", int(26 * k)), palette.accent_text)
        return image
