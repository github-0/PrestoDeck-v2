"""What's known about the user's listening: their top lists, and the short facts and idle covers made of them.

Spotify only allows a limited number of these requests (it doesn't say how many), so everything is saved in CACHE_DIR
and used until it's old, also after a restart. All times are Spotify's, as the Presto's own clock restarts too."""
import json
import os
import random
import time

from language import tr

CACHE_DIR = "cache"

# Spotify's periods for top lists, and their names in the menu
PERIODS = (("short_term", "4 weeks"), ("medium_term", "6 months"), ("long_term", "1 year"))
TOP_SIZE = 50  # entries per top list, the most that Spotify sends at once
MENU_SIZE = 5  # entries of a top list shown in the menu
FAVORITES = 25  # entries of the past year's lists that can be forgotten: a lower one may have dropped only a few ranks
# (kind, period) of all top lists, the most recent period first
TOP_LISTS = [(kind, period) for period, _ in PERIODS for kind in ("tracks", "artists")]
DAY = 24 * 3600
TOP_REFRESH = {"short_term": DAY, "medium_term": 7 * DAY, "long_term": 7 * DAY}  # seconds between updates
RETRY = 3600  # seconds before something that failed to load is tried again


def load_cache(name):
    """Returns what save_cache() saved, or None."""
    try:
        with open("{}/{}.json".format(CACHE_DIR, name)) as f:
            return json.load(f)
    except (OSError, ValueError):  # nothing saved yet, or the power was cut while saving
        return None


def save_cache(name, values):
    try:
        os.mkdir(CACHE_DIR)
    except OSError:
        pass  # it's there already
    with open("{}/{}.json".format(CACHE_DIR, name), "w") as f:
        json.dump(values, f)


def clear_cache():
    """Deletes everything saved, as another user may have logged in."""
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return  # nothing saved yet
    for name in names:
        os.remove(CACHE_DIR + "/" + name)


def artist_names(item):
    return ", ".join([a["name"] for a in item.get("artists", [])])


def image_url(images):
    """Returns the URL of the largest one of Spotify's images, or None if there are none."""
    # Listed largest first (640, 300, 64 px for covers). 300 px would look blurry on the 480 px screen.
    if not images:
        return None
    return images[0]["url"]


def entry(item):
    """Returns what's kept of a track or an artist."""
    images = item["album"]["images"] if "album" in item else item.get("images")
    return {"id": item["id"], "name": item["name"], "artists": artist_names(item), "uri": item["uri"],
            "image": image_url(images)}


def rank_text(kind, period, rank):
    """Returns e.g. "Your #3 track this month"."""
    if kind == "tracks":
        text = {"short_term": tr("Your #{} track this month"), "medium_term": tr("Your #{} track of the past 6 months"),
                "long_term": tr("Your #{} track of the past year")}[period]
    else:
        text = {"short_term": tr("Your #{} artist this month"), "medium_term": tr("Your #{} artist of the past 6 months"),
                "long_term": tr("Your #{} artist of the past year")}[period]
    return text.format(rank)


class TopLists:
    """The user's top tracks and artists per period, as ranked by Spotify."""

    def __init__(self):
        self.lists = {}      # (kind, period) -> [entry()], best first
        self.loaded_at = {}  # (kind, period) -> when
        self.retry_at = {}   # (kind, period) -> time.time() when to try again after a failure
        for key in TOP_LISTS:
            saved = load_cache("top_{}_{}".format(*key))
            if saved:
                self.loaded_at[key], self.lists[key] = saved

    def needed(self, now):
        """Returns the (kind, period) of each list that's unknown or old."""
        return [key for key in TOP_LISTS
                if key not in self.lists or now - self.loaded_at[key] >= TOP_REFRESH[key[1]]]

    def next_due(self, now):
        """Returns the (kind, period) of a list that should be loaded in the background now, or None."""
        for key in self.needed(now):
            if self.retry_at.get(key, 0) <= time.time():
                return key
        return None

    async def load(self, spotify_client, kind, period):
        key = kind, period
        self.retry_at[key] = time.time() + RETRY
        page = await spotify_client.top_items(kind, period, TOP_SIZE)
        self.lists[key] = [entry(item) for item in page["items"]]
        self.loaded_at[key] = spotify_client.session.now()
        # A file per list, as saving all of them takes over a second, during which the screen stands still
        save_cache("top_{}_{}".format(*key), [self.loaded_at[key], self.lists[key]])

    def rising(self, kind):
        """Returns (entry, (rank in the last 6 months, rank in the last 4 weeks)) with the ranks as texts: those that
        climbed, the biggest climb first, and then those that are new in the list, as there may be few climbers."""
        before = {e["id"]: i + 1 for i, e in enumerate(self.lists[(kind, "medium_term")])}
        now = [(e, before.get(e["id"]), i + 1) for i, e in enumerate(self.lists[(kind, "short_term")])]
        climbed = sorted([c for c in now if c[1] and c[1] > c[2]], key=lambda c: c[2] - c[1])
        return [(e, ("#{}".format(old) if old else ">{}".format(TOP_SIZE), "#{}".format(new)))
                for e, old, new in climbed + [c for c in now if not c[1]]]

    def forgotten(self, kind):
        """Returns (entry, None) of the past year's favorites that are in neither of the more recent lists."""
        recent = {e["id"] for period in ("short_term", "medium_term") for e in self.lists[(kind, period)]}
        return [(e, None) for e in self.lists[(kind, "long_term")][:FAVORITES] if e["id"] not in recent]

    def surprise(self):
        """Returns up to TOP_SIZE random tracks of all periods."""
        pool = list({e["id"]: e for period, _ in PERIODS for e in self.lists[("tracks", period)]}.values())
        return [pool.pop(random.randrange(len(pool))) for _ in range(min(TOP_SIZE, len(pool)))]

    def fact(self, track):
        """Returns a random one of the track's and its artists' ranks in the top lists as a text, or None if there are none."""
        ids = {"tracks": [track.get("id")], "artists": [artist.get("id") for artist in track.get("artists", [])]}
        ranks = [(kind, period, i + 1) for (kind, period), items in self.lists.items()
                 for i, known in enumerate(items) if known["id"] in ids[kind]]
        return rank_text(*random.choice(ranks)) if ranks else None
