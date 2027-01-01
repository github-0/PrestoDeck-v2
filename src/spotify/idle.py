"""When no music plays: the idle screen's covers of the user's top lists or its clock, and turning the screen off."""
import gc
import random
import time
import uasyncio as asyncio

from spotify.drawing import add_spoke
from spotify.facts import PERIODS, rank_text
from spotify.polling import get_album_cover
from picovector import ANTIALIAS_X4, ANTIALIAS_X16, Polygon

from clock import detect_time_zone, local_time
import settings

IDLE_COVER_INTERVAL = 60        # seconds each idle cover is shown. Each one takes a request to wsrv.nl.
IDLE_TOP_SIZE = 20              # entries from the start of each top list that the idle covers are picked from
IDLE_COVER_SIZE = 312           # px; smaller than the screen, so it's clear that this isn't what's playing
IDLE_COVER_TOP = 28             # px
CLOCK_SIZE = 160                # px
CLOCK_FACE_RADIUS = 220         # px; the analog clock's, to the outer ends of its marks
OPAQUE_BLACK = (0, 0, 8)        # the darkest colour that isn't transparent on layer 1
ZONE_RETRY = 600                # seconds between attempts to detect the time zone, until one works


class Idle:
    """The Spotify app's methods for the idle screen, the top lists it shows, the clock and turning the screen off."""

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

    def show_idle_text(self):
        """Draws the name, the artists of a track, and the caption below the idle cover."""
        self.display.set_layer(1)
        below = IDLE_COVER_TOP + IDLE_COVER_SIZE
        entry = self.idle_item["entry"]
        self.draw_centered(entry["name"], below + 34, 27, self.colors.WHITE)
        if entry["artists"]:
            self.draw_centered(entry["artists"], below + 68, 21, self.colors.WHITE)
        self.draw_centered(self.idle_item["caption"], below + (104 if entry["artists"] else 74), 21, self.menu.light_gray)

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
