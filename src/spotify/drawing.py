"""Drawing the player: covers, texts, the track info, the control buttons, the pill for problems and the progress
line."""
import math
import time
import jpegdec

from touch import Button

from spotify.common import album_and_year, track_key
from spotify.leds import dark_led_color, perceived_brightness
from picovector import ANTIALIAS_X4, ANTIALIAS_X16, Polygon

# --- Progress line ---
PROGRESS_HEIGHT = 4             # px
PROGRESS_STEP = 4               # px it grows at a time, as each step updates the whole screen

# --- Pill: the rounded bar for problems ---
PILL_HEIGHT = 62                # px
PILL_MARGIN = 16                # px between a pill and the edge of the screen

# --- Control buttons ---
MENU_BUTTON_SIZE = 90           # px; the invisible square in the top right corner that opens the menu
BUTTON_RADIUS = 48              # px; the disc behind the icon of Previous, Next and Play/Pause
MENU_BUTTON_RADIUS = 32         # px; the same for Menu, which has a disc only when it's pressed
PLAY_ZONE_HEIGHT = 0.25         # share of the screen's height, at the bottom, that is Play/Pause

# --- Frosted backdrops behind the controls ---
# The display can't blend colours, so a see-through dark tint is faked with a checkerboard of dark pixels.
FROST_COLOR = (10, 10, 10)      # not (0, 0, 0): black pixels on layer 1 are transparent
ZONE_GAP = 4                    # px of clear album art on each side of a border between frosted tap zones

def frost_rect(display, x, y, w, h):
    """Frosts a rectangle with the current pen. Drawn as 45° lines, each one pixel per row, on every
    diagonal with an even x+y, so neighbouring frosted areas mesh into one checkerboard."""
    start = x + y + (x + y) % 2
    for s in range(start, x + y + w + h - 1, 2):
        x0 = max(x, s - (y + h - 1))
        x1 = min(x + w - 1, s - y)
        display.line(x0, s - x0, x1, s - x1)

def frost_rect_dark(display, x, y, w, h):
    """Like frost_rect(), but darker: two of every three rows and columns are filled, leaving one pixel in nine clear."""
    for col in range(x, x + w, 3):
        display.rectangle(col, y, 2, h)
    for row in range(y, y + h, 3):
        display.rectangle(x, row, w, 2)

def add_triangle(polygon, x, y, w, h, r, direction):
    """Adds a triangle with rounded corners of radius r, pointing right (direction 1) or left (-1).
    x: the middle of its upright side. y: its vertical middle."""
    corners = ((r, r - h / 2), (w - r, 0), (r, h / 2 - r))  # the centres of the corners' arcs, clockwise
    points = []
    for i in range(3):
        (x0, y0), (x1, y1), (x2, y2) = corners[i - 1], corners[i], corners[(i + 1) % 3]
        start = math.atan2(x0 - x1, y1 - y0)  # the directions in which the two sides face
        turn = (math.atan2(x1 - x2, y2 - y1) - start) % (2 * math.pi)
        for step in range(7):
            angle = start + turn * step / 6
            points.append((x + direction * (x1 + r * math.cos(angle)), y + y1 + r * math.sin(angle)))
    polygon.path(*points)

def add_spoke(polygon, center, degrees, inner, outer, inner_width, outer_width):
    """Adds a four-sided band along a line from the center, at an angle clockwise from 12 o'clock, from inner to outer
    px away from it (inner negative: starting behind it), tapering from inner_width to outer_width."""
    x, y = center
    dx, dy = math.sin(math.radians(degrees)), -math.cos(math.radians(degrees))
    points = []
    for distance, width, side in ((inner, inner_width, -1), (outer, outer_width, -1), (outer, outer_width, 1),
                                  (inner, inner_width, 1)):
        half = side * width / 2
        points.append((x + dx * distance - dy * half, y + dy * distance + dx * half))
    polygon.path(*points)

def icon_polygon(icon, x, y, radius):
    """Returns a control button's icon, centered on x, y and sized for a disc of a radius."""
    polygon = Polygon()
    s = radius / 34  # the sizes below are for a disc of 34 px

    def triangle(left, w, direction):
        add_triangle(polygon, x + left * s, y, w * s, 30 * s, 3 * s, direction)

    def bar(left, top, w, h, r):
        polygon.rectangle(round(x + left * s), round(y + top * s), round(w * s), round(h * s), (round(r * s),) * 4)
    if icon == "play":
        triangle(-11, 26, 1)  # a bit to the right, where it looks centered
    elif icon == "pause":
        for left in (-12, 4):
            bar(left, -15, 8, 30, 3)
    elif icon == "menu":
        for top in (-12, -2, 8):
            bar(-16, top, 32, 4, 2)
    else:  # next, and its mirror image for previous
        direction = 1 if icon == "next" else -1
        triangle(-direction * 15, 22, direction)
        bar(10 if icon == "next" else -15, -15, 5, 30, 2)
    return polygon

class ControlButton():
    """Represents a control button with an icon on a disc in the cover's accent colour, and a touch area."""
    def __init__(self, menu, name, icon, bounds, center, on_press=None, update=None):
        self.name = name
        self.enabled = False
        self.menu = menu  # for its colours
        self.center = center
        self.icon = icon

        self.button = Button(*bounds)
        self.on_press = on_press
        self.update = update

    def is_pressed(self, state):
        """Checks if the button is enabled and currently pressed."""
        return self.enabled and self.button.is_pressed()

    def draw(self, state):
        """Draws the button icon if enabled. Menu's has no disc, as it matters less than the others."""
        if self.enabled:
            self.draw_icon(bare=self.icon == "menu")

    def draw_icon(self, icon=None, disc=None, bare=False):
        """Renders an icon (default: the button's current one) on a disc at the button's center.
        disc: the disc's pen, if not the accent colour. bare: just the icon, in the accent colour."""
        x, y = self.center
        radius = MENU_BUTTON_RADIUS if self.icon == "menu" else BUTTON_RADIUS
        display, vector = self.menu.display, self.menu.text.vector
        vector.set_antialiasing(ANTIALIAS_X16)  # smoother edges than the texts need
        display.set_pen(self.menu.accent if disc is None else disc)
        if not bare:
            vector.draw(Polygon().circle(x, y, radius))
            display.set_pen(self.menu.dark)
        vector.draw(icon_polygon(icon or self.icon, x, y, radius))
        vector.set_antialiasing(ANTIALIAS_X4)


class Drawing:
    """The Spotify app's methods for drawing."""

    def show_startup_message(self, title, *lines):
        """Shows a message below the PrestoDeck icon on the startup screen."""
        self.clear(1)
        self.display.set_layer(1)
        title_y = self.startup_text_y - 15 * len(lines)  # the title and lines centered together
        self.draw_centered(title, title_y, 24, self.colors.WHITE)
        for i, line in enumerate(lines):
            self.draw_centered(line, title_y + 35 + 30 * i, 18, self.colors.WHITE)
        self.presto.update()

    def show_message(self, title, subtitle):
        """Shows a short message in the middle of an otherwise empty screen."""
        self.menu.clear()
        self.draw_centered(title, self.center_y - (20 if subtitle else 0), 30, self.colors.WHITE)
        self.draw_centered(subtitle, self.center_y + 22, 21, self.menu.gray)
        self.presto.update()

    def draw_centered(self, text, y, px, color, center_x=None, max_width=None):
        """Draws text of em size px centered on center_x (default: the screen's center), the middle of
        its capitals at y, cropped to max_width."""
        center_x = self.center_x if center_x is None else center_x
        text = self.fit_text(self.text.clean(text), px, max_width or self.width - 40)
        self.display.set_pen(color)
        self.text.draw(text, center_x - self.text.width(text, px) // 2, y, px)

    def draw_qr_code(self, text, top, center_x=None, box=200):
        """Draws a QR code in a white square of size box on layer 0, centered on center_x (default: the
        screen's center). Longer texts get more, not bigger, squares, so equal boxes look the same size.

        Returns its bottom y, or None if unavailable."""
        try:
            import qrcode
        except ImportError:
            return None
        code = qrcode.QRCode()
        code.set_text(text)
        size, _ = code.get_size()
        quiet = 4  # white border modules required around a QR code
        module = max(1, box // (size + 2 * quiet))
        left = (self.center_x if center_x is None else center_x) - box // 2
        margin = (box - size * module) // 2  # quiet zone, plus what's left over from rounding

        self.display.set_layer(0)
        self.display.set_pen(self.colors.WHITE)
        self.display.rectangle(left, top, box, box)
        self.display.set_pen(self.colors.BLACK)
        for x in range(size):
            for y in range(size):
                if code.get_module(x, y):
                    self.display.rectangle(left + margin + x * module, top + margin + y * module, module, module)
        self.display.set_layer(1)
        self.display.rectangle(left, top, box, box)  # transparent, as the menus fill layer 1, see Menu.clear()
        return top + box

    def frost_tap_zones(self):
        """Frosts each tap zone, with a gap of clear album art between them, to show where to tap."""
        g, half, top, menu = ZONE_GAP, self.width // 2, self.play_top, MENU_BUTTON_SIZE
        menu_left = self.width - menu
        self.display.set_layer(1)
        self.display.set_pen(self.display.create_pen(*FROST_COLOR))
        # The two parts of Next overlap by a row: the Presto leaves out an end pixel of each frosting line,
        # which left a clear seam between them
        for zone in (
            (0, 0, half - g, top - g),                                         # Previous
            (half + g, 0, menu_left - half - 2 * g, menu + g),                 # Next, beside Menu
            (half + g, menu + g - 1, self.width - half - g, top - menu - 2 * g + 1),  # Next, below Menu
            (menu_left + g, 0, menu - g, menu - g),                            # Menu
            (0, top + g, self.width, self.height - top - g),                   # Play/Pause
        ):
            frost_rect(self.display, *zone)

    def draw_pill(self, width, top):
        """Draws a rounded bar for contents of a width."""
        self.display.set_layer(1)
        width += 48
        r = PILL_HEIGHT // 2
        self.menu.rounded(self.display.create_pen(20, 19, 18), (self.width - width) // 2, top, width, PILL_HEIGHT,
                          (r, r, r, r))

    def show_problem(self, text):
        """Draws a message in a bar at the top."""
        px = 24
        if self.text.width(text, px) > self.width - 2 * PILL_MARGIN - 48:  # 48: see draw_pill
            px = 21
        self.draw_pill(self.text.width(text, px), PILL_MARGIN)
        self.draw_centered(text, PILL_MARGIN + PILL_HEIGHT // 2, px, self.colors.WHITE)

    def progress_width(self):
        """Returns how many px of the progress line are filled, in whole PROGRESS_STEPs."""
        ms_left = self.seconds_left() * 1000 if self.state.is_playing else self.paused_ms_left
        played = min(1, max(0, 1 - ms_left / self.track_ms))
        return int(self.width * played) // PROGRESS_STEP * PROGRESS_STEP

    def draw_progress(self, filled):
        """Draws the progress line along the bottom edge, with filled px of it in the cover's colour."""
        top = self.height - PROGRESS_HEIGHT
        self.display.set_layer(1)
        self.display.set_pen(self.display.create_pen(*FROST_COLOR))
        self.display.rectangle(0, top, self.width, PROGRESS_HEIGHT)
        self.display.set_pen(self.menu.accent)
        self.display.rectangle(0, top, filled, PROGRESS_HEIGHT)

    def show_cover(self, img, top=None):
        """Draws a cover and sets the menu's and the LEDs' colours to match it. Returns True if it was drawn."""
        rgb = self.show_image(img, top)
        if rgb is None:
            return False
        self.menu.set_color(rgb)
        led_rgb = dark_led_color(rgb)
        print(f"Cover RGB={rgb} br={perceived_brightness(*rgb)} hold={led_rgb}")
        self.hold_led_color(led_rgb)
        return True

    def average_color(self, x, y, size):
        """Returns the average (r, g, b) of a square on layer 0, from a grid of about 20 x 20 of its pixels."""
        pixels = memoryview(self.display)  # RGB565: 5, 6 and 5 bits in 2 bytes per pixel, the high byte first
        step = max(1, size // 20)
        red = green = blue = count = 0
        for row in range(y + step // 2, y + size, step):
            for column in range(x + step // 2, x + size, step):
                i = 2 * (row * self.width + column)
                pixel = pixels[i] << 8 | pixels[i + 1]
                red += pixel >> 11
                green += pixel >> 5 & 63
                blue += pixel & 31
                count += 1
        return red * 255 // (31 * count), green * 255 // (63 * count), blue * 255 // (31 * count)

    def show_image(self, img, top=None):
        """Displays an album cover image in the middle of the screen, or with its top edge at top.
        Returns its average colour, or None if it wasn't drawn."""
        if not img:
            return None
        if self.drawn_image[0] is img and self.drawn_image[1] == top:  # e.g. after the menu: copy, don't decode again
            memoryview(self.display)[:] = self.drawn_pixels  # layer 0's pixels. ~70 ms, decoding takes ~450 ms.
            return self.drawn_image[2]
        try:
            self.j.open_RAM(memoryview(img))

            img_width, img_height = self.j.get_width(), self.j.get_height()
            img_x = (self.width - img_width) // 2
            img_y = (self.height - img_height) // 2 if top is None else top

            if img_width < self.width or img_height < self.height or top is not None:
                self.clear(0)
            self.display.set_layer(0)
            self.j.decode(img_x, img_y, jpegdec.JPEG_SCALE_FULL, dither=True)
            rgb = self.average_color(img_x, img_y, img_width)  # covers are square
            self.drawn_pixels[:] = memoryview(self.display)
            self.drawn_image = img, top, rgb
            return rgb
        except Exception as e:
            print("Failed to load image:", e)
            return None

    def fit_text(self, text, px, max_width):
        """Trims a cleaned text to fit within max_width at em size px, appending '...' if cropped."""
        if self.text.width(text, px) <= max_width:
            return text
        # The longest start that fits with "...". Measured in one pass: measuring each shorter text took ~2.5 ms each.
        advances, scale = self.text.advances, self.text._set_size(px)  # width() loaded the glyphs
        dots = 3 * advances.get(ord("."), 0)
        total, fits = 0, 0
        for i, ch in enumerate(text[:-1]):
            total += advances.get(ord(ch), 0)
            if int((total + dots) * scale + 0.5) <= max_width:
                fits = i + 1
        return text[:fits] + "..."

    def start_track_info(self, track):
        """Makes display_loop show a track's name and artists, with a fact if there is one, for TRACK_INFO_DURATION."""
        self.track_fact = self.tops.fact(track) if self.settings["personal_facts"] else None
        self.track_shown_at = time.time()

    def show_track_info(self):
        """Draws track name, artist, album and a fact, if there is one, on a darkly frosted band along the bottom."""
        if not self.state.track:
            return

        name_px = 40
        artist_px = 27
        small_px = 21  # the album and the fact
        bar_x, text_x = 24, 42

        # Cleaning and fitting take a while for some scripts, and the band is redrawn on every tap
        key = track_key(self.state.track)
        if self.track_text[0] != key:
            max_width = self.width - text_x - bar_x  # the same margin on the right as before the bar
            track_name = self.text.clean(self.state.track.get("name", ""))
            artists = self.text.clean(", ".join([a.get("name", "") for a in self.state.track.get("artists", [])]))
            album, year = album_and_year(self.state.track)
            album = self.text.clean(album)
            self.text.prepare(track_name, artists, album, "·")
            if album and year:
                year = " · " + year
            album = self.fit_text(album, small_px, max_width - self.text.width(year, small_px))  # the year always fits
            self.track_text = (key, self.fit_text(track_name, name_px, max_width),
                               self.fit_text(artists, artist_px, max_width), album + year)
        _, track_name, artists, album = self.track_text
        self.text.prepare(track_name, artists, album)  # another screen's text may have replaced the font meanwhile

        self.display.set_layer(1)

        # The last line stays in place, so with small lines below them, the names move up
        small = []
        if album and self.settings["album_info"]:
            small.append((album, self.display.create_pen(230, 226, 218)))
        if self.track_fact:
            small.append((self.track_fact, self.menu.accent))
        name_y = self.height - 33 - (42, 86, 115)[len(small)]

        # Full-width background band. The y's are the middle of the capitals, so this leaves room for accents above.
        top = name_y - 40
        self.display.set_pen(self.display.create_pen(*FROST_COLOR))
        frost_rect_dark(self.display, 0, top, self.width, self.height - top)

        # A bar in the cover's colour holds the names together
        self.display.set_pen(self.menu.accent)
        self.display.rectangle(bar_x, name_y - 14, 4, 71)

        # Each text has a shadow, to stand out from a bright cover between the frosting
        lines = [(track_name, name_y, name_px, self.colors.WHITE, 2), (artists, name_y + 42, artist_px, self.colors.WHITE, 2)]
        for i, (text, pen) in enumerate(small):
            lines.append((text, name_y + 86 + 29 * i, small_px, pen, 1))
        for text, y, px, pen, shadow in lines:
            self.display.set_pen(self.colors._BLACK)
            self.text.draw(text, text_x + shadow, y + shadow, px)
            self.display.set_pen(pen)
            self.text.draw(text, text_x, y, px)

    def show_button_feedback(self):
        """Draws the feedback icon centered in the pressed button's zone."""
        if not self.feedback_button_ref or not self.feedback_icon_name:
            return
        self.display.set_layer(1)
        button = self.feedback_button_ref
        if self.showing_controls:  # every icon is shown already, so the pressed one lights up
            button.draw_icon(disc=self.colors.WHITE)
            return
        button.draw_icon(self.feedback_icon_name)
