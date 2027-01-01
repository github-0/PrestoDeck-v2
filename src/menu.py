"""The look of the menu screens: a title, and tiles or a card of rows on a dark background, tinted with the cover's
colour."""
import time

from picovector import ANTIALIAS_X4, ANTIALIAS_X16, Polygon

from icons import icon_polygons
from language import tr

MENU_TIMEOUT = 240  # seconds without a tap before a menu closes itself

LEAVE = -1      # choose()'s result for the word in the top right corner
INFO = -2       # ... for the i-icon after the title
FIRST_TAB = 100  # ... and for the first tab; the second is one more, and so on

DEFAULT_ACCENT = (236, 200, 140)  # for covers without a clear colour
MARGIN = 20
PADDING = 22      # between a card's edge and its text
HEADER_BOTTOM = 90
CARD_RADIUS = 18
CARD_BOTTOM = 462
ROW_HEIGHT = 84   # at most: less if the rows wouldn't fit
LOW_ROW_HEIGHT = 62  # the same, for a row without a detail below its label
TAB_TOP, TAB_HEIGHT = 92, 44
COLUMN_WIDTH = 94
TILE_GAP = 12
BADGE_RADIUS = 22  # the round badge that a tile's icon is on
GRID_COLUMNS = 5


class MenuTimeout(Exception):
    """Raised by a menu screen after MENU_TIMEOUT, to close it and the ones it was opened from."""


def accent_color(rgb):
    """Returns a light, clear version of a cover's average colour rgb (None: unknown)."""
    if not rgb or max(rgb) - min(rgb) < 12:
        return DEFAULT_ACCENT
    low, high = min(rgb), max(rgb)
    return tuple(110 + (c - low) * 145 // (high - low) for c in rgb)


class Menu:
    def __init__(self, app):
        self.app = app
        self.display = app.display
        self.text = app.text
        self.width = app.width
        self.set_color(None)

    def set_color(self, rgb):
        """Sets the colours to match a cover of average colour rgb."""
        accent = accent_color(rgb)

        def tint(base, share):
            return self.display.create_pen(*[base + c * share // 255 for c in accent])
        self.accent = self.display.create_pen(*accent)
        self.background = tint(4, 16)
        self.card = tint(22, 22)
        self.card_pressed = tint(44, 40)
        self.badge = tint(52, 26)
        self.line = tint(40, 24)
        self.switch_off = tint(70, 20)
        self.white = self.app.colors.WHITE
        self.light_gray = self.display.create_pen(200, 196, 188)
        self.gray = self.display.create_pen(165, 160, 155)
        self.disabled = self.display.create_pen(105, 101, 98)
        self.dark = self.display.create_pen(16, 14, 12)

    def clear(self):
        """Clears the screen to the menus' background and selects layer 1.

        Only layer 1 is filled, with a colour that's never transparent, so it hides layer 0 (half the clearing, and a
        faster update). Something drawn on layer 0 needs a transparent hole in layer 1, see draw_qr_code()."""
        self.display.set_layer(1)
        self.display.set_pen(self.background)
        self.display.clear()

    def rounded(self, pen, x, y, w, h, corners):
        """Draws a rectangle. corners: radius of the top left, top right, bottom right and bottom left one."""
        self.display.set_pen(pen)
        if any(corners):
            self.text.vector.draw(Polygon().rectangle(x, y, w, h, corners))
        else:
            self.display.rectangle(x, y, w, h)  # the same pixels, in a third of the time

    def write(self, pen, text, x, y, px):
        self.display.set_pen(pen)
        self.text.draw(text, x, y, px)

    def write_right(self, pen, text, right, y, px):
        """Draws a text that ends at right. Returns where it starts."""
        x = right - self.text.width(text, px)
        self.write(pen, text, x, y, px)
        return x

    async def pick(self, title, options, current):
        """Shows a list of (value, label) with the current value highlighted.
        Returns the tapped one's value, or None after Back."""
        values = [value for value, _ in options]
        row = await self.choose(title, [(label, None, None) for _, label in options], chosen=values.index(current))
        return None if row == LEAVE else values[row]

    async def pick_from_grid(self, title, options, current):
        """Like pick(), for many short options: a list of (value, label)."""
        self._draw_header(title, tr("Back"))
        w = (self.width - 2 * MARGIN) // GRID_COLUMNS
        top = HEADER_BOTTOM + 8
        h = (CARD_BOTTOM - top) // -(-len(options) // GRID_COLUMNS)

        def draw_cell(i, highlighted):
            value, label = options[i]
            x, y = MARGIN + i % GRID_COLUMNS * w, top + i // GRID_COLUMNS * h
            self.rounded(self.card_pressed if highlighted else self.card, x + 3, y + 3, w - 6, h - 6, (10, 10, 10, 10))
            self.write(self.accent if value == current else self.white, label,
                       x + (w - self.text.width(label, 20)) // 2, y + h // 2, 20)
        for i in range(len(options)):
            draw_cell(i, options[i][0] == current)
        self.app.presto.update()

        def target(x, y):
            """Returns the index of the option at a place on the screen, LEAVE or None."""
            if y < HEADER_BOTTOM:
                return LEAVE if x >= self.width - 160 else None
            column, row = (x - MARGIN) // w, (y - top) // h
            i = row * GRID_COLUMNS + column
            return i if 0 <= column < GRID_COLUMNS and 0 <= row and i < len(options) else None

        def show_pressed(i):
            draw_cell(i, True)
            self.app.presto.update()
        i = await self._tapped(target, show_pressed)
        return None if i == LEAVE else options[i][0]

    async def _tapped(self, target, show_pressed):
        """Waits for a tap on something and returns it. target(x, y) returns what's there: an index, LEAVE or None.
        show_pressed(index) is called as soon as a row or a tab is touched."""
        closes_at = time.time() + MENU_TIMEOUT

        def on_press(x, y):
            what = target(x, y)
            if what == LEAVE:
                self._draw_leave(True)
                self.app.presto.update()
            elif what is not None and what >= 0:
                show_pressed(what)
        while True:
            where = await self.app.wait_for_tap(until=lambda: time.time() >= closes_at, on_press=on_press)
            if not where:
                raise MenuTimeout()
            what = target(*where)
            if what is not None:
                return what

    def _draw_header(self, title, leave):
        """Clears the screen and draws the title and the word in the top right corner. Returns where the title ends."""
        self.clear()
        self.leave = leave
        leave_x = self._draw_leave()
        title = self.app.fit_text(title, 33, leave_x - MARGIN - 30)
        self.write(self.white, title, MARGIN + 4, 48, 33)
        return MARGIN + 4 + self.text.width(title, 33)

    def _draw_leave(self, pressed=False):
        """Draws the word in the top right corner. Returns where it starts."""
        right = self.width - MARGIN - 12
        if pressed:
            x = right - self.text.width(self.leave, 22)
            self.rounded(self.card_pressed, x - 12, 28, right - x + 24, 40, (20, 20, 20, 20))
        return self.write_right(self.accent, self.leave, right, 48, 22)

    async def show_info(self, title, items):
        """Shows a list of (heading or None, texts) until Back is tapped. The texts wrap, and are drawn smaller if they
        wouldn't fit otherwise."""
        self.text.prepare(title, *[(heading or "") + "".join(texts) for heading, texts in items])
        self._draw_header(title, tr("Back"))
        top = HEADER_BOTTOM + 8
        for px, line_height in ((21, 28), (19, 25)):
            sections = [(heading, [line for text in texts for line in self._wrap(text, px)]) for heading, texts in items]
            height = sum((52 if heading else 28) + line_height * len(lines) for heading, lines in sections)
            if top + height <= CARD_BOTTOM:
                break
        r = CARD_RADIUS
        self.rounded(self.card, MARGIN, top, self.width - 2 * MARGIN, height, (r, r, r, r))
        y = top
        for heading, lines in sections:
            if heading:
                self.write(self.accent, heading, MARGIN + PADDING, y + 25, 17)
            y += 52 if heading else 28
            for line in lines:
                self.write(self.white, line, MARGIN + PADDING, y, px)
                y += line_height
        self.app.presto.update()
        await self.wait_for_back()

    def _wrap(self, text, px):
        """Splits a text into lines that fit in an info card at em size px."""
        room = self.width - 2 * MARGIN - 2 * PADDING
        lines, line = [], ""
        for word in text.split(" "):
            longer = line + " " + word if line else word
            if line and self.text.width(longer, px) > room:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
        return lines

    async def wait_for_back(self):
        await self._tapped(lambda x, y: LEAVE if y < HEADER_BOTTOM and x >= self.width - 160 else None, None)

    def draw_app_info(self, url):
        """Draws the App info screen with the project page's address, except for what draw_version() adds."""
        self._draw_header(tr("App info"), tr("Back"))
        self.app.draw_qr_code("https://" + url, HEADER_BOTTOM + 8, box=222)  # 6 px per module
        self.app.draw_centered(url, 346, 20, self.white)

    def draw_version(self, version, status, highlighted):
        """Draws the App info screen's card: the version, and below it whether there's a newer one."""
        top, r = 372, CARD_RADIUS
        self.display.set_layer(1)
        self.rounded(self.card, MARGIN, top, self.width - 2 * MARGIN, CARD_BOTTOM - top, (r, r, r, r))
        self.write(self.white, tr("Version"), MARGIN + PADDING, top + 28, 24)
        self.write_right(self.gray, version, self.width - MARGIN - PADDING, top + 28, 20)
        self.write(self.accent if highlighted else self.gray, status, MARGIN + PADDING, top + 63, 19)
        self.app.presto.update()

    async def choose_tile(self, title, rows, grayed=(), leave=None):
        """Shows tiles and returns the tapped one's index (counting across the rows), or LEAVE (the word leave, or else
        "Back", was tapped).

        rows: (height, tiles) for each line of tiles, which share the screen's width. A tile is (label, detail or None,
        icon or None, whether it's in the cover's colour). The icon is on a round badge at the right. The detail is
        above the label, except in a tile across the screen without an icon. A long label is drawn smaller or
        shortened, see fit_name(). grayed: indexes of tiles that are grayed out. A tap on one isn't returned, but turns
        its detail, which should tell why it's grayed, to the accent colour."""
        clean = self.text.clean
        title = clean(title)
        tiles = [(clean(label), clean(detail) if detail else None, icon, colored)
                 for _, line in rows for label, detail, icon, colored in line]
        self.text.prepare(title, *[label + (detail or "") for label, detail, _, _ in tiles])
        self._draw_header(title, leave or tr("Back"))
        cells = []  # x, y, w, h of each tile
        y = HEADER_BOTTOM + 8
        for height, line in rows:
            w = (self.width - 2 * MARGIN - (len(line) - 1) * TILE_GAP) // len(line)
            cells += [(MARGIN + i * (w + TILE_GAP), y, w, height) for i in range(len(line))]
            y += height + TILE_GAP

        def draw_tile(i, pressed=False):
            """Draws a tile. A grayed one isn't drawn pressed: its detail, which tells why, turns to the accent colour."""
            label, detail, icon, colored = tiles[i]
            x, y, w, h = cells[i]
            r = CARD_RADIUS
            off = i in grayed
            explain, pressed = pressed and off, pressed and not off
            colored = colored and not pressed and not off
            self.rounded(self.card_pressed if pressed else self.accent if colored else self.card, x, y, w, h,
                         (r, r, r, r))
            pen = self.disabled if off else self.dark if colored else None
            left, right = x + 18, x + w - 14
            if icon:  # a badge at the right
                badge_x = x + w - 44
                self.draw_badge(icon, badge_x, y + h // 2,
                                self.dark if colored else self.badge, self.disabled if off else self.accent)
                right = badge_x - BADGE_RADIUS - 14
            middle = y + h // 2
            if not detail:
                label_y = middle
            elif w == self.width - 2 * MARGIN and not icon:  # the detail below the label
                label_y = middle - 13
                detail_y = label_y + 30
            else:  # the detail above the label
                detail_y = middle - 16
                label_y = detail_y + 30
            text, px = self.fit_name(label, right - left)
            self.write(pen or self.white, text, left, label_y, px)
            if detail:
                self.write(self.accent if explain else pen or self.gray, self.app.fit_text(detail, 18, right - left),
                           left, detail_y, 18)
        for i in range(len(tiles)):
            draw_tile(i)
        self.app.presto.update()

        def target(x, y):
            """Returns the index of the tile at a place on the screen, LEAVE or None."""
            if y < HEADER_BOTTOM:
                return LEAVE if x >= self.width - 160 else None
            for i, (left, top, w, h) in enumerate(cells):
                if left <= x < left + w and top <= y < top + h:
                    return i
            return None

        def show_pressed(i):
            draw_tile(i, True)
            self.app.presto.update()
        while True:
            i = await self._tapped(target, show_pressed)
            if i not in grayed:
                return i

    def fit_name(self, text, room):
        """Returns a tile's label and its em size, to fit in a width room: at 26 px, or else 22, or else without an
        ending in brackets such as "(Original Motion Picture Soundtrack)", or else shortened with "..." at 22 px."""
        width = self.text.width
        cut = text.rfind(" (" if text.endswith(")") else " [" if text.endswith("]") else "\n")
        for name in (text, text[:cut] if cut > 0 else text):
            for px in (26, 22):
                if name and width(name, px) <= room:
                    return name, px
        return self.app.fit_text(name, 22, room), 22

    def draw_badge(self, icon, x, y, pen, icon_pen):
        """Draws a round badge centered on x, y, with one of the icons in icons.py on it."""
        vector = self.text.vector
        vector.set_antialiasing(ANTIALIAS_X16)  # smoother edges than the texts need
        self.display.set_pen(pen)
        vector.draw(Polygon().circle(x, y, BADGE_RADIUS))
        self.display.set_pen(icon_pen)
        for polygon in icon_polygons(icon, x, y, BADGE_RADIUS // 2):
            vector.draw(polygon)
        vector.set_antialiasing(ANTIALIAS_X4)

    async def choose(self, title, rows, leave=None, tabs=(), tab=0, numbered=False, disabled=(), chosen=None, info=False,
                     grayed=False, on_switch=None, columns=()):
        """Shows a screen and returns the tapped row's index, LEAVE (the word leave, or else "Back", was tapped),
        INFO (the i-icon was tapped, which is shown if info is set), or FIRST_TAB + the tapped tab's index.

        rows: up to 6 of (label, detail or None, value), where value is a text, or whether a switch is on. A tapped
        switch is changed right here, and on_switch(index, whether it's on now) called.
        disabled: indexes of rows that are grayed out and can't be tapped. chosen: index of a highlighted row.
        grayed: True if all rows are grayed out, or the indexes of those that are. They can still be tapped.
        columns: headings below the tabs, for rows whose value is a tuple of texts."""
        clean = self.text.clean
        rows = [(clean(label), clean(detail) if detail else None, value) for label, detail, value in rows]
        title = clean(title)
        # All at once: loading the font again for every line is what takes the time
        self.text.prepare(title, *[(row[0] + (row[1] or "")) for row in rows])

        title_end = self._draw_header(title, leave or tr("Back"))
        if info:
            self.display.set_pen(self.accent)
            self.text.vector.draw(Polygon().circle(title_end + 26, 48, 13))
            self.write(self.dark, "i", title_end + 26 - self.text.width("i", 21) // 2, 48, 21)
        if tabs:
            self._draw_tabs(tabs, tab)
        top = TAB_TOP + TAB_HEIGHT + 14 if tabs else HEADER_BOTTOM + 8
        if columns:
            for i, heading in enumerate(reversed(columns)):
                self.write_right(self.accent, heading, self.width - MARGIN - PADDING - i * COLUMN_WIDTH, top + 5, 17)
            top += 24
        room = (CARD_BOTTOM - top) // max(1, len(rows))
        edges = [top]  # the rows' top edges, and the last one's bottom edge
        for _, detail, _ in rows:
            edges.append(edges[-1] + min(ROW_HEIGHT if detail else LOW_ROW_HEIGHT, room))

        def draw_row(i, pressed=False):
            self._draw_row(rows, i, edges[i], edges[i + 1] - edges[i], pressed or i == chosen, numbered,
                           self.disabled if grayed is True or grayed and i in grayed or i in disabled else self.accent if i == chosen else self.white)
        for i in range(len(rows)):
            draw_row(i)
        self.app.presto.update()

        def target(x, y):
            """Returns what's at a place on the screen, in choose()'s terms, or None."""
            if y < HEADER_BOTTOM:
                return LEAVE if x >= self.width - 160 else INFO if info and x >= title_end - 10 else None
            if tabs and y < top:
                return FIRST_TAB + min(len(tabs) - 1, x * len(tabs) // self.width)
            for row in range(len(rows)):
                if edges[row] <= y < edges[row + 1]:
                    return None if row in disabled else row
            return None

        def show_pressed(what):
            if what >= FIRST_TAB:
                self._draw_tabs(tabs, what - FIRST_TAB)
            else:
                draw_row(what, True)
            self.app.presto.update()
        while True:
            what = await self._tapped(target, show_pressed)
            if not (0 <= what < FIRST_TAB and isinstance(rows[what][2], bool)):
                return what
            # Only this row: drawing the whole screen again takes several times as long
            label, detail, value = rows[what]
            rows[what] = label, detail, not value
            draw_row(what)
            self.app.presto.update()
            on_switch(what, not value)

    def _draw_tabs(self, tabs, selected):
        r = TAB_HEIGHT // 2
        self.rounded(self.card, MARGIN, TAB_TOP, self.width - 2 * MARGIN, TAB_HEIGHT, (r, r, r, r))
        w = (self.width - 2 * MARGIN) // len(tabs)
        for i, name in enumerate(tabs):
            x = MARGIN + i * w
            if i == selected:
                self.rounded(self.accent, x + 4, TAB_TOP + 4, w - 8, TAB_HEIGHT - 8, (r - 4, r - 4, r - 4, r - 4))
            self.write(self.dark if i == selected else self.gray, name,
                       x + (w - self.text.width(name, 19)) // 2, TAB_TOP + r, 19)

    def _draw_row(self, rows, i, y, height, pressed, numbered, label_pen):
        label, detail, value = rows[i]
        left, right = MARGIN + PADDING, self.width - MARGIN - PADDING
        r_top = CARD_RADIUS if i == 0 else 0
        r_bottom = CARD_RADIUS if i == len(rows) - 1 else 0
        self.rounded(self.card_pressed if pressed else self.card, MARGIN, y, self.width - 2 * MARGIN, height,
                     (r_top, r_top, r_bottom, r_bottom))
        if i and not pressed:
            self.display.set_pen(self.line)
            self.display.rectangle(left, y, right - left, 1)
        middle = y + height // 2

        if isinstance(value, bool):
            right -= 54
            self.rounded(self.accent if value else self.switch_off, right, middle - 15, 54, 30, (15, 15, 15, 15))
            self.display.set_pen(self.white)
            self.text.vector.draw(Polygon().circle(right + (39 if value else 15), middle, 11))
        elif isinstance(value, tuple):  # one text per column, the last one stands out
            edge = right
            for j, text in enumerate(reversed(value)):
                pen = self.gray if j and label_pen != self.disabled else label_pen
                right = self.write_right(pen, text, edge - j * COLUMN_WIDTH, middle, 22)
        elif value:
            right = self.write_right(self.gray, value, right, middle, 18)
        if numbered:
            self.write(self.accent, str(i + 1), left, middle, 26)
            left += 36

        big, small, up, down = (21, 16, 10, 14) if numbered or detail and height < 60 else (24, 17, 12, 16)
        room = right - left - 12
        fit = self.app.fit_text
        if detail:
            self.write(label_pen, fit(label, big, room), left, middle - up, big)
            self.write(self.gray, fit(detail, small, room), left, middle + down, small)
        else:
            self.write(label_pen, fit(label, big, room), left, middle, big)
