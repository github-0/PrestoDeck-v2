"""The menu and the screens opened from it: the track's actions, My music, Settings. menu.py draws them."""
import gc
import uasyncio as asyncio
import network

from spotify.common import error_text, track_id
from spotify.facts import MENU_SIZE, PERIODS
from spotify.spotify_client import SpotifyWebApiError

from clock import UTC_OFFSETS, summer_dates_text, utc_text
from language import tr
from menu import FIRST_TAB, INFO, LEAVE
import language
import settings
import version

MENU_MESSAGE_DURATION = 2       # seconds the result of something done in the menu is shown


class MenuScreens:
    """The Spotify app's methods for the menu's screens."""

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
        def switch(row, on):
            self.settings["player_only"] = on
            settings.save(self.settings)
        while True:
            row = await self.menu.choose(tr("Spotify"), (
                (tr("Spotify access"), None, None),
                (tr("Default player"), None,
                 self.fit_text(self.text.clean(self.settings["player_name"]), 18, 180) or tr("Not chosen")),
                # Tapping it without a default player opens the choice of one
                (tr("Only the default player"), tr("Control only the default player"),
                 self.settings["player_only"] if self.settings["player_id"] else tr("Not chosen"))), on_switch=switch)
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
        from spotify.relogin import Relogin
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
                                  ((tr("Start setup"), None, None),
                                   (tr("Network"), None, self.wifi_ssid),
                                   (tr("IP address"), None, address),
                                   (tr("MAC address"), None, mac)), disabled=(1, 2, 3)) == 0:
            await self.run_wifi_setup()


def nothing_row():
    """Returns the menu row shown in a list of the user's that's empty."""
    return tr("Nothing here yet"), tr("Your top lists change as you listen"), None
