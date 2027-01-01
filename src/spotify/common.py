"""Small helpers that several parts of the Spotify app use: tracks, and the messages for failed requests."""
import math

from spotify.facts import image_url
from spotify.spotify_client import SpotifyWebApiError
from language import tr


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


class DefaultNotActive(Exception):
    """Raised by Next and Previous when only the default player, whose name is the argument, is controlled and it isn't
    the active player."""


def error_text(e):
    """Returns the message for a failed request to Spotify."""
    if isinstance(e, DefaultNotActive):
        return tr("Default player {} isn't active").format(e.args[0])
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

def album_image_url(track):
    """Returns the URL of the track's largest album art, or None if it has none."""
    return image_url((track.get("album") or {}).get("images"))  # local files have none
