"""Polling Spotify for what plays, fetching its album art, and starting playback."""
import gc
import time
import uasyncio as asyncio
import network

from spotify.common import DefaultNotActive, NoPlayer, album_image_url, is_limit_error, track_key
from spotify.leds import LED_MIN_COLOR
from spotify.spotify_client import SpotifyWebApiError

from connection import Connection
from language import tr

SPOTIFY_POLL_INTERVAL = 10      # seconds between Spotify API state polls
SLOW_POLL_AFTER = 600           # seconds without music or a tap before polling only every SLOW_POLL_INTERVAL seconds
SLOW_POLL_INTERVAL = 30         # so it can take this long to notice that music plays again
CHANGE_POLLS = 4                # polls in quick succession when the track should change, until Spotify reports it
CHANGE_POLL_INTERVAL = 1        # seconds between those

OFFLINE_AFTER_FAILED_POLLS = 2  # failed polls in a row before the "can't reach" message is shown
ART_RETRY_INTERVAL = 10         # seconds between attempts to fetch album art that failed to load
IMAGE_TIMEOUT = 15              # seconds before an album art request to wsrv.nl is abandoned
COVERS = Connection("wsrv.nl")  # kept open, see connection.py
# Seconds the connection to wsrv.nl may be idle before a request keeps it open. wsrv.nl closes it after 5-10 min.
COVERS_KEEP_OPEN = 240
COVERS_KEEP_AFTER_MUSIC = 3600  # seconds after music last played that the connection is kept open, to spare wsrv.nl


class Polling:
    """The Spotify app's methods for polling Spotify, loading album art and starting playback."""

    def only_player(self):
        """Returns the default player as (id, name) if the Presto shows and controls only its music, or else None."""
        if self.settings["player_only"] and self.settings["player_id"]:
            return self.settings["player_id"], self.settings["player_name"]
        return None

    def check_player(self):
        """Raises DefaultNotActive if only the default player is controlled and it isn't the active player."""
        only = self.only_player()
        if only and not self.player_active:
            raise DefaultNotActive(only[1])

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
        only = self.only_player()
        for device in await self.spotify_client.devices():
            if device["is_active"] and not only:  # one became active since the last poll
                target = device
                break
            if not target and is_player(device, (player_id, name)):
                target = device
        if not target:
            raise NoPlayer(name)
        self.spotify_client.session.device_id = target["id"]
        if target["is_active"] or context_uri or uris:
            await self.spotify_client.play(context_uri=context_uri, uris=uris)
        else:
            await self.spotify_client.transfer(target["id"])  # resumes where the music last stopped

    def expect_track_change(self):
        """Polls now, and a few times more in quick succession if Spotify doesn't report another track yet."""
        self.change_polls = CHANGE_POLLS
        self.state.latest_fetch = None

    def poll_due(self, state):
        if self.pressing:
            return False  # the answer could be from before or after it
        if not state.latest_fetch:
            return True
        if self.wifi_was_down and network.WLAN(network.STA_IF).isconnected():
            return True  # Wi-Fi is back, so don't wait for the next poll to find out whether Spotify is too
        if state.is_playing and state.track and self.seconds_left() < 0 and not self.end_polled:
            self.end_polled = True
            self.expect_track_change()
            return True
        waited = time.time() - state.latest_fetch
        if self.change_polls:
            return waited >= CHANGE_POLL_INTERVAL
        return waited > (SLOW_POLL_INTERVAL if time.time() - self.active_at >= SLOW_POLL_AFTER else
                         SPOTIFY_POLL_INTERVAL)

    def seconds_left(self):
        """Seconds until the current track ends, negative if it should have ended already."""
        return time.ticks_diff(self.track_ends_at, time.ticks_ms()) / 1000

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

    async def poll_loop(self):
        """Polls Spotify and draws new album art on layer 0. Kept apart from display_loop, which would
        otherwise wait for every request and leave e.g. a tapped button's icon up until it finished."""
        state = self.state  # restart_player() replaces self.state, so a stopped loop can't come back to life
        while not state.exit:
            if self.poll_due(state):
                state.latest_fetch = time.time()
                self.change_polls = max(0, self.change_polls - 1)
                presses = self.presses
                result, reached = await fetch_state(self.spotify_client, self.last_track, self.only_player())
                if not reached:
                    # A failed connection attempt leaves its socket open until it's collected, and only 5 can be
                    # open. Not after every poll: each collection holds up taps for ~100 ms. MicroPython also
                    # collects by itself when the memory is full, every few minutes.
                    gc.collect()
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
                self.wifi_was_down = not reached and not network.WLAN(network.STA_IF).isconnected()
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
                        self.active_at = self.music_at = time.time()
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

            # Opening the connection again freezes the screen for about half a second, so only while it's off if it's closed
            elif (time.time() - COVERS.used_at >= COVERS_KEEP_OPEN and (COVERS.is_open() or self.asleep) and
                    not self.failed_polls and time.time() - self.music_at < COVERS_KEEP_AFTER_MUSIC):
                await keep_covers_open()

            # No gc.collect() here: each takes ~80 ms, during which taps aren't seen
            await asyncio.sleep_ms(200)


def is_player(device, player):
    """Whether a Spotify device object is the player (id, name). Device ids last only "to some extent", so a player is
    also found by its name."""
    return device["id"] == player[0] or device["name"] == player[1]

async def fetch_state(spotify_client, last_track, only=None):
    """Fetches the current playback state from Spotify. Without an active player, its track is last_track
    or, if that's None (after startup), the most recently played one. only: a player as (id, name), if no other's
    playback counts.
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
        if resp and only and resp.get("device") and not is_player(resp["device"], only):
            resp = None  # another player's music counts as no active player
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
