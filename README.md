# PrestoDeck

Spotify cover art and touch controls on a [Pimoroni Presto](https://collabs.shop/xbvgb2). Based on [fatihak/PrestoDeck](https://github.com/fatihak/PrestoDeck).

<img src="screenshots/pd.png" width="400">

- Tap anywhere on the cover to control playback
- LEDs follow the colours of the cover
- Your top, rising and forgotten tracks and artists
- Album art or a clock when nothing is playing
- Wi-Fi and Spotify set up from your phone
- European, Japanese, Chinese and Korean track names
- In English and Finnish

| | | |
|---|---|---|
| <img src="screenshots/presto-track-screen.png" width="240"> | <img src="screenshots/presto-your-music-screen.png" width="240"> | <img src="screenshots/presto-rising-screen.png" width="240"> |
| <img src="screenshots/presto-idle-cover-screen.png" width="240"> | <img src="screenshots/presto-clock-screen.png" width="240"> | <img src="screenshots/presto-while-playing-screen.png" width="240"> |

**Contents:** [Setup](#setup) · [Usage](#usage) · [Troubleshooting](#troubleshooting) · [Updating](#updating) · [Technical details](#technical-details) · [Credits](#credits)

## Setup

You need a Presto, a USB-C cable, a computer, Wi-Fi and Spotify Premium.

### 1. Copy the files
1. Install [Thonny](https://thonny.org/) on your computer.
2. Download the source code (zip) of the [latest release](https://github.com/github-0/PrestoDeck-v2/releases/latest) and unzip it.
3. Connect the Presto to the computer.
4. In Thonny, set the interpreter to **MicroPython (RP2040)**.
5. In Thonny's Files panel, open the `src` folder, select everything in it, right-click and choose **Upload to /**.

### 2. Create a Spotify app
1. Sign in to the [Spotify developer dashboard](https://developer.spotify.com/dashboard) and click **Create an App**. Any name will do.
2. Set the Redirect URI to `http://127.0.0.1:8080`
3. Tick **Web API** and save.
4. Keep the app's settings open. You'll need the **Client ID** and **Client Secret** in the next step.

### 3. Start the Presto
Plug Presto into any USB charger. Follow the instructions on its screen to connect Wi-Fi and Spotify.

| Wi-Fi | Spotify |
|---|---|
| <img src="screenshots/presto-wifi-setup-screen.png" width="240"> | <img src="screenshots/presto-connect-spotify-screen.png" width="240"> |

Then play something on Spotify, on any device.

## Usage

The buttons are invisible unless tapped. They show for a few seconds after startup, so you can see where to tap:

<img src="screenshots/presto-controls-screen.png" width="240">

Everything else is in the menu, in the top right corner. 

## Troubleshooting

| Problem | What to do |
|---|---|
| **Spotify login expired** | Scan the code on the screen and log in again. Spotify requires this every 180 days. |
| **Spotify app rejected** | Check that your app exists in the [Spotify developer dashboard](https://developer.spotify.com/dashboard), and that the Client ID and Client Secret are right. |
| **Spotify API-limit reached** | Wait. It continues by itself. |
| New Wi-Fi name or password | Tap the screen when the Presto says it can't connect. |
| No album art | The image service, wsrv.nl, may be down. Try again later. |
| □ in a track name | The Presto has no font for that script, such as Arabic, Hebrew or Thai. |

## Updating

Download the new version and upload the contents of `src` again. Your settings and logins are kept.

## Technical details

Tested with Presto firmware v1.0.0. Don't use firmware v2.0.0: it can freeze the Presto when the app saves a file, such as when you change a setting ([pimoroni/presto#121](https://github.com/pimoroni/presto/issues/121)). If your firmware doesn't include `aiohttp`, install it with `mpremote mip install aiohttp`.

The constants named below are in `src/spotify/`: the polling ones in `polling.py`, the LED ones in `leds.py`.

### Online services

| Service | Used for |
|---|---|
| `api.spotify.com` | What's playing, playback controls, top lists and liked songs |
| `accounts.spotify.com` | Login and access tokens |
| `wsrv.nl` | Resizes cover art and artist pictures for the screen. It gets the image's address, but no account data. |
| `ip-api.com`, `timeapi.io` | Time zone for the clock. Asked when the clock is first used and when you tap **Detect time zone**. |
| `api.github.com` | Checks for a new version when you open **App info** |

Spotify is asked what's playing every 10 seconds (`SPOTIFY_POLL_INTERVAL`). After 10 minutes without music or a tap (`SLOW_POLL_AFTER`) that drops to every 30 seconds, so the screen can take that long to wake up when music starts.

### Spotify access

These are optional and chosen when you log in. To add one later, go to **Settings > Spotify access**.

| Access | Spotify scopes | Used for |
|---|---|---|
| Top tracks and artists | `user-top-read` | My music, Your rankings, idle screen covers |
| Add to liked songs | `user-library-read`, `user-library-modify` | Add to liked songs |

To take access away, remove the app on [Spotify's account page](https://www.spotify.com/account/apps/) and log in again.

### Top lists

Rankings come from Spotify's lists of your top 50 tracks and artists over about 4 weeks, 6 months and a year. If a track is on several lists, a random one of its rankings is shown.

The lists are saved on the Presto to stay within Spotify's request limits. The 4-week lists are updated daily, the others weekly.

### LEDs

The firmware picks the LED colours from what's on screen (`auto_ambient_leds`). For dark covers, PrestoDeck uses the cover's average colour instead and brightens it so the LEDs stay visible.

| Constant | Default | Effect |
|---|---|---|
| `LED_BRIGHTNESS_ENABLED` | `True` | `False` turns the minimum brightness off |
| `LED_DARK_THRESHOLD` | `60` | Covers darker than this (0–255) get brightened LEDs |
| `LED_MIN_BRIGHTNESS` | `34` | Minimum LED brightness (0–255) |
| `LED_MIN_COLOR` | `(50, 30, 10)` | Colour for black covers, and when the cover fails to load |

### Wi-Fi setup

The Presto starts its own WPA2 network with a new random password each time. It answers every DNS lookup and page request with the setup page, so phones open it as a Wi-Fi sign-in page.

### Fonts

Each script has its own file in `src/fonts/`. To save space, you can leave out any of them except `latin.glyphs`.

| File | Contents | Size |
|---|---|---|
| `latin.glyphs` | European Latin, Vietnamese, punctuation | 41 KB |
| `greek.glyphs` | Greek | 6 KB |
| `cyrillic.glyphs` | Cyrillic | 7 KB |
| `kana.glyphs` | Japanese hiragana and katakana | 27 KB |
| `hangul.glyphs` | Korean, 2,350 common syllables | 268 KB |
| `han.glyphs` | Chinese and Japanese, about 7,200 common characters | 1.3 MB |

- Japanese needs both `kana` and `han`.
- Without their file, Greek, Cyrillic, Korean and kana are spelled in Latin letters.
- Chinese and Japanese share the Japanese character forms.
- Emoji are left out.

The firmware's PicoVector can only load whole font files, and these are too big for it. For each screen, the Presto builds a small font in memory with just the characters it needs.

The files are built with `adhoc/build_fonts.py` (needs `pip install fonttools`).

### Files saved on the Presto

| File | Contents |
|---|---|
| `wifi.json` | Wi-Fi name and password |
| `spotify_token.json` | Spotify login |
| `settings.json` | Settings |
| `cache/` | Top lists. Emptied when you log in to Spotify again. |

## Credits

- Original project: [fatihak/PrestoDeck](https://github.com/fatihak/PrestoDeck)
- Spotify client adapted from [MicroPython Spotify Web API](https://github.com/tltx/micropython-spotify-web-api)
- Icons: [Icons8](https://icons8.com)
- Fonts: [Noto Sans and Noto Sans CJK](https://notofonts.github.io/), SIL Open Font License (`src/fonts/OFL.txt`)

More about the Presto: [getting started](https://learn.pimoroni.com/article/getting-started-with-presto), [GitHub](https://github.com/pimoroni/presto)
