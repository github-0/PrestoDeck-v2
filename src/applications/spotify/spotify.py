import gc
import math
import random
import time
import jpegdec
import pngdec
import uasyncio as asyncio
import machine
import network

from touch import Button

from applications.spotify.facts import (MENU_SIZE, PERIODS, TopLists, clear_cache, image_url, rank_text)
from applications.spotify.spotify_client import NO_LOGIN, Session, SpotifyWebApiClient, SpotifyWebApiError
from picovector import ANTIALIAS_X4, ANTIALIAS_X16, Polygon

from base import BaseApp
from clock import UTC_OFFSETS, detect_time_zone, local_time, summer_dates_text, utc_text
from connection import Connection
from language import tr
from menu import FIRST_TAB, INFO, LEAVE, Menu, MenuTimeout
from vectortext import VectorText
import language
import settings
import version
import wifi_setup
try:
    import secrets
except ImportError:
    secrets = None  # optional: Wi-Fi and Spotify details can both be entered on the Presto

# --- Spotify polling ---
SPOTIFY_POLL_INTERVAL = 10      # seconds between Spotify API state polls
SLOW_POLL_AFTER = 600           # seconds without music or a tap before polling only every SLOW_POLL_INTERVAL seconds
SLOW_POLL_INTERVAL = 30         # so it can take this long to notice that music plays again
CHANGE_POLLS = 4                # polls in quick succession when the track should change, until Spotify reports it
CHANGE_POLL_INTERVAL = 1        # seconds between those

# --- Overlay durations ---
TRACK_INFO_DURATION = 5         # seconds track name/artist is shown after a track change
BUTTON_FEEDBACK_DURATION = 1    # seconds the button press icon stays on screen after a tap
NOTICE_DURATION = 3             # seconds an error message is shown after a failed button press
CONTROLS_DURATION = 5           # seconds the music controls are shown once the first track name has gone after startup

# --- Progress line ---
PROGRESS_HEIGHT = 4             # px
PROGRESS_STEP = 4               # px it grows at a time, as each step updates the whole screen

# --- Idle screen ---
IDLE_COVER_INTERVAL = 60        # seconds each idle cover is shown. Each one takes a request to wsrv.nl.
IDLE_TOP_SIZE = 20              # entries from the start of each top list that the idle covers are picked from
IDLE_COVER_SIZE = 312           # px; smaller than the screen, so it's clear that this isn't what's playing
IDLE_COVER_TOP = 28             # px
CLOCK_SIZE = 160                # px
CLOCK_FACE_RADIUS = 220         # px; the analog clock's, to the outer ends of its marks
OPAQUE_BLACK = (0, 0, 8)        # the darkest colour that isn't transparent on layer 1
ZONE_RETRY = 600                # seconds between attempts to detect the time zone, until one works

# --- Pill: the rounded bar for problems ---
PILL_HEIGHT = 62                # px
PILL_MARGIN = 16                # px between a pill and the edge of the screen

# --- Menu ---
MENU_BUTTON_SIZE = 90           # px; the invisible square in the top right corner that opens the menu
MENU_MESSAGE_DURATION = 2       # seconds the result of something done in the menu is shown

# --- Control buttons ---
BUTTON_RADIUS = 48              # px; the disc behind the icon of Previous, Next and Play/Pause
MENU_BUTTON_RADIUS = 32         # px; the same for Menu, which has a disc only when it's pressed
PLAY_ZONE_HEIGHT = 0.25         # share of the screen's height, at the bottom, that is Play/Pause

# --- Frosted backdrops behind the controls ---
# The display can't blend colours, so a see-through dark tint is faked with a checkerboard of dark pixels.
FROST_COLOR = (10, 10, 10)      # not (0, 0, 0): black pixels on layer 1 are transparent
ZONE_GAP = 4                    # px of clear album art on each side of a border between frosted tap zones

# --- Connection problems ---
OFFLINE_AFTER_FAILED_POLLS = 2  # failed polls in a row before the "can't reach" message is shown
WIFI_RETRY_INTERVAL = 30        # seconds between Wi-Fi reconnect attempts while it's down
WIFI_CONNECT_TIMEOUT = 20       # seconds per Wi-Fi connect attempt at startup
ART_RETRY_INTERVAL = 10         # seconds between attempts to fetch album art that failed to load
IMAGE_TIMEOUT = 15              # seconds before an album art request to wsrv.nl is abandoned
COVERS = Connection("wsrv.nl")  # kept open, see connection.py
# Seconds the connection to wsrv.nl may be idle before a request keeps it open. wsrv.nl closes it after 5-10 min.
COVERS_KEEP_OPEN = 240

# --- LED ambient lighting ---
# Set to False to disable minimum LED brightness.
LED_BRIGHTNESS_ENABLED = True
# Perceived brightness (0–255) of the cover's average colour below which the LEDs stop following
# the screen and all 7 show that colour instead.
# Raise to make the override trigger more eagerly; lower to only override very dark albums.
LED_DARK_THRESHOLD = 60
# During that override the average colour is brightened to at least this perceived
# brightness (0–255). Raise to brighten, lower to dim.
LED_MIN_BRIGHTNESS = 34
# RGB colour used instead when the cover is black or has no art.
LED_MIN_COLOR = (50, 30, 10)

class State:
    """Tracks the current state of the Spotify app including playback and UI controls."""
    def __init__(self):
        self.toggle_leds = True
        self.is_playing = False
        self.repeat = False
        self.shuffle = False
        self.track = None
        self.exit = False

        self.latest_fetch = None
    
    def copy(self):
        state = State()
        state.toggle_leds = self.toggle_leds
        state.is_playing = self.is_playing
        state.repeat = self.repeat
        state.shuffle = self.shuffle
        state.exit = self.exit
        state.track = {'id': self.track['id']} if self.track else None # only care about track id
        return state
    
    def __eq__(self, other):
        if not isinstance(other, State) or other is None:
            return False
        return (
            self.toggle_leds == other.toggle_leds and
            self.is_playing == other.is_playing and
            self.repeat == other.repeat and
            self.shuffle == other.shuffle and
            self.exit == other.exit and
            (self.track or {}).get('id') == (other.track or {}).get('id')
        )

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

    def draw_icon(self, icon=None, center_y=None, disc=None, bare=False):
        """Renders an icon (default: the button's current one) on a disc at the button's center, or at center_y
        if given. disc: the disc's pen, if not the accent colour. bare: just the icon, in the accent colour."""
        x, y = self.center
        if center_y is not None:
            y = center_y
        radius = MENU_BUTTON_RADIUS if self.icon == "menu" else BUTTON_RADIUS
        display, vector = self.menu.display, self.menu.text.vector
        vector.set_antialiasing(ANTIALIAS_X16)  # smoother edges than the texts need
        display.set_pen(self.menu.accent if disc is None else disc)
        if not bare:
            vector.draw(Polygon().circle(x, y, radius))
            display.set_pen(self.menu.dark)
        vector.draw(icon_polygon(icon or self.icon, x, y, radius))
        vector.set_antialiasing(ANTIALIAS_X4)

class Spotify(BaseApp):
    """Main Spotify app managing playback controls, track display, and UI interactions."""
    def __init__(self):
        super().__init__(ambient_light=True, full_res=True, layers=2)
        self.led_hold = None  # the colour hold_led_color() holds the LEDs at, or None while they follow the screen
        self.settings = settings.load()
        language.use(self.settings["language"])

        self.display.set_layer(0)
        icon = pngdec.PNG(self.display)
        icon.open_file("applications/spotify/icon.png")
        icon.decode(self.center_x - icon.get_width()//2, self.center_y - icon.get_height()//2 - 20)
        self.presto.update()
        # Startup texts are centered in the space between the icon and the bottom of the screen
        self.startup_text_y = (self.center_y - 20 + icon.get_height()//2 + self.height) // 2

        self.text = VectorText(self.display)
        self.menu = Menu(self)
        self.track_text = (None, "", "", "")  # track_key() of the track whose name, artists and album are prepared, and them
        self.display.set_layer(1)
        self.draw_centered(tr("Connecting to WiFi"), self.startup_text_y, 29, self.colors.WHITE)
        self.presto.update()

        self.asleep = False           # the screen and LEDs are off, see sleep_loop()
        self.showing_clock = False    # the idle screen's clock is on screen, set by display_loop
        self.active_at = time.time()  # when music last played or the screen was tapped
        loop = asyncio.get_event_loop()
        loop.create_task(self.sleep_loop())
        loop.run_until_complete(self.connect_wifi())

        self.clear(1)
        self.draw_centered(tr("Loading Spotify"), self.startup_text_y, 29, self.colors.WHITE)
        self.presto.update()
        self.spotify_client = self.get_spotify_client()
        # JPEG decoder
        self.j = jpegdec.JPEG(self.display)

        self.state = State()
        self.feedback_button_ref = None
        self.feedback_icon_name = None
        self.feedback_shown_at = None
        self.controls_pending = True   # show the controls, once after startup, when the first track name has gone
        self.showing_controls = False  # the startup controls are on screen, set by display_loop
        self.zone_retry_at = 0     # when zone_due() may be true again after a failure
        self.player_active = False  # whether Spotify had an active player at the last poll
        self.presses = 0           # button presses so far, see poll_loop()
        self.pressing = 0          # button presses whose request hasn't finished yet
        self.track_ends_at = None  # ticks_ms() when the current track ends, if it keeps playing
        self.paused_ms_left = 0    # what was left of the track when it was paused
        self.track_ms = 0          # the length of the track that those two are about
        self.top_used = False      # the My music menu was opened, so the top lists should be kept up to date
        self.cover = (None, None)  # track_key() of the last track whose album art was shown, and the image
        self.wifi_retry_at = time.time()
        self.menu_requested = False  # set by the menu button, handled by display_loop
        self.load_listening_data()
        self.reset_status()
        self.setup_buttons()

    async def connect_wifi(self):
        """Connects to the saved Wi-Fi, retrying until it works and showing why it failed.

        Once a problem is shown, a tap on the screen opens Wi-Fi setup instead."""
        # Wi-Fi survives a soft reboot (e.g. stopping the program in Thonny during Wi-Fi setup). A setup
        # network left running takes the Presto's internet traffic, and just turning it off leaves no
        # route at all, so requests to Spotify fail. Only a hard reset brings the Wi-Fi back to normal.
        if network.WLAN(network.AP_IF).active():
            print("Wi-Fi setup network still running, restarting...")
            machine.reset()

        self.wifi_ssid, self.wifi_password = wifi_setup.load_credentials(secrets)
        if not self.wifi_ssid:
            self.show_startup_message(tr("WiFi not set up"), tr("Tap the screen to set up WiFi"))
            await self.wait_for_tap()
            await self.run_wifi_setup()

        wlan = network.WLAN(network.STA_IF)
        if wlan.isconnected():
            wlan.disconnect()
            await asyncio.sleep(1)
        problem_shown = False
        failed_once = False
        while True:
            # presto.connect() would make 10 attempts of up to 60 s each before returning
            connecting = asyncio.create_task(self.presto.wifi.connect(
                self.wifi_ssid, self.wifi_password, timeout=WIFI_CONNECT_TIMEOUT, retries=1))
            if problem_shown and await self.wait_for_tap(until=connecting.done):
                connecting.cancel()
                await self.run_wifi_setup()
            try:
                await connecting
            except Exception as e:
                print("Wi-Fi connect failed:", e)
            if wlan.isconnected():
                return
            status = wlan.status()
            print("Wi-Fi status:", status)
            if not failed_once:
                # The first attempt after a restart sometimes fails although the details are right
                failed_once = True
                continue
            if status == network.STAT_WRONG_PASSWORD:
                reason = tr("Wrong WiFi password")
            elif status == network.STAT_NO_AP_FOUND:
                reason = tr("WiFi network not found")
            else:
                reason = tr("Can't connect to WiFi")
            self.show_startup_message(reason, tr("Network: {}").format(self.wifi_ssid),
                                      tr("Retrying. Tap the screen to change WiFi-settings."))
            problem_shown = True
            retry_at = time.ticks_add(time.ticks_ms(), 5000)
            if await self.wait_for_tap(until=lambda: time.ticks_diff(time.ticks_ms(), retry_at) >= 0):
                await self.run_wifi_setup()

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

    async def wait_for_tap(self, until=None, on_press=None):
        """Waits for a tap on the screen and returns where it was, or returns None once until() is true.
        Calls on_press(x, y) as soon as the screen is touched."""
        while not (until and until()):
            if self.asleep:  # sleep_loop handles the tap that wakes the screen
                await asyncio.sleep_ms(50)
                continue
            self.touch.poll()
            if self.touch.state:
                self.active_at = time.time()
                where = self.touch.x, self.touch.y
                if on_press:
                    on_press(*where)
                while self.touch.state:  # count the tap when the finger is lifted
                    await asyncio.sleep_ms(20)
                    self.touch.poll()
                return where
            await asyncio.sleep_ms(50)
        return None

    async def run_wifi_setup(self):
        """Runs Wi-Fi setup until the details are saved or it's cancelled, then restarts the Presto."""
        self.show_message(tr("Starting WiFi setup..."), tr("Looking for WiFi networks"))
        setup = wifi_setup.WifiSetup(secrets, self.wifi_saved)
        await setup.start()
        self.show_wifi_setup_screen(setup)
        await self.wait_for_tap()
        machine.reset()

    def wifi_saved(self, ssid):
        self.show_message(tr("WiFi saved"), tr("Restarting..."))
        asyncio.create_task(self.restart_soon())

    async def restart_soon(self):
        await asyncio.sleep(2)  # let the phone receive its response and the message be read
        machine.reset()

    def show_wifi_setup_screen(self, setup):
        """Shows a QR code for joining the setup network, and how to open the setup page from there.

        No QR code for the page: a browser would load it over mobile data, as the setup network has no
        internet. The phone's sign-in window always uses the Wi-Fi."""
        self.clear()
        self.display.set_layer(1)
        self.draw_centered(tr("WiFi setup"), 40, 29, self.colors.WHITE)

        left_x, right_x = self.width // 4, self.width * 3 // 4
        column = self.width // 2 - 20
        steps_y = 90  # first line of both steps' headings
        bottom = self.draw_qr_code(setup.join_qr_text, steps_y + 55, left_x, 170) or steps_y + 55
        self.draw_centered(tr("Password:"), bottom + 60, 18, self.colors.GRAY, left_x, column)
        self.draw_centered(tr("or, with mobile"), steps_y + 90, 18, self.colors.GRAY, right_x, column)
        self.draw_centered(tr("data off, open"), steps_y + 115, 18, self.colors.GRAY, right_x, column)
        self.draw_centered(tr("Tap the screen to cancel"), self.height - 22, 18, self.colors.GRAY)
        # The steps, and what has to be read or typed: larger
        self.draw_centered(tr("1. Scan to join"), steps_y, 24, self.colors.WHITE, left_x, column)
        self.draw_centered(tr("the network"), steps_y + 35, 24, self.colors.WHITE, left_x, column)
        self.draw_centered(tr("2. Tap \"Sign in\""), steps_y, 24, self.colors.WHITE, right_x, column)
        self.draw_centered(tr("on your phone"), steps_y + 35, 24, self.colors.WHITE, right_x, column)
        self.draw_centered(setup.url, steps_y + 145, 21, self.colors.WHITE, right_x, column)
        self.draw_centered(wifi_setup.AP_SSID, bottom + 30, 24, self.colors.WHITE, left_x, column)
        self.draw_centered(setup.password, bottom + 90, 24, self.colors.WHITE, left_x, column)
        self.presto.update()

    def load_listening_data(self):
        """Starts with what was saved about the user's listening, if anything."""
        self.tops = TopLists()
        self.last_track = None  # the last track shown, which stays when there's no active player any more

    def has_access(self, scope):
        """Whether the user lets the Presto use a Spotify scope. None: one that the player itself needs."""
        return scope is None or scope in self.spotify_client.session.scopes

    def can_save(self):
        return self.has_access("user-library-read") and self.has_access("user-library-modify")

    # The menu's screens return True once they have restarted the player, so the screens before them close too.

    async def show_menu(self):
        """Shows the menu until something in it leads back to the player."""
        while self.touch.state:  # the finger may still be on the menu button, where the menu has its Close
            await asyncio.sleep_ms(10)
            self.touch.poll()
        left = False
        while not left:
            # The first rows are for the track on screen: add it to the liked songs, or play its first artist or its
            # album. Grayed out for a local file, or if there's no player to play on.
            track = self.state.track
            if track:
                spotify_track = bool(track_id(track))  # not for a local file
                no_player = spotify_track and not self.can_play()

                def play_hint(text):
                    return (tr("No active Spotify player") if no_player else text if spotify_track else
                            tr("Not on Spotify"))
                artist = track["artists"][0]["name"] if track["artists"] else ""  # a local file may have none
                track_rows = (
                    (82, ((track["name"], tr("Not on Spotify") if not spotify_track else tr("Add to liked songs")
                           if self.can_save() else tr("Needs access"), "heart", False),)),
                    (82, ((artist, play_hint(tr("Play artist")), "play", False),)),
                    (82, ((track["album"]["name"], play_hint(tr("Play album")), "play", False),)))
                grayed = (1, 2) if no_player else () if spotify_track else (0, 1, 2)
            else:
                track_rows = ((82, ((tr("Nothing is playing"), None, None, False),)),)
                grayed = (0,)
            first = len(track_rows)  # the index of My music
            row = await self.menu.choose_tile(tr("Menu"), track_rows + (
                (82, ((tr("My music"), None if self.has_access("user-top-read") else tr("Needs access"), None, True),
                      (tr("Settings"), None, None, False))),), leave=tr("Close"), grayed=grayed)
            if row == first:
                if not self.has_access("user-top-read"):
                    await self.change_access("personal")
                if self.has_access("user-top-read"):
                    left = await self.show_top()
            elif row == first + 1:
                await self.show_settings()
            elif row == 0:  # grayed out when there's no track, so this is the liked songs row
                if not self.can_save():
                    await self.change_access("save")
                if self.can_save():
                    left = await self.save_track()
            elif row in (1, 2):
                left = await self.play_from_list("context", [track["artists"][0] if row == 1 else track["album"]], 0)
            else:
                self.restart_player()
                left = True

    async def show_settings(self):
        while True:
            current = self.settings["language"]
            row = await self.menu.choose(tr("Settings"), (
                (tr("While playing"), None, None),
                (tr("Idle screen"), None, None),
                (tr("Spotify"), None, None),
                # Also in the other language, for anyone who ended up in the wrong one
                (tr("Language"), "Kieli" if current == "en" else "Language", language.LANGUAGES[current]),
                (tr("WiFi setup"), None, None),
                (tr("App info"), None, None)))
            if row == LEAVE:
                return
            if row == 5:
                await self.show_app_info()
            elif row == 4:
                await self.confirm_wifi_setup()
            elif row == 2:
                await self.show_spotify_settings()
            elif row == 3:
                self.settings["language"] = "fi" if current == "en" else "en"
                settings.save(self.settings)
                language.use(self.settings["language"])
            else:
                await (self.show_switches(tr("While playing"), settings.WHILE_PLAYING) if row == 0 else
                       self.show_idle_settings())

    async def show_spotify_settings(self):
        while True:
            row = await self.menu.choose(tr("Spotify"), (
                (tr("Spotify access"), None, None),
                (tr("Default player"), None,
                 self.fit_text(self.text.clean(self.settings["player_name"]), 18, 180) or tr("Not chosen"))))
            if row == LEAVE:
                return
            await (self.change_access() if row == 0 else self.choose_player())

    async def show_app_info(self):
        """Shows the project page's address and the version, and checks for a newer version meanwhile."""
        async def check():
            try:
                newer = await version.newer_version()
                status = tr("New version available: {}").format(newer) if newer else tr("Up to date")
            except Exception as e:
                print("Failed to check for updates:", repr(e))
                newer, status = None, tr("Couldn't check for updates")
            self.menu.draw_version(version.VERSION, status, bool(newer))

        self.menu.draw_app_info(version.PROJECT_URL)
        self.menu.draw_version(version.VERSION, tr("Checking for updates..."), False)
        checking = asyncio.create_task(check())
        try:
            await self.menu.wait_for_back()
        finally:
            checking.cancel()

    async def show_idle_settings(self):
        """Shows the idle screen's settings. The tab that's open is what the idle screen shows."""
        values = self.settings
        sleep_options = [(minutes, tr("After {}min").format(minutes) if minutes else tr("Never"))
                         for minutes in settings.SLEEP_CHOICES]
        period_options = [(period, tr(name)) for period, name in (("all", "All"),) + PERIODS]
        idle_options = [(seconds, tr("After {}s").format(seconds) if seconds < 60 else
                         tr("After {}min").format(seconds // 60)) for seconds in settings.IDLE_CHOICES]
        style_options = [("digital", tr("Digital")), ("analog", tr("Analog"))]

        def switch(row, on):
            values["summer_time" if values["idle_screen"] == "clock" else settings.IDLE_COVERS[row][0]] = on
            settings.save(values)
        while True:
            screen = values["idle_screen"]
            rows = []
            if screen == "clock":
                if self.zone_due():
                    self.show_message(tr("Detecting time zone..."), "")
                    await self.detect_zone()
                rows = [(tr("Detect time zone"), None, None),
                        (tr("Time zone"), None, utc_text(values["utc_offset"])),
                        (tr("Automatic summer time"), None, values["summer_time"]),
                        (tr("Clock style"), None, dict(style_options)[values["clock_style"]])]
            elif screen == "covers":
                rows = [(tr(name), None, values[key] if self.has_access(scope) else tr("Needs access"))
                        for key, name, _, scope in settings.IDLE_COVERS]
                rows.append((tr("Top lists from"), None, dict(period_options)[values["idle_period"]]))
            if screen != "off":
                rows.append((tr("Show idle screen"), None, dict(idle_options)[values["idle_after"]]))
            rows.append((tr("Turn screen off"), None,
                         sleep_options[settings.SLEEP_CHOICES.index(values["sleep_after"])][1]))
            row = await self.menu.choose(tr("Idle screen"), rows, tabs=(tr("Covers"), tr("Clock"), tr("Off")),
                                         tab=settings.IDLE_SCREENS.index(screen), info=screen == "clock",
                                         on_switch=switch)
            if row == LEAVE:
                return
            if row == INFO:
                await self.show_clock_info()
                continue
            if row >= FIRST_TAB:
                values["idle_screen"] = settings.IDLE_SCREENS[row - FIRST_TAB]
            elif row == len(rows) - 1:
                minutes = await self.menu.pick(tr("Turn screen off"), sleep_options, values["sleep_after"])
                if minutes is not None:
                    values["sleep_after"] = minutes
            elif row == len(rows) - 2 and screen != "off":
                seconds = await self.menu.pick(tr("Show idle screen"), idle_options, values["idle_after"])
                if seconds is not None:
                    values["idle_after"] = seconds
            elif screen == "clock":
                if row == 0:
                    self.show_message(tr("Detecting time zone..."), "")
                    if await self.detect_zone():
                        await self.show_result(tr("Time zone found"), utc_text(values["utc_offset"]))
                    else:
                        await self.show_result(tr("Couldn't detect the time zone"), "")
                elif row == 1:
                    offset = await self.menu.pick_from_grid(
                        tr("Time zone, UTC"), [(o, utc_text(o)[3:]) for o in UTC_OFFSETS], values["utc_offset"])
                    if offset is not None:
                        values["utc_offset"], values["zone_set"], values["zone_name"] = offset, True, ""
                else:
                    style = await self.menu.pick(tr("Clock style"), style_options, values["clock_style"])
                    if style is not None:
                        values["clock_style"] = style
            elif row == len(settings.IDLE_COVERS):
                period = await self.menu.pick(tr("Top lists from"), period_options, values["idle_period"])
                values["idle_period"] = period or values["idle_period"]
            else:  # a kind of covers that needs access
                await self.change_access("personal")
                continue
            settings.save(values)

    async def show_clock_info(self):
        """Explains where the clock's time, time zone and summer time come from."""
        offset, name = self.settings["utc_offset"], self.settings["zone_name"]
        await self.menu.show_info(tr("About the clock"), (
            (tr("Time"), (tr("From Spotify"),)),
            (tr("Time zone, detected automatically"), (utc_text(offset), name.replace("_", " "))) if name else
            (tr("Time zone"), (utc_text(offset),)),
            (tr("Automatic summer time"), summer_dates_text(offset) if self.settings["summer_time"] else (tr("Off"),))))

    async def choose_player(self):
        """Lists the Spotify players that are online, to choose the default player: the one Play starts when no player
        is active."""
        self.show_message(tr("Loading..."), "")
        try:
            devices = await self.spotify_client.devices()
        except Exception as e:
            print("Failed to list players:", e)
            await self.show_result(tr("Couldn't list the players"), error_text(e))
            return
        # Those that can be controlled from here. choose() shows up to 5 rows, the last one is for none.
        devices = [d for d in devices if d["id"] and not d["is_restricted"]][:4]
        ids = [d["id"] for d in devices] + [""]
        rows = [(d["name"], d["type"], None) for d in devices] + [(tr("No default player"), None, None)]
        current = self.settings["player_id"]
        while True:
            row = await self.menu.choose(tr("Default player"), rows, info=True,
                                         chosen=ids.index(current) if current in ids else None)
            if row == LEAVE:
                return
            if row != INFO:
                break
            await self.menu.show_info(tr("Default player"), (
                (None, (tr("When there is no active player, music will start on this player. Only a player that's online can start playing music."),)),
                (None, (tr("Only some players stay online all the time, mainly speakers with Spotify built in and computers with Spotify open. Phones, for example, go offline soon after Spotify moves to the background."),))))
        self.settings["player_id"] = ids[row]
        self.settings["player_name"] = devices[row]["name"] if ids[row] else ""
        settings.save(self.settings)

    def can_play(self):
        """Whether to offer playing something: a player is active, or there's a default player to start."""
        return self.player_active or bool(self.settings["player_id"])

    async def play(self, context_uri=None, uris=None):
        """Plays an artist, an album or tracks, or resumes with neither. Without an active player, starts the default
        player if it's online, or raises NoPlayer."""
        player_id, name = self.settings["player_id"], self.settings["player_name"]
        if self.player_active or not player_id:
            try:
                await self.spotify_client.play(context_uri=context_uri, uris=uris)
            except SpotifyWebApiError as e:
                if e.status != 404 or player_id:
                    raise
                self.player_active = False
                raise NoPlayer("")
            return
        # Spotify's device ids last only "to some extent", so the default player is also found by its name
        target = None
        for device in await self.spotify_client.devices():
            if device["is_active"]:  # one became active since the last poll
                target = device
                break
            if not target and (device["id"] == player_id or device["name"] == name):
                target = device
        if not target:
            raise NoPlayer(name)
        self.spotify_client.session.device_id = target["id"]
        if target["is_active"] or context_uri or uris:
            await self.spotify_client.play(context_uri=context_uri, uris=uris)
        else:
            await self.spotify_client.transfer(target["id"])  # resumes where the music last stopped

    async def show_switches(self, title, switches):
        """Shows the on/off switches for some of the optional features, and the choice of when the track info is shown."""
        # (value, its label in the list, its shorter label on the switches' screen)
        info_options = (("always", "Always", "Always"), ("paused", "Track changes & when paused", "Changes & paused"),
                        ("changes", "Track changes only", "Changes only"), ("never", "Never", "Never"))

        def switch(row, on):
            self.settings[switches[row][0]] = on
            settings.save(self.settings)
        while True:
            row = await self.menu.choose(title, [
                (tr(name), None, tr({o[0]: o[2] for o in info_options}[self.settings[key]])
                 if key == "track_info" else self.settings[key] if self.has_access(scope) else tr("Needs access"))
                for key, name, _, scope in switches], on_switch=switch)
            if row == LEAVE:
                return
            if switches[row][0] == "track_info":
                when = await self.menu.pick(tr("Track info"), [(o[0], tr(o[1])) for o in info_options],
                                            self.settings["track_info"])
                if when is not None:
                    self.settings["track_info"] = when
                    settings.save(self.settings)
            else:
                await self.change_access("personal")  # the only other rows are those that need access

    async def change_access(self, wanted=None):
        """Serves the login page, to change what the Presto may access, until that's done or cancelled.
        wanted: see Relogin."""
        from applications.spotify.relogin import Relogin
        gc.collect()
        relogin = Relogin(self.spotify_client.session, lambda: None, wanted)
        try:
            await relogin.start()
        except Exception as e:
            print("Failed to start login page:", e)
            await self.show_result(tr("Can't start the login page"), tr("Restart the Presto and try again"))
            return
        url = "http://{}/".format(network.WLAN(network.STA_IF).ifconfig()[0])
        self.show_relogin_screen(tr("Tap the screen to cancel"), url, tr("Spotify access"))
        while not relogin.done:
            tapped = await self.wait_for_tap(until=lambda: relogin.done)
            if tapped and not relogin.busy and not relogin.done:
                await relogin.stop()
                return
        self.forget_listening_data()
        await self.show_result(tr("Logged in"), "")  # the phone receives its response meanwhile
        await relogin.stop()

    async def show_result(self, title, subtitle):
        self.show_message(title, subtitle)
        await asyncio.sleep(MENU_MESSAGE_DURATION)

    async def save_track(self):
        self.show_message(tr("Adding..."), "")
        try:
            await self.like(self.state.track["uri"])
        except Exception as e:
            print("Failed to add the track:", e)
            await self.show_result(tr("Couldn't add the track"), error_text(e))
        self.restart_player()
        return True

    async def like(self, uri):
        """Adds a track to the user's liked songs, unless it's there already, and shows which one it was."""
        if await self.spotify_client.is_saved(uri):
            await self.show_result(tr("Song is already in Liked songs"), "")
        else:
            await self.spotify_client.save(uri)
            await self.show_result(tr("Added to Liked songs"), "")

    async def load_tops(self, *keys):
        """Loads those of the top lists, as (kind, period), that aren't known yet. Returns False if one couldn't be.
        Old ones are shown as they are: the player loads them again in the background, see top_list_due()."""
        missing = [key for key in keys if key not in self.tops.lists]
        if missing:
            self.show_message(tr("Loading..."), "")
        for kind, period in missing:
            try:
                await self.tops.load(self.spotify_client, kind, period)
            except Exception as e:
                print("Failed to load top {}: {}".format(kind, e))
                await self.show_result(tr("Couldn't load your top tracks") if kind == "tracks" else
                                       tr("Couldn't load your top artists"), error_text(e))
                return False
            gc.collect()
        return True

    async def show_top(self):
        self.top_used = True
        while True:
            row = await self.menu.choose_tile(tr("My music"), (
                (88, ((tr("Tracks"), tr("Top"), None, False), (tr("Artists"), tr("Top"), None, False))),
                (88, ((tr("Rising"), tr("Ranked higher now"), None, False),
                      (tr("Forgotten"), tr("Played less lately"), None, False))),
                (88, ((tr("Surprise me"), tr("Up to 50 random top tracks of the past year") if self.can_play() else
                       tr("No active Spotify player"), None, True),))))
            if row == LEAVE:
                return False
            if await (self.show_top_list("tracks") if row == 0 else
                      self.show_top_list("artists") if row == 1 else
                      self.show_rising() if row == 2 else
                      self.show_forgotten() if row == 3 else
                      self.play_surprise()):
                return True

    async def show_top_list(self, kind):
        """Shows the user's top 5 for one period at a time. Tapping an entry plays it."""
        period = 0
        if not await self.load_tops((kind, PERIODS[period][0])):
            return False
        while True:
            items = self.tops.lists[(kind, PERIODS[period][0])][:MENU_SIZE]
            row = await self.menu.choose(tr("Top tracks") if kind == "tracks" else tr("Top artists"),
                                         [(item["name"], item["artists"], None) for item in items] or [nothing_row()],
                                         tabs=[tr(name) for _, name in PERIODS], tab=period, numbered=bool(items),
                                         grayed=not self.can_play(), disabled=() if items else (0,))
            if row == LEAVE:
                return False
            if row >= FIRST_TAB:
                if await self.load_tops((kind, PERIODS[row - FIRST_TAB][0])):
                    period = row - FIRST_TAB
            elif await self.play_from_list(kind, items, row):
                return True

    async def show_rising(self):
        """Shows what climbed most from the last 6 months to the last 4 weeks, see TopLists.rising()."""
        return await self.show_found(tr("Rising"), self.tops.rising, (tr("6 months"), tr("4 weeks")))

    async def show_forgotten(self):
        """Shows the past year's favorites that are no longer in the more recent lists."""
        return await self.show_found(tr("Forgotten"), self.tops.forgotten)

    async def show_found(self, title, find, columns=()):
        """Shows the first of what find(kind) returns, as (entry, value of its row), with a tab for tracks and one for
        artists. Tapping a track plays it, followed by the others, also those that don't fit on the screen."""
        kinds = "tracks", "artists"
        tab = 0
        while True:
            kind = kinds[tab]
            if not await self.load_tops(*[(kind, period) for period, _ in PERIODS]):
                return False
            found = find(kind)
            row = await self.menu.choose(title, [(entry["name"], entry["artists"], value)
                                                 for entry, value in found[:MENU_SIZE]] or [nothing_row()],
                                         tabs=(tr("Tracks"), tr("Artists")), tab=tab, columns=columns if found else (),
                                         grayed=not self.can_play(), disabled=() if found else (0,))
            if row == LEAVE:
                return False
            if row >= FIRST_TAB:
                tab = row - FIRST_TAB
            elif await self.play_from_list(kind, [entry for entry, _ in found], row):
                return True

    async def play_surprise(self):
        """Plays a random mix of the user's top tracks."""
        if not await self.load_tops(*[("tracks", period) for period, _ in PERIODS]):
            return False
        mix = self.tops.surprise()
        if not mix:
            await self.show_result(tr("Nothing here yet"), tr("Your top lists change as you listen"))
            return False
        return await self.play_from_list("tracks", mix, 0)

    async def play_from_list(self, kind, items, index):
        """Plays an artist or an album, or a track followed by the rest of its list (kind "tracks"), and restarts the
        player. If that fails, shows why and returns False."""
        self.show_message(tr("Starting..."), items[index]["name"])
        try:
            if kind != "tracks":
                await self.play(context_uri=items[index]["uri"])
            else:
                await self.play(uris=[item["uri"] for item in items[index:] + items[:index]])
        except Exception as e:
            print("Failed to play from a list:", e)
            if isinstance(e, SpotifyWebApiError) and e.status == 404:
                self.player_active = False
            await self.show_result(tr("Couldn't play this"), error_text(e))
            return False
        self.restart_player(show_name=False)  # the track on screen is about to change
        self.expect_track_change()
        return True

    async def show_idle_item(self, shown):
        """Shows what can be done from the idle screen, after a tap on a cover. shown: see idle_item."""
        kind, entry = shown["kind"], shown["entry"]
        while True:
            play = tr("Play this artist") if kind == "idle_artists" else tr("Play this track")
            row = await self.menu.choose_tile(entry["name"], (
                (82, ((play, None if self.can_play() else tr("No active Spotify player"), "play", True),)),
                (82, ((tr("Go to player"), None, None, False), (tr("Go to settings"), None, None, False)))),
                grayed=() if self.can_play() else (0,))
            if row == 0:
                others = [e for e in self.idle_entries(kind, shown["period"]) if e["uri"] != entry["uri"]]  # to go on with
                if await self.play_from_list("artists" if kind == "idle_artists" else "tracks", [entry] + others, 0):
                    return
            elif row == 2:
                await self.show_settings()
            else:
                # The covers may have been turned off in the settings just now
                self.restart_player(idle_item=shown if row == LEAVE and self.idle_kinds() else None)
                return

    async def confirm_wifi_setup(self):
        """Asks whether to start Wi-Fi setup, which ends with a restart of the Presto. Returns if not. Also shows the
        network's name, the Presto's IP address and its MAC address."""
        wlan = network.WLAN(network.STA_IF)
        address = wlan.ifconfig()[0] if wlan.isconnected() else tr("Not connected")
        mac = ":".join("{:02x}".format(b) for b in wlan.config("mac"))
        if await self.menu.choose(tr("WiFi setup"),
                                  ((tr("Start setup"), tr("The Presto restarts afterwards"), None),
                                   (tr("Network"), None, self.wifi_ssid),
                                   (tr("IP address"), None, address),
                                   (tr("MAC address"), None, mac)), disabled=(1, 2, 3)) == 0:
            await self.run_wifi_setup()

    def reset_status(self):
        """Forgets the shown album art and any connection problems, e.g. when restarting the player."""
        self.art_key = None          # track_key() of the track whose album art is on screen
        self.art_attempt_at = 0
        self.art_error = None        # why the current track's album art isn't shown
        self.failed_polls = 0        # polls in a row that couldn't reach Spotify
        self.poll_limited = False    # the last poll was held back by Spotify's request limit
        self.nothing_playing = False
        self.notice = None           # see show_notice()
        self.notice_shown_at = None
        self.polled = False          # the first poll's result is on screen, so display_loop can start drawing
        self.art_changed = False     # new album art on layer 0 that display_loop hasn't shown yet
        self.track_shown_at = None   # when the current track's name started showing
        self.track_fact = None       # the fact shown below the current track's artists, if any
        self.change_polls = 0        # quick polls left, see expect_track_change()
        self.end_polled = False      # the quick polls for the end of the current track have been started
        self.active_at = time.time()
        self.idle_item = None        # what's shown while idle: {kind: its key in IDLE_COVERS, period, entry, caption, cover}
        self.idle_changed_at = 0     # when the idle cover last changed, or failed to
        self.tapped_item = None      # the idle_item that was on screen when it was tapped

    def get_spotify_client(self):
        credentials = getattr(secrets, 'SPOTIFY_CREDENTIALS', None) or {}
        session = Session(credentials)
        if session._needs_token and not session.auth_error:
            if asyncio.get_event_loop().run_until_complete(session._refresh_access_token()):
                session._needs_token = False
            gc.collect()
        return SpotifyWebApiClient(session)

    async def start_relogin(self, reason):
        """Shows the expired-login screen and serves the re-login page on the local network."""
        session = self.spotify_client.session
        if session.auth_error_code == 'invalid_client' and session.client_in_secrets:
            self.show_app_rejected_screen(reason)  # only fixable in secrets.py
            return
        from applications.spotify.relogin import Relogin
        gc.collect()
        url = None
        try:
            self.relogin = Relogin(session, self.relogin_succeeded)
            await self.relogin.start()
            url = "http://{}/".format(network.WLAN(network.STA_IF).ifconfig()[0])
        except Exception as e:
            print("Failed to start re-login page:", e)
        self.show_relogin_screen(reason, url)

    def draw_centered(self, text, y, px, color, center_x=None, max_width=None):
        """Draws text of em size px centered on center_x (default: the screen's center), the middle of
        its capitals at y, cropped to max_width."""
        center_x = self.center_x if center_x is None else center_x
        text = self.fit_text(self.text.clean(text), px, max_width or self.width - 40)
        self.display.set_pen(color)
        self.text.draw(text, center_x - self.text.width(text, px) // 2, y, px)

    def show_relogin_screen(self, reason, url, title=None):
        """Shows why Spotify stopped working (or the given title) and a QR code for the re-login page."""
        self.clear()
        self.display.set_layer(1)
        if title:
            pass
        elif reason == NO_LOGIN:
            title, reason = tr("Connect to Spotify"), tr("No Spotify login yet")
        elif self.spotify_client.session.auth_error_code == 'invalid_client':
            title = tr("Spotify app rejected")
        else:
            title = tr("Spotify login expired")
        self.draw_centered(title, 40, 29, self.colors.WHITE)
        self.draw_centered(reason, 75, 18, self.colors.GRAY)

        qr_bottom = self.draw_qr_code(url, 110) if url else None
        if qr_bottom:
            self.draw_centered(tr("Scan to log in (phone on same WiFi)"), qr_bottom + 35, 20, self.colors.WHITE)
            self.draw_centered(url, qr_bottom + 70, 24, self.colors.WHITE)
        elif url:
            self.draw_centered(tr("To log in, open this on a phone"), 180, 24, self.colors.WHITE)
            self.draw_centered(tr("on the same WiFi:"), 220, 24, self.colors.WHITE)
            self.draw_centered(url, 270, 29, self.colors.WHITE)
        else:
            self.draw_centered(tr("Run adhoc/generate_token.sh"), 200, 24, self.colors.WHITE)
            self.draw_centered(tr("and update secrets.py"), 240, 24, self.colors.WHITE)
        self.presto.update()

    def show_app_rejected_screen(self, reason):
        """Shown when Spotify rejects the app's Client ID or Client Secret."""
        self.clear()
        self.display.set_layer(1)
        self.draw_centered(tr("Spotify app rejected"), 40, 29, self.colors.WHITE)
        self.draw_centered(reason, 75, 18, self.colors.GRAY)
        self.draw_centered(tr("Check client_id and client_secret"), 180, 24, self.colors.WHITE)
        self.draw_centered(tr("in secrets.py, and that the app is"), 220, 24, self.colors.WHITE)
        self.draw_centered(tr("enabled in the Spotify dashboard."), 260, 24, self.colors.WHITE)
        self.draw_centered(tr("Then restart the Presto."), 320, 24, self.colors.WHITE)
        self.presto.update()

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
        return top + box

    def forget_listening_data(self):
        """Starts over after a login, as another user may have logged in."""
        clear_cache()
        self.load_listening_data()

    def relogin_succeeded(self):
        self.forget_listening_data()
        self.show_message(tr("Logged in"), tr("Starting player..."))
        asyncio.create_task(self.resume_after_relogin())

    async def resume_after_relogin(self):
        """Stops the re-login page and restarts the player loops, without rebooting."""
        await asyncio.sleep(2)  # let the phone receive its response and the message be read
        try:
            await self.relogin.stop()
        except Exception as e:
            print("Failed to stop re-login page:", e)
        self.relogin = None
        gc.collect()
        self.restart_player()

    def restart_player(self, show_name=True, idle_item=None):
        """Restarts the player loops after they were stopped, without rebooting. Draws the last track's cover again, or
        idle_item's, so that the screen doesn't stay black until Spotify has answered."""
        was_playing = self.state.is_playing
        self.state = State()
        self.reset_status()
        key, img = self.cover
        if idle_item:
            self.show_cover(idle_item["cover"], IDLE_COVER_TOP)
            self.idle_item = idle_item
            self.idle_changed_at = time.time()
            self.active_at = time.time() - self.settings["idle_after"]
            self.art_changed = self.polled = True  # display_loop adds the text
        elif self.last_track and key == track_key(self.last_track):
            self.show_cover(img)
            self.state.track, self.state.is_playing = self.last_track, was_playing
            self.art_key = key
            if show_name:
                self.start_track_info(self.last_track)
            self.art_changed = self.polled = True
        else:
            self.clear()
            self.presto.update()
        loop = asyncio.get_event_loop()
        loop.create_task(self.touch_handler_loop())
        loop.create_task(self.poll_loop())
        loop.create_task(self.display_loop())

    def setup_buttons(self):
        """Initializes invisible touch zone buttons."""
        def update_always_enabled(state, button):
            button.enabled = True

        def update_play_pause(state, button):
            button.enabled = True
            button.icon = "pause" if state.is_playing else "play"

        async def play_pause(self):
            was_playing = self.state.is_playing
            self.state.is_playing = not was_playing
            if was_playing:
                self.paused_ms_left = time.ticks_diff(self.track_ends_at, time.ticks_ms())
            else:
                self.track_ends_at = time.ticks_add(time.ticks_ms(), self.paused_ms_left)
            try:
                if was_playing:
                    await self.spotify_client.pause()
                else:
                    await self.play()
            except Exception:
                self.state.is_playing = was_playing
                raise
            # Poll soon, but not at once, as Spotify may not report the change yet
            self.state.latest_fetch = time.time() - SPOTIFY_POLL_INTERVAL + CHANGE_POLL_INTERVAL

        async def next_track(self):
            await self.spotify_client.next()
            self.expect_track_change()

        async def previous_track(self):
            await self.spotify_client.previous()
            self.expect_track_change()

        async def menu(self):
            self.menu_requested = True  # display_loop stops the player and shows the menu

        # Earlier buttons take priority in overlap zones. Previous and Next end where Play/Pause starts,
        # so their icons are centered in the part that can be tapped. Menu's and Play/Pause's are centered in
        # their frosted zones, which are ZONE_GAP smaller than the touch areas (see frost_tap_zones).
        self.play_top = int(self.height * (1 - PLAY_ZONE_HEIGHT))
        half, middle = self.width // 2, self.play_top // 2
        menu_left, gap = self.width - MENU_BUTTON_SIZE, ZONE_GAP // 2
        buttons_config = [
            ("Menu", "menu", (menu_left, 0, MENU_BUTTON_SIZE, MENU_BUTTON_SIZE),
             (menu_left + MENU_BUTTON_SIZE // 2 + gap, MENU_BUTTON_SIZE // 2 - gap), menu, update_always_enabled),
            ("Play/Pause", "play", (0, self.play_top, self.width, self.height - self.play_top),
             (half, (self.play_top + self.height) // 2 + gap), play_pause, update_play_pause),
            ("Previous", "previous", (0, 0, half, self.play_top), (half // 2, middle), previous_track,
             update_always_enabled),
            ("Next", "next", (half, 0, self.width - half, self.play_top), (half + half // 2, middle), next_track,
             update_always_enabled),
        ]

        self.buttons = [ControlButton(self.menu, *config) for config in buttons_config]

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

    def run(self):
        """Starts the app's event loops."""
        loop = asyncio.get_event_loop()
        loop.create_task(self.touch_handler_loop())
        loop.create_task(self.poll_loop())
        loop.create_task(self.display_loop())
        loop.run_forever()

    async def touch_handler_loop(self):
        """Handles touch input events and button presses."""
        while not self.state.exit:
            if self.asleep:  # sleep_loop handles the tap that wakes the screen
                await asyncio.sleep_ms(50)
                continue
            self.touch.poll()

            tapped_item = None
            buttons = self.buttons
            if self.touch.state and (self.showing_clock or self.idle_item):
                buttons = ()  # they can't be seen, so a tap only leaves the clock or the cover
                if self.showing_clock:
                    self.active_at = time.time()
                else:
                    self.active_at = time.time()
                    tapped_item = self.idle_item
            for button in buttons:
                button.update(self.state, button)
                if button.is_pressed(self.state):
                    print(f"{button.name} pressed")
                    self.active_at = time.time()
                    self.feedback_button_ref = button
                    self.feedback_icon_name = button.icon
                    self.feedback_shown_at = time.ticks_ms()
                    self.show_button_feedback()
                    self.presto.update()
                    asyncio.create_task(self.press_button(button))
                    break

            # Wait here until the user stops touching the screen, letting the other tasks run meanwhile
            while self.touch.state:
                await asyncio.sleep_ms(10)
                self.touch.poll()
            if tapped_item:
                self.tapped_item = tapped_item  # display_loop stops the player and asks what to do

            await asyncio.sleep_ms(1)

    async def press_button(self, button):
        """Runs a button's action and tells the user if it failed."""
        self.presses += 1
        self.pressing += 1
        try:
            await button.on_press(self)
        except Exception as e:
            print("{} failed: {}".format(button.name, e))
            self.show_notice(error_text(e))
            self.state.latest_fetch = None  # poll now so the screen matches Spotify again
        finally:
            self.pressing -= 1

    def expect_track_change(self):
        """Polls now, and a few times more in quick succession if Spotify doesn't report another track yet."""
        self.change_polls = CHANGE_POLLS
        self.state.latest_fetch = None

    def poll_due(self, state):
        if self.pressing:
            return False  # the answer could be from before or after it
        if not state.latest_fetch:
            return True
        if state.is_playing and state.track and self.seconds_left() < 0 and not self.end_polled:
            self.end_polled = True
            self.expect_track_change()
            return True
        waited = time.time() - state.latest_fetch
        if self.change_polls:
            return waited >= CHANGE_POLL_INTERVAL
        return waited > (SLOW_POLL_INTERVAL if time.time() - self.active_at >= SLOW_POLL_AFTER else
                         SPOTIFY_POLL_INTERVAL)

    def show_notice(self, notice):
        """Shows a message for a moment."""
        self.notice = notice
        self.notice_shown_at = time.time()

    def current_problem(self, now):
        """Returns the message for the pill at the top of the screen, or None."""
        if self.notice and now - self.notice_shown_at < NOTICE_DURATION:
            return self.notice
        if self.failed_polls >= OFFLINE_AFTER_FAILED_POLLS:
            if not network.WLAN(network.STA_IF).isconnected():
                return tr("No WiFi connection")
            if self.poll_limited:
                return limit_message(self.spotify_client.playback_state_limit_left())
            return tr("Can't reach Spotify")
        if self.art_error and self.state.track and track_key(self.state.track) != self.art_key:
            return self.art_error
        if self.nothing_playing and not self.state.track and not self.idle_item:
            return tr("Nothing is playing")
        return None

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

    def top_list_due(self):
        """Returns the (kind, period) of a top list to load in the background now, or None."""
        kinds = self.idle_kinds()
        wanted = self.settings["personal_facts"] or self.top_used or "idle_tracks" in kinds or "idle_artists" in kinds
        if not (wanted and self.has_access("user-top-read")):
            return None
        return self.tops.next_due(self.spotify_client.session.now())

    async def load_top_list(self, kind, period):
        try:
            await self.tops.load(self.spotify_client, kind, period)
        except Exception as e:
            print("Failed to load top {}: {}".format(kind, e))

    def idle_kinds(self):
        """Returns the keys of the idle covers that are turned on and allowed."""
        if self.settings["idle_screen"] != "covers":
            return []
        return [key for key, _, _, scope in settings.IDLE_COVERS if self.settings[key] and self.has_access(scope)]

    def idle_entries(self, kind, period):
        """Returns everything there is to show of a kind of idle covers for a period."""
        return self.tops.lists.get((kind[len("idle_"):], period), [])[:IDLE_TOP_SIZE]

    def idle_cover_due(self):
        now = time.time()
        return (now - self.active_at >= self.settings["idle_after"] and now - self.idle_changed_at >= IDLE_COVER_INTERVAL and
                not self.failed_polls and not self.asleep and self.idle_kinds())

    async def show_next_idle_cover(self, state):
        """Replaces the screen with a smaller cover of something random. display_loop adds the text below it."""
        self.idle_changed_at = time.time()
        shown = self.idle_item["entry"]["uri"] if self.idle_item else None
        wanted = self.settings["idle_period"]
        # A random list first, so that the longest one doesn't get the most turns
        choices = []
        for kind in self.idle_kinds():
            for period, _ in PERIODS:
                entries = [(i, e) for i, e in enumerate(self.idle_entries(kind, period))
                           if e["image"] and e["uri"] != shown]
                if entries and wanted in ("all", period):
                    choices.append((kind, period, entries))
        if not choices:
            return  # nothing loaded yet
        kind, period, entries = random.choice(choices)
        i, entry = random.choice(entries)
        gc.collect()
        img = await get_album_cover(entry["image"], IDLE_COVER_SIZE)
        if state.exit:
            return
        if self.show_cover(img, IDLE_COVER_TOP):
            caption = rank_text(kind[len("idle_"):], period, i + 1)
            self.idle_item = {"kind": kind, "period": period, "entry": entry, "caption": caption, "cover": img}
            self.art_changed = True

    def zone_due(self):
        """Whether the time zone should be detected without being asked: once, when the clock is first used."""
        return (self.settings["idle_screen"] == "clock" and not self.settings["zone_set"] and
                time.time() >= self.zone_retry_at)

    async def detect_zone(self):
        """Detects the clock's time zone and saves it in the settings. Returns whether that worked."""
        self.zone_retry_at = time.time() + ZONE_RETRY
        zone = await detect_time_zone()
        if not zone:
            return False
        self.settings["zone_name"], self.settings["utc_offset"], self.settings["summer_time"] = zone
        self.settings["zone_set"] = True
        settings.save(self.settings)
        return True

    def clock_time(self):
        """Returns the local time, e.g. "20:48", or None if Spotify hasn't told the time yet."""
        session = self.spotify_client.session
        if not session.clock_set:
            return None
        return local_time(session.now(), self.settings["utc_offset"], self.settings["summer_time"])

    def show_clock(self, text):
        """Draws the time on a black screen, hiding the cover below: as digits, or as an analog clock."""
        self.display.set_layer(1)
        self.display.set_pen(self.display.create_pen(*OPAQUE_BLACK))
        self.display.clear()
        if self.settings["clock_style"] == "analog":
            self.draw_analog_clock(*[int(part) for part in text.split(":")])
        else:
            self.draw_centered(text, self.center_y, CLOCK_SIZE, self.colors.WHITE)

    def draw_analog_clock(self, hours, minutes):
        """Draws a clock face: a mark for each minute, longer ones for the hours, and the hour and minute hands."""
        r = CLOCK_FACE_RADIUS
        hour_marks, minute_marks = Polygon(), Polygon()
        for minute in range(60):
            if minute % 15 == 0:
                add_spoke(hour_marks, self.center, minute * 6, r - 36, r, 9, 9)
            elif minute % 5 == 0:
                add_spoke(hour_marks, self.center, minute * 6, r - 26, r, 6, 6)
            else:
                add_spoke(minute_marks, self.center, minute * 6, r - 10, r, 3, 3)
        hour_hand, minute_hand = Polygon(), Polygon()
        add_spoke(hour_hand, self.center, (hours % 12 + minutes / 60) * 30, -12, r * 0.55, 14, 9)
        add_spoke(minute_hand, self.center, minutes * 6, -12, r - 22, 10, 6)
        vector = self.text.vector
        vector.set_antialiasing(ANTIALIAS_X16)  # smoother edges than the texts need
        self.display.set_pen(self.menu.gray)
        vector.draw(minute_marks)
        self.display.set_pen(self.colors.WHITE)
        for polygon in (hour_marks, hour_hand, minute_hand, Polygon().circle(self.center_x, self.center_y, 13)):
            vector.draw(polygon)  # one at a time: where the hands overlap, one polygon would leave a gap
        vector.set_antialiasing(ANTIALIAS_X4)

    def sleep_due(self):
        """Whether there has been no music and no tap for as long as the user chose for turning the screen off."""
        minutes = self.settings["sleep_after"]
        return minutes > 0 and time.time() - self.active_at >= minutes * 60

    async def sleep_loop(self):
        """Turns the screen off when it's due, whatever it shows, and on again after a tap or when music plays."""
        while True:
            if self.asleep:
                self.touch.poll()
                if self.touch.state:
                    while self.touch.state:  # wake once the finger is lifted, so that the tap does nothing else
                        await asyncio.sleep_ms(10)
                        self.touch.poll()
                    self.active_at = time.time() - self.settings["idle_after"]  # so that the idle screen stays if it was shown
                    self.idle_changed_at = time.time()  # and keeps its cover for a full IDLE_COVER_INTERVAL
            # A new cover is drawn before the screen turns on, so that the old one doesn't flash up
            if self.sleep_due() != self.asleep and not (self.asleep and self.art_changed):
                self.set_asleep(not self.asleep)
            await asyncio.sleep_ms(50)

    def set_asleep(self, asleep):
        """Turns the screen's backlight and the LEDs off, or on again. The player goes on, so music wakes them."""
        self.asleep = asleep
        if asleep:
            self.presto.set_backlight(0)
        self.update_leds()
        if not asleep:
            self.presto.set_backlight(1)

    def seconds_left(self):
        """Seconds until the current track ends, negative if it should have ended already."""
        return time.ticks_diff(self.track_ends_at, time.ticks_ms()) / 1000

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

    def reconnect_wifi_if_down(self):
        """Starts a Wi-Fi reconnect if the connection is lost. Doesn't wait for it to finish."""
        wlan = network.WLAN(network.STA_IF)
        if wlan.isconnected() or time.time() - self.wifi_retry_at < WIFI_RETRY_INTERVAL:
            return
        self.wifi_retry_at = time.time()
        print("Wi-Fi is down, reconnecting...")
        try:
            wlan.connect(self.wifi_ssid, self.wifi_password)
        except Exception as e:
            print("Wi-Fi reconnect failed:", e)

    def hold_led_color(self, rgb):
        """Holds all LEDs at rgb, or lets them follow the screen again if rgb is None."""
        # Turning auto_ambient on again restarts its smoothing from black, which dims the LEDs for a moment
        if not LED_BRIGHTNESS_ENABLED or rgb == self.led_hold:
            return
        self.led_hold = rgb
        if not self.asleep and not self.showing_clock:
            self.update_leds()

    def update_leds(self):
        """Turns the LEDs off for the clock and while asleep, or else back to the colour they're held at or the screen's."""
        if self.asleep or self.showing_clock:
            self.set_leds((0, 0, 0))
        elif self.led_hold:
            self.set_leds(self.led_hold)
        else:
            self.presto.auto_ambient_leds(True)

    def set_leds(self, rgb):
        """Sets all LEDs to a colour and stops them following the screen."""
        # While following, the firmware keeps large sums in place of the LEDs' colours, which would flash brightly if
        # shown. Turning it on clears them. It may still be adding to them (~2 ms per pass), so then overwrite them
        # until that's surely over.
        self.presto.auto_ambient_leds(True)
        self.presto.auto_ambient_leds(False)
        end = time.ticks_add(time.ticks_ms(), 5)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            for i in range(7):
                self.presto.set_led_rgb(i, *rgb)

    async def update_album_art(self, state, track, first_try):
        """Fetches a track's album art, unless it's the last one shown, draws it, and sets art_changed if the screen
        changed. state: the calling poll_loop's."""
        self.art_attempt_at = time.time()
        key = track_key(track)
        url = album_image_url(track)
        if self.cover[0] == key:
            img = self.cover[1]
        elif not url:
            img = None
            self.art_error = tr("This track has no album art")
        else:
            self.art_error = tr("Couldn't load the album art")
            img = await get_album_cover(url)
            if state.exit:
                return  # the player stopped meanwhile, e.g. for Wi-Fi setup, so leave the screen alone
        if self.show_cover(img):
            self.cover = key, img
            self.art_key = key
            self.art_error = None
            self.art_changed = True
        elif first_try:
            # Don't leave the previous track's cover behind the new track's name.
            # The screen is now black, so keep the LEDs at their minimum.
            self.clear(0)
            self.hold_led_color(LED_MIN_COLOR)
            self.art_changed = True

    def show_idle_text(self):
        """Draws the name, the artists of a track, and the caption below the idle cover."""
        self.display.set_layer(1)
        below = IDLE_COVER_TOP + IDLE_COVER_SIZE
        entry = self.idle_item["entry"]
        self.draw_centered(entry["name"], below + 34, 27, self.colors.WHITE)
        if entry["artists"]:
            self.draw_centered(entry["artists"], below + 68, 21, self.colors.WHITE)
        self.draw_centered(self.idle_item["caption"], below + (104 if entry["artists"] else 74), 21, self.menu.light_gray)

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
        try:
            self.j.open_RAM(memoryview(img))

            img_width, img_height = self.j.get_width(), self.j.get_height()
            img_x = (self.width - img_width) // 2
            img_y = (self.height - img_height) // 2 if top is None else top

            self.clear(0)
            self.display.set_layer(0)
            self.j.decode(img_x, img_y, jpegdec.JPEG_SCALE_FULL, dither=True)
            return self.average_color(img_x, img_y, img_width)  # covers are square
        except Exception as e:
            print("Failed to load image:", e)
            return None
        
    def fit_text(self, text, px, max_width):
        """Trims a cleaned text to fit within max_width at em size px, appending '...' if cropped."""
        if self.text.width(text, px) <= max_width:
            return text
        while len(text) > 0:
            text = text[:-1]
            if self.text.width(text + "...", px) <= max_width:
                return text + "..."
        return "..."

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
        # Previous and Next show their icon in the middle of the screen, where it looks balanced
        # on its own, rather than in the middle of their tap zone as in the startup controls
        center_y = self.center_y if button.name in ("Previous", "Next") else None
        button.draw_icon(self.feedback_icon_name, center_y)

    async def poll_loop(self):
        """Polls Spotify and draws new album art on layer 0. Kept apart from display_loop, which would
        otherwise wait for every request and leave e.g. a tapped button's icon up until it finished."""
        state = self.state  # restart_player() replaces self.state, so a stopped loop can't come back to life
        while not state.exit:
            if self.poll_due(state):
                state.latest_fetch = time.time()
                self.change_polls = max(0, self.change_polls - 1)
                presses = self.presses
                result, reached = await fetch_state(self.spotify_client, self.last_track)
                gc.collect()  # free SSL context before opening next connection
                if state.exit:
                    return
                auth_error = self.spotify_client.session.auth_error
                if auth_error:
                    state.exit = True  # stop the other loops so nothing redraws over the message
                    await self.start_relogin(auth_error)
                    return
                if self.presses != presses:
                    continue  # a button was pressed meanwhile, so the answer is outdated. Its action polls again.
                self.failed_polls = 0 if reached else self.failed_polls + 1
                self.poll_limited = self.spotify_client.playback_state_limit_left() > 0
                if not reached:
                    self.reconnect_wifi_if_down()
                nothing_playing = reached and not result
                if nothing_playing and not self.nothing_playing and not state.track and not self.idle_item:
                    self.clear(0)  # the startup icon
                    self.art_changed = True
                self.nothing_playing = nothing_playing
                if reached:
                    self.player_active = bool(result and result[6])
                if result and (result[2] or not self.idle_item):  # the idle covers stay until something plays
                    device_id, track, is_playing, shuffle, repeat, ms_left, _ = result
                    self.track_ends_at = time.ticks_add(time.ticks_ms(), ms_left)
                    self.paused_ms_left = ms_left
                    self.track_ms = track["duration_ms"]
                    if ms_left > 5000:  # not just the old track's last moments again
                        self.end_polled = False
                    if device_id:
                        self.spotify_client.session.device_id = device_id
                    # Load the new track's art before switching to it, so its name appears together with its art
                    if self.idle_item or track.get('id') != (state.track or {}).get('id'):
                        await self.update_album_art(state, track, first_try=True)
                        if state.exit:
                            return
                        self.idle_item = None
                        if self.presses == presses:
                            self.change_polls = 0
                        self.start_track_info(track)
                    state.track, state.shuffle, state.repeat = track, shuffle, repeat
                    if self.presses == presses:  # or else Play/Pause may have changed it while the art was loading
                        state.is_playing = is_playing
                    self.last_track = track
                    if is_playing:  # only now, so that the clock or a dark screen stays until the art is there
                        self.active_at = time.time()
                self.polled = True

            elif (state.track and track_key(state.track) != self.art_key and not self.idle_item and
                    time.time() - self.art_attempt_at >= ART_RETRY_INTERVAL):
                await self.update_album_art(state, state.track, first_try=False)

            elif self.idle_cover_due():
                await self.show_next_idle_cover(state)

            elif self.zone_due() and not self.failed_polls and not self.asleep:
                await self.detect_zone()

            elif state.track and not self.failed_polls and self.top_list_due():
                await self.load_top_list(*self.top_list_due())

            # Opening the connection again freezes the screen for seconds, so only while it's off if it's closed
            elif (time.time() - COVERS.used_at >= COVERS_KEEP_OPEN and (COVERS.is_open() or self.asleep) and
                    not self.failed_polls):
                await keep_covers_open()

            gc.collect()
            await asyncio.sleep_ms(200)

    async def display_loop(self):
        """Redraws layer 1 (track name, controls, tap icon, problems, progress line) whenever what it shows changes.
        Never waits for the network, so things disappear on time."""
        prev_state = None
        was_showing_info = False
        was_paused = False
        was_showing_feedback = False
        controls_shown_at = None
        was_showing_controls = False
        prev_problem = None
        prev_clock = None
        prev_progress = None
        if self.showing_clock:  # when the login expired during the clock
            self.showing_clock = False
            self.update_leds()

        while not self.state.exit:
            if self.menu_requested or self.tapped_item:
                self.state.exit = True  # stop the other loops so nothing redraws over the menu
                try:
                    if self.menu_requested:
                        self.menu_requested = False
                        await self.show_menu()
                    else:
                        await self.show_idle_item(self.tapped_item)
                except MenuTimeout:
                    active_at = self.active_at
                    self.restart_player()
                    self.active_at = active_at  # closing isn't a tap, so it doesn't put off turning the screen off
                return

            if not self.polled:  # keep the startup screen until there's something to show
                await asyncio.sleep_ms(50)
                continue

            now = time.time()
            showing_info = self.track_shown_at is not None and now - self.track_shown_at < TRACK_INFO_DURATION
            showing_feedback = (self.feedback_shown_at is not None and
                                time.ticks_diff(time.ticks_ms(), self.feedback_shown_at) < BUTTON_FEEDBACK_DURATION * 1000)
            if self.controls_pending and was_showing_info and not showing_info:
                self.controls_pending = False
                controls_shown_at = now
            showing_controls = controls_shown_at is not None and now - controls_shown_at < CONTROLS_DURATION
            self.showing_controls = showing_controls
            problem = self.current_problem(now)
            clock = None
            if self.settings["idle_screen"] == "clock" and now - self.active_at >= self.settings["idle_after"]:
                clock = self.clock_time()
            if clock:
                problem = None  # only the time is shown
            was_showing_clock = self.showing_clock
            self.showing_clock = clock is not None
            if self.showing_clock and not was_showing_clock:
                self.update_leds()
            on_player = self.state.track and not clock and not self.idle_item
            paused = bool(on_player and not self.state.is_playing)  # also once Spotify has no active player
            progress = self.progress_width() if on_player and self.player_active and self.settings["progress"] else None
            info_when = self.settings["track_info"]

            if (self.art_changed or prev_state != self.state or showing_info != was_showing_info or
                    paused != was_paused or
                    showing_feedback != was_showing_feedback or showing_controls != was_showing_controls or
                    problem != prev_problem or clock != prev_clock or (progress is None) != (prev_progress is None)):
                self.art_changed = False
                self.clear(1)
                if clock:
                    self.show_clock(clock)
                elif (showing_info and info_when != "never" or not showing_controls and
                      (info_when == "always" and on_player or info_when == "paused" and paused)):
                    # Play/Pause's icon is in the same place, so the text waits until it has gone
                    if not (showing_feedback and self.feedback_button_ref.name == "Play/Pause"):
                        self.show_track_info()
                if showing_controls:
                    self.frost_tap_zones()
                    for button in self.buttons:
                        button.update(self.state, button)
                        button.draw(self.state)
                if self.idle_item:
                    self.show_idle_text()
                if showing_feedback:
                    self.show_button_feedback()
                if problem:
                    self.show_problem(problem)
                if progress is not None:
                    self.draw_progress(progress)
                self.presto.update()
                if was_showing_clock and not self.showing_clock:
                    self.update_leds()  # not before the clock is gone, or they would light up from its white digits
                prev_state = self.state.copy()
                was_showing_info = showing_info
                was_paused = paused
                was_showing_feedback = showing_feedback
                was_showing_controls = showing_controls
                prev_problem = problem
                prev_clock = clock
                prev_progress = progress
            elif progress != prev_progress:  # only the line, as drawing the texts again takes much longer
                self.draw_progress(progress)
                self.presto.update()
                prev_progress = progress

            await asyncio.sleep_ms(50)

def is_limit_error(e):
    """Whether e is Spotify's request limit. The client prints that itself, once when the wait starts."""
    return isinstance(e, SpotifyWebApiError) and e.status == 429

def limit_message(seconds):
    """Returns the message for Spotify's request limit, with the time left in minutes, or hours if over 2 h."""
    if seconds > 7200:
        return tr("Spotify API-limit reached, {}h left").format(round(seconds / 3600))
    return tr("Spotify API-limit reached, {}min left").format(max(1, math.ceil(seconds / 60)))

class NoPlayer(Exception):
    """Raised when there's no active player and the default player, whose name is the argument, is offline. The name is
    "" if no default player is set."""


def error_text(e):
    """Returns the message for a failed request to Spotify."""
    if isinstance(e, NoPlayer):
        if not e.args[0]:
            return tr("No active player and no default player set")
        return tr("Default player {} is offline").format(e.args[0])
    if isinstance(e, SpotifyWebApiError) and e.status == 404:
        return tr("No active Spotify player")
    if is_limit_error(e):
        return limit_message(e.limit_left)
    if isinstance(e, SpotifyWebApiError) and e.status:
        return tr("Spotify error {}").format(e.status)
    return tr("Can't reach Spotify")

def nothing_row():
    """Returns the menu row shown in a list of the user's that's empty."""
    return tr("Nothing here yet"), tr("Your top lists change as you listen"), None

def track_id(track):
    """Returns the track's Spotify id, or None if there's no track or it's a local file."""
    return track.get('id') if track else None

def track_key(track):
    """Identifies a track. Local files have no id, so fall back to the URI."""
    return track.get('id') or track.get('uri') if track else None

def album_and_year(track):
    """Returns the name of the track's album and its release year, each "" if unknown. A single named after the track
    has no album name, as it would only repeat the track's."""
    album = track.get("album") or {}
    name = album.get("name") or ""
    return "" if name == track.get("name") else name, (album.get("release_date") or "")[:4]

async def fetch_state(spotify_client, last_track):
    """Fetches the current playback state from Spotify. Without an active player, its track is last_track
    or, if that's None (after startup), the most recently played one.
    Returns (state or None, whether Spotify could be reached)."""

    current_track = None
    is_playing = False
    shuffle = False
    repeat = False
    device_id = None
    ms_left = 0  # until the track ends
    active = False  # whether there's an active player
    reached = False
    try:
        resp = await spotify_client.current_playing()
        reached = True
        active = bool(resp and resp.get("device"))
        if resp and resp.get("item"):
            current_track = resp["item"]
            is_playing = resp.get("is_playing")
            shuffle = resp.get("shuffle_state")
            repeat = resp.get("repeat_state", "off") != "off" 
            device_id = resp["device"]["id"]
            ms_left = current_track["duration_ms"] - (resp.get("progress_ms") or 0)
            print("Got current playing track: " + current_track.get("name"))
    except Exception as e:
        if not is_limit_error(e):
            print("Failed to get current playing track:", e)
        # Keep showing what's on screen. Falling back to the recently played track here
        # would flash the previous album art until the next successful poll.
        return None, False

    if not current_track:
        current_track = last_track

    if not current_track:
        try:
            resp = await spotify_client.recently_played()
            if resp and resp.get("items"):
                current_track = resp["items"][0]["track"]
                print("Got recently playing track: " + current_track.get("name"))
        except Exception as e:
            if not is_limit_error(e):
                print("Failed to get recently played track:", e)

    if not current_track:
        return None, reached

    return (device_id, current_track, is_playing, shuffle, repeat, ms_left, active), reached

def perceived_brightness(r, g, b):
    return (r * 299 + g * 587 + b * 114) // 1000

def dark_led_color(rgb):
    """Returns the colour to hold the LEDs at for a cover of average colour rgb, or None if
    the cover is bright enough for the LEDs to follow the screen."""
    br = perceived_brightness(*rgb)
    if br >= LED_DARK_THRESHOLD:
        return None
    if br == 0:
        return LED_MIN_COLOR
    if br >= LED_MIN_BRIGHTNESS:
        return rgb
    # Scale all channels by the same factor to keep the hue
    return tuple(min(255, c * LED_MIN_BRIGHTNESS // br) for c in rgb)

def album_image_url(track):
    """Returns the URL of the track's largest album art, or None if it has none."""
    return image_url((track.get("album") or {}).get("images"))  # local files have none

async def get_album_cover(img_url, size=480):
    """Fetches album art of size px from wsrv.nl, giving up after IMAGE_TIMEOUT. Returns its bytes, or None."""

    # fit=cover: not all artist pictures are square. q: the default of 80 also halves the colour resolution.
    path = f"/?url={img_url}&w={size}&h={size}&fit=cover&q=95"
    try:
        status, _, body = await asyncio.wait_for(COVERS.request("GET", path), IMAGE_TIMEOUT)
    except Exception as e:
        print("Image fetch error:", e, path)
        return None
    if status == 200:
        return body
    print("Image fetch failed:", status, path)
    return None

async def keep_covers_open():
    """Sends wsrv.nl a request without a reply body, so that it doesn't close the connection for being idle."""
    try:
        await asyncio.wait_for(COVERS.request("HEAD", "/"), IMAGE_TIMEOUT)
    except Exception as e:
        print("Failed to keep the connection to wsrv.nl open:", e)

def launch():
    """Launches the Spotify app and starts the event loop."""
    app = Spotify()
    app.run()

    app.clear()
    del app
    gc.collect()