import sys
import time

import aiohttp
import uasyncio as asyncio
import ujson as json

from connection import Connection

# Seconds before a Spotify request is abandoned. MicroPython's aiohttp has no timeout of its own,
# so without this a stalled connection would block the caller forever.
REQUEST_TIMEOUT = 10
# Seconds to wait after a "too many requests" reply (HTTP 429) that doesn't say how long to wait
DEFAULT_LIMIT_WAIT = 30
PLAYBACK_STATE_URL = 'https://api.spotify.com/v1/me/player'
API_URL = 'https://api.spotify.com'  # every request but the token's goes here, over one kept-open connection
API = Connection('api.spotify.com')

class SpotifyWebApiClient:
    def __init__(self, session):
        self.session = session

    async def play(self, context_uri=None, uris=None, offset=None, position_ms=None):
        body = {}
        if context_uri is not None: body['context_uri'] = context_uri
        if uris is not None: body['uris'] = list(uris)
        if offset is not None: body['offset'] = offset
        if position_ms is not None: body['position_ms'] = position_ms
        await self.session.put('https://api.spotify.com/v1/me/player/play', json=body)

    async def devices(self):
        """Returns the user's Spotify players that are online, as Spotify's device objects."""
        return (await self.session.get('https://api.spotify.com/v1/me/player/devices'))['devices']

    async def transfer(self, device_id):
        """Moves playback to a player and starts it, where the music last stopped."""
        # Not session.put(), which adds the playback device
        await self.session._execute('put', PLAYBACK_STATE_URL, json_body={'device_ids': [device_id], 'play': True})

    async def pause(self):
        await self.session.put('https://api.spotify.com/v1/me/player/pause')

    async def toggle_shuffle(self, state):
        value = "true" if state else "false"
        await self.session.put('https://api.spotify.com/v1/me/player/shuffle?state={}'.format(value))

    async def toggle_repeat(self, state):
        value = "track" if state else 'off'
        await self.session.put('https://api.spotify.com/v1/me/player/repeat?state={}'.format(value))

    async def next(self):
        await self.session.post('https://api.spotify.com/v1/me/player/next')

    async def previous(self):
        await self.session.post('https://api.spotify.com/v1/me/player/previous')

    async def current_playing(self):
        return await self.session.get(PLAYBACK_STATE_URL)

    def playback_state_limit_left(self):
        """Seconds current_playing() is still on hold because Spotify's request limit was reached, or 0."""
        return self.session.limit_left(PLAYBACK_STATE_URL)

    async def recently_played(self):
        return await self.session.get('https://api.spotify.com/v1/me/player/recently-played?limit=1')

    async def top_items(self, kind, period, limit):
        """Returns the user's top 'tracks' or 'artists'. Needs the scope user-top-read."""
        return await self.session.get('https://api.spotify.com/v1/me/top/{}?time_range={}&limit={}'.format(
            kind, period, limit))

    async def is_saved(self, uri):
        """Whether a track is in the user's liked songs. Needs the scope user-library-read."""
        return (await self.session.get('https://api.spotify.com/v1/me/library/contains?uris=' + quote(uri)))[0]

    async def save(self, uri):
        """Adds a track to the user's liked songs. Needs the scope user-library-modify."""
        # Not session.put(), which adds the playback device
        await self.session._execute('put', 'https://api.spotify.com/v1/me/library?uris=' + quote(uri), json_body={})


class Device:
    def __init__(self, id, is_active, is_private_session, is_restricted, name, type, volume_percent, **kwargs):
        self.id = id
        self.is_active = is_active
        self.is_private_session = is_private_session
        self.is_restricted = is_restricted
        self.name = name
        self.type = type
        self.volume_percent = volume_percent

    def __repr__(self):
        return 'Device(name={}, type={}, id={})'.format(self.name, self.type, self.id)


TOKEN_ENDPOINT = "https://accounts.spotify.com/api/token"
# Refresh token obtained on the device (re-login or rotation); overrides the one in secrets.py.
# Also holds the Client ID and Secret entered on the login page, used when secrets.py has none.
TOKEN_FILE = "spotify_token.json"
# Must match a Redirect URI registered for the app in the Spotify developer dashboard
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8080"
# auth_error when there is no refresh token at all, i.e. first-time setup
NO_LOGIN = "No Spotify login yet"


class Session:
    def __init__(self, credentials):
        self.credentials = dict(credentials)
        self.device_id = credentials.get('device_id')
        self._needs_token = 'access_token' not in credentials
        # Set when Spotify permanently rejects the credentials (e.g. revoked refresh token)
        self.auth_error = None
        # Spotify's error code for auth_error, e.g. 'invalid_grant' or 'invalid_client'
        self.auth_error_code = None
        # When requests may be sent again after a 429, per endpoint URL. The key None covers all endpoints.
        self._limited_until = {}
        # Seconds the Presto's clock is behind UTC, from Spotify's replies: it isn't set when it starts
        self._clock_offset = 0
        self.clock_set = False  # whether a reply has told the time
        # What the user lets the Presto do, as Spotify's scope names
        self.scopes = []
        self._secrets_refresh_token = credentials.get('refresh_token') or None
        self.credentials['refresh_token'] = self._secrets_refresh_token
        # Client ID and Secret in secrets.py win; otherwise they come from the login page via TOKEN_FILE
        self.client_in_secrets = bool(credentials.get('client_id') and credentials.get('client_secret'))
        self._load_saved()
        if not self.has_client or not self.credentials['refresh_token']:
            self.auth_error = NO_LOGIN

    @property
    def redirect_uri(self):
        return self.credentials.get('redirect_uri', DEFAULT_REDIRECT_URI)

    @property
    def has_client(self):
        return bool(self.credentials.get('client_id') and self.credentials.get('client_secret'))

    def _load_saved(self):
        # The saved token is only used while secrets.py still holds the token it replaced,
        # so pasting fresh credentials into secrets.py always takes precedence.
        try:
            with open(TOKEN_FILE) as f:
                saved = json.load(f)
        except OSError:
            return
        except ValueError:
            print("Ignoring unreadable", TOKEN_FILE)
            return
        if saved.get('replaces') == self._secrets_refresh_token and saved.get('refresh_token'):
            self.credentials['refresh_token'] = saved['refresh_token']
            self.scopes = saved.get('scopes', [])  # still known once the login has expired, to offer the same again
            print("Using refresh token saved in", TOKEN_FILE)
        if not self.client_in_secrets and 'client_id' in saved:
            self.credentials['client_id'] = saved['client_id']
            self.credentials['client_secret'] = saved['client_secret']
            print("Using Client ID and Secret saved in", TOKEN_FILE)

    def save_refresh_token(self, refresh_token):
        self.credentials['refresh_token'] = refresh_token
        data = {'refresh_token': refresh_token, 'replaces': self._secrets_refresh_token, 'scopes': self.scopes}
        if not self.client_in_secrets:
            data['client_id'] = self.credentials['client_id']
            data['client_secret'] = self.credentials['client_secret']
        try:
            with open(TOKEN_FILE, 'w') as f:
                json.dump(data, f)
            print("Saved refresh token to", TOKEN_FILE)
        except OSError as e:
            print("Failed to save refresh token:", e)

    async def set_client(self, client_id, client_secret):
        """Checks a Client ID and Secret with Spotify and uses them for the next login, which saves them.
        Returns None on success, otherwise an error message."""
        params = dict(grant_type="client_credentials", client_id=client_id, client_secret=client_secret)
        try:
            status, text = await asyncio.wait_for(self._post_token_request(params), REQUEST_TIMEOUT)
        except Exception as e:
            return "Could not reach Spotify: {}".format(e)
        if status >= 400:
            print("Spotify rejected the Client ID and Secret: HTTP {} {}".format(status, text))
            error, description = _token_error(text)
            return description or error or "HTTP {}".format(status)
        self.credentials['client_id'] = client_id
        self.credentials['client_secret'] = client_secret
        if self.auth_error_code == 'invalid_client':
            self.auth_error_code = None
        return None

    async def get(self, url):
        return await self._execute('get', url)

    async def put(self, url, json=None):
        if json is None:
            json = {}
        return await self._execute('put', self._add_device_id(url), json_body=json)

    async def post(self, url, json=None):
        if json is None:
            json = {}
        return await self._execute('post', self._add_device_id(url), json_body=json)

    def _headers(self):
        return {'Authorization': 'Bearer {access_token}'.format(**self.credentials)}

    def now(self):
        """The Unix time according to Spotify. Only right once clock_set."""
        return time.time() + self._clock_offset

    def limit_left(self, url):
        """Seconds Spotify still wants us to wait before sending more requests to this URL, or 0."""
        endpoint = url.split('?')[0]
        until = max(self._limited_until.get(None, 0), self._limited_until.get(endpoint, 0))
        return max(0, until - time.time())

    def _hold_requests(self, url, reason, wait):
        """Holds requests for wait seconds after a 429."""
        # A used-up quota only affects this endpoint, a rate limit affects all of them
        endpoint = url.split('?')[0] if reason == 'QUOTA_EXCEEDED' else None
        self._limited_until[endpoint] = time.time() + wait
        print("Spotify request limit reached ({}), waiting {}s".format(endpoint or "all requests", wait))

    async def _execute(self, method, url, json_body=None, **kwargs):
        if self.auth_error:
            raise SpotifyWebApiError("No access token", reason=self.auth_error)
        limit_left = self.limit_left(url)
        if limit_left:
            raise SpotifyWebApiError("Request limit reached", status=429, limit_left=limit_left)
        if self._needs_token:
            if not await self._refresh_access_token():
                raise SpotifyWebApiError("No access token", reason=self.auth_error)
            self._needs_token = False
        if json_body is not None:
            body = json.dumps(json_body)
            kwargs['data'] = body
            content_headers = {'Content-Type': 'application/json'}  # API.request() adds the Content-Length
        else:
            content_headers = {}
        for attempt in range(2):
            headers = self._headers()
            headers.update(content_headers)
            status, body, limit_wait = await asyncio.wait_for(self._request(method, url, headers, kwargs), REQUEST_TIMEOUT)
            if status == 401 and attempt == 0:
                print("Access token rejected (401), refreshing...")
                if not await self._refresh_access_token():
                    raise SpotifyWebApiError("No access token", status=401, reason=self.auth_error)
                continue
            if status >= 400:
                try:
                    error = body.get('error', {})
                    msg = error.get('message', str(status))
                    reason = error.get('reason')
                except Exception:
                    msg = str(status)
                    reason = None
                if status == 429:
                    self._hold_requests(url, reason, limit_wait)
                raise SpotifyWebApiError(msg, status=status, reason=reason, limit_left=limit_wait)
            return body
        return None

    async def _request(self, method, url, headers, kwargs):
        """Sends one request. Returns (status, parsed JSON body or None, seconds to wait if the status is 429)."""
        status, response_headers, data = await API.request(method.upper(), url[len(API_URL):], headers,
                                                           kwargs.get('data'))
        body = None
        limit_wait = int(response_headers.get('retry-after', DEFAULT_LIMIT_WAIT))
        if 'date' in response_headers:
            self._clock_offset = _parse_http_date(response_headers['date']) - time.time()
            self.clock_set = True
        if status >= 400 or response_headers.get('content-type', '').startswith("application/json"):
            try:
                body = json.loads(data)
            except Exception:
                pass
        return status, body, limit_wait

    def _add_device_id(self, url):
        if not self.device_id:
            return url
        join = '&' if '?' in url else '?'
        return '{}{}{}'.format(url, join, 'device_id={}'.format(self.device_id))

    async def _post_token(self, params):
        """POSTs to Spotify's token endpoint. Returns (status, response body text)."""
        params['client_id'] = self.credentials['client_id']
        params['client_secret'] = self.credentials['client_secret']
        return await asyncio.wait_for(self._post_token_request(params), REQUEST_TIMEOUT)

    async def _post_token_request(self, params):
        async with aiohttp.ClientSession() as client:
            async with client.post(
                TOKEN_ENDPOINT,
                headers={'Content-Type': 'application/x-www-form-urlencoded'},
                data=urlencode(params),
            ) as response:
                try:
                    text = await response.text()
                except Exception:
                    text = ''
                return response.status, text

    async def _refresh_access_token(self):
        params = dict(grant_type="refresh_token", refresh_token=self.credentials['refresh_token'])
        for attempt in range(3):
            try:
                status, text = await self._post_token(params)
                if status >= 400:
                    print("Failed to refresh access token ({}/3): HTTP {} {}".format(attempt + 1, status, text))
                    # invalid_grant / invalid_client won't fix themselves, so don't retry
                    error, description = _token_error(text)
                    if status == 400 and error in ('invalid_grant', 'invalid_client'):
                        self.auth_error = description or error
                        self.auth_error_code = error
                        return False
                    continue
                tokens = json.loads(text)
                self.credentials['access_token'] = tokens['access_token']
                self.scopes = tokens.get('scope', '').split()
                rotated = 'refresh_token' in tokens
                if rotated:
                    self.save_refresh_token(tokens['refresh_token'])
                print("Access token refreshed (expires_in={}s, refresh_token_rotated={})".format(
                    tokens.get('expires_in', '?'), rotated))
                return True
            except Exception as e:
                print("Failed to refresh access token ({}/3): {}".format(attempt + 1, e))
        print("Failed to refresh access token after 3 tries")
        return False

    async def exchange_authorization_code(self, code):
        """Trades the code from a Spotify login for a new refresh token and saves it.
        Returns None on success, otherwise an error message."""
        params = dict(grant_type="authorization_code", code=code, redirect_uri=self.redirect_uri)
        try:
            status, text = await self._post_token(params)
        except Exception as e:
            return "Could not reach Spotify: {}".format(e)
        if status >= 400:
            print("Failed to exchange authorization code: HTTP {} {}".format(status, text))
            error, description = _token_error(text)
            return description or error or "HTTP {}".format(status)
        tokens = json.loads(text)
        if 'refresh_token' not in tokens:
            return "Spotify did not return a refresh token"
        self.scopes = tokens.get('scope', '').split()
        self.save_refresh_token(tokens['refresh_token'])
        # The session is usable again: the next request fetches an access token with the new refresh token
        self.auth_error = None
        self.auth_error_code = None
        self._needs_token = True
        return None


def _parse_http_date(text):
    """Returns the Unix time of e.g. 'Sat, 19 Dec 2026 20:01:02 GMT'."""
    _, day, month, year, clock = text.strip().split()[:5]
    month = "JanFebMarAprMayJunJulAugSepOctNovDec".index(month) // 3 + 1
    hour, minute, second = clock.split(":")
    return time.mktime((int(year), month, int(day), int(hour), int(minute), int(second), 0, 0, 0))


def _token_error(text):
    """Returns (error, error_description) from a token endpoint error body."""
    try:
        body = json.loads(text)
        return body.get('error'), body.get('error_description')
    except Exception:
        return None, None


class SpotifyWebApiError(Exception):
    def __init__(self, message, status=None, reason=None, limit_left=None):
        super().__init__(message)
        self.status = status
        self.reason = reason
        self.limit_left = limit_left  # seconds to wait, if status is 429


def quote(s):
    always_safe = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' 'abcdefghijklmnopqrstuvwxyz' '0123456789' '_.-'
    res = []
    for c in s:
        if c in always_safe:
            res.append(c)
            continue
        res.append('%%%x' % ord(c))
    return ''.join(res)

def quote_plus(s):
    s = quote(s)
    if ' ' in s:
        s = s.replace(' ', '+')
    return s

def unquote(s):
    res = s.split('%')
    for i in range(1, len(res)):
        item = res[i]
        try:
            res[i] = chr(int(item[:2], 16)) + item[2:]
        except ValueError:
            res[i] = '%' + item
    return "".join(res)

def urlencode(query):
    if isinstance(query, dict):
        query = query.items()
    li = []
    for k, v in query:
        if not isinstance(v, list):
            v = [v]
        for value in v:
            k = quote_plus(str(k))
            v = quote_plus(str(value))
            li.append(k + '=' + v)
    return '&'.join(li)
