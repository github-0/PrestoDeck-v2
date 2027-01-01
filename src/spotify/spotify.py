"""The Spotify app: startup, the player's touch and display loops, and its control buttons. The rest of its methods
are in the classes it's made of, one file each: Connecting (Wi-Fi and login), Polling (Spotify and album art),
Drawing, Idle (idle screen, clock and sleep), Leds and MenuScreens."""
import gc
import time
import jpegdec
import pngdec
import uasyncio as asyncio
import network

from spotify.common import error_text, limit_message, track_key
from spotify.connecting import Connecting
from spotify.drawing import (MENU_BUTTON_SIZE, PLAY_ZONE_HEIGHT, ZONE_GAP, ControlButton, Drawing)
from spotify.facts import TopLists, clear_cache
from spotify.idle import IDLE_COVER_TOP, Idle
from spotify.leds import Leds
from spotify.menu_screens import MenuScreens
from spotify.polling import (CHANGE_POLL_INTERVAL, OFFLINE_AFTER_FAILED_POLLS, SPOTIFY_POLL_INTERVAL, Polling)

from base import BaseApp
from language import tr
from menu import Menu, MenuTimeout
from vectortext import VectorText
import language
import settings

# --- Overlay durations ---
TRACK_INFO_DURATION = 5         # seconds track name/artist is shown after a track change
BUTTON_FEEDBACK_DURATION = 1    # seconds the button press icon stays on screen after a tap
NOTICE_DURATION = 3             # seconds an error message is shown after a failed button press
CONTROLS_DURATION = 5           # seconds the music controls are shown after startup, before the first track's name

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

class Spotify(BaseApp, Connecting, Polling, Drawing, Idle, Leds, MenuScreens):
    """Main Spotify app managing playback controls, track display, and UI interactions."""
    def __init__(self):
        super().__init__(ambient_light=True, full_res=True, layers=2)
        self.led_hold = None  # the colour hold_led_color() holds the LEDs at, or None while they follow the screen
        self.settings = settings.load()
        language.use(self.settings["language"])

        self.display.set_layer(0)
        icon = pngdec.PNG(self.display)
        icon.open_file("spotify/icon.png")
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
        self.music_at = 0             # when music last played
        loop = asyncio.get_event_loop()
        loop.create_task(self.sleep_loop())
        loop.run_until_complete(self.connect_wifi())

        self.clear(1)
        self.draw_centered(tr("Loading Spotify"), self.startup_text_y, 29, self.colors.WHITE)
        self.presto.update()
        self.spotify_client = self.get_spotify_client()
        # JPEG decoder
        self.j = jpegdec.JPEG(self.display)
        # The last image show_image() decoded, as (image, top, average colour), and a copy of layer 0 with it
        self.drawn_image = None, None, None
        self.drawn_pixels = bytearray(self.width * self.height * 2)

        self.state = State()
        self.feedback_button_ref = None
        self.feedback_icon_name = None
        self.feedback_shown_at = None
        self.controls_pending = True   # show the controls, once after startup, when the first track is on screen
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
                    await asyncio.sleep_ms(10)
                    self.touch.poll()
                return where
            await asyncio.sleep_ms(10)  # a quick tap can be over in less than 50 ms
        return None

    def load_listening_data(self):
        """Starts with what was saved about the user's listening, if anything."""
        self.tops = TopLists()
        self.last_track = None  # the last track shown, which stays when there's no active player any more

    def has_access(self, scope):
        """Whether the user lets the Presto use a Spotify scope. None: one that the player itself needs."""
        return scope is None or scope in self.spotify_client.session.scopes

    def reset_status(self):
        """Forgets the shown album art and any connection problems, e.g. when restarting the player."""
        self.art_key = None          # track_key() of the track whose album art is on screen
        self.art_attempt_at = 0
        self.art_error = None        # why the current track's album art isn't shown
        self.failed_polls = 0        # polls in a row that couldn't reach Spotify
        self.wifi_was_down = False   # the last poll failed without Wi-Fi, so poll_due() polls once it's back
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

    def forget_listening_data(self):
        """Starts over after a login, as another user may have logged in."""
        clear_cache()
        self.load_listening_data()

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
            self.check_player()
            await self.spotify_client.next()
            self.expect_track_change()

        async def previous_track(self):
            self.check_player()
            await self.spotify_client.previous()
            self.expect_track_change()

        async def menu(self):
            self.menu_requested = True  # display_loop stops the player and shows the menu

        # Earlier buttons take priority in overlap zones. Previous and Next end where Play/Pause starts, but their
        # icons are at the screen's vertical middle, where they look balanced. Menu's and Play/Pause's are centered in
        # their frosted zones, which are ZONE_GAP smaller than the touch areas (see frost_tap_zones).
        self.play_top = int(self.height * (1 - PLAY_ZONE_HEIGHT))
        half, middle = self.width // 2, self.center_y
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

    def show_notice(self, notice):
        """Shows a message for a moment."""
        self.notice = notice
        self.notice_shown_at = time.time()

    def current_problem(self, now):
        """Returns the message for the pill at the top of the screen, or None."""
        if self.notice and now - self.notice_shown_at < NOTICE_DURATION:
            return self.notice
        if self.failed_polls >= OFFLINE_AFTER_FAILED_POLLS:
            # Also once it's back, until the poll that it brings on has answered
            if self.wifi_was_down or not network.WLAN(network.STA_IF).isconnected():
                return tr("No WiFi connection")
            if self.poll_limited:
                return limit_message(self.spotify_client.playback_state_limit_left())
            return tr("Can't reach Spotify")
        if self.art_error and self.state.track and track_key(self.state.track) != self.art_key:
            return self.art_error
        if self.nothing_playing and not self.state.track and not self.idle_item:
            return tr("Nothing is playing")
        return None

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
            if self.controls_pending and showing_info:  # the first track's name waits until the controls have gone
                self.controls_pending = False
                controls_shown_at = now
                self.track_shown_at = now + CONTROLS_DURATION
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
                elif not showing_controls and (showing_info and info_when != "never" or
                                               info_when == "always" and on_player or info_when == "paused" and paused):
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

def launch():
    """Launches the Spotify app and starts the event loop."""
    app = Spotify()
    app.run()

    app.clear()
    del app
    gc.collect()
