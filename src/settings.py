"""The optional features' on/off switches and the language, changed on the Presto's settings screens and saved in
SETTINGS_FILE."""
import json

SETTINGS_FILE = "settings.json"

# (key, name on the settings screen, default, Spotify scope it needs besides the player's own)
WHILE_PLAYING = (
    ("album_info", "Album and year", False, None),
    ("personal_facts", "Your top list ranks", False,"user-top-read"),
    ("track_info", "Track info", "paused", None),  # always, paused (on track changes and while paused), changes or never
    ("progress", "Progress line", False, None),
)
# The covers that the idle screen can show
IDLE_COVERS = (
    ("idle_tracks", "Top tracks", True, "user-top-read"),
    ("idle_artists", "Top artists", True,"user-top-read"),
)
IDLE_SCREENS = ("covers", "clock", "off")  # in the order of their tabs. off: the last cover stays
SLEEP_CHOICES =(5, 15, 30, 60, 0)  # minutes without music or a tap before the screen turns off. 0: never
IDLE_CHOICES = (30, 60, 120, 300)  # seconds without music or a tap before the idle covers or the clock are shown

OTHERS = {
    "language": "en",
    "idle_screen": "covers",      # one of IDLE_SCREENS
    "idle_period": "all",         # the period of the top lists it shows covers of, or "all"
    "idle_after": 30,             # one of IDLE_CHOICES
    "clock_style": "digital",     # or "analog"
    "sleep_after": 15,            # one of SLEEP_CHOICES
    "zone_set": False,            # whether the clock's time zone has been detected or chosen
    "zone_name": "",              # the detected one's name, e.g. "Europe/Helsinki", or "" if it wasn't detected
    "utc_offset": 0,              # minutes that the local time is ahead of UTC, without summer time
    "summer_time": True,          # add an hour in summer
    "player_id": "",              # the default player's Spotify device id, "" if none is chosen
    "player_name": "",            # ... and its name, which identifies it if its id changes
    "player_only": False,         # show and control only the default player's music, not other players'
}


def load():
    """Returns {key: value} of all settings."""
    values = {switch[0]: switch[2] for switch in WHILE_PLAYING + IDLE_COVERS}
    values.update(OTHERS)
    try:
        with open(SETTINGS_FILE) as f:
            saved = json.load(f)
        values.update({key: saved[key] for key in values if key in saved})
    except OSError:
        pass  # nothing changed yet
    except ValueError:
        print("Ignoring unreadable", SETTINGS_FILE)
    return values


def save(values):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(values, f)
