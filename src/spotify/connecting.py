"""Connecting: Wi-Fi, its setup, and the Spotify login, with the screens that ask the user to fix them."""
import gc
import time
import uasyncio as asyncio
import machine
import network

from spotify.spotify_client import NO_LOGIN, Session, SpotifyWebApiClient

from language import tr
import wifi_setup
try:
    import secrets
except ImportError:
    secrets = None  # optional: Wi-Fi and Spotify details can both be entered on the Presto

WIFI_RETRY_INTERVAL = 30        # seconds between Wi-Fi reconnect attempts while it's down
WIFI_CONNECT_TIMEOUT = 20       # seconds per Wi-Fi connect attempt at startup


class Connecting:
    """The Spotify app's methods for Wi-Fi and the Spotify login."""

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
        from spotify.relogin import Relogin
        gc.collect()
        url = None
        try:
            self.relogin = Relogin(session, self.relogin_succeeded)
            await self.relogin.start()
            url = "http://{}/".format(network.WLAN(network.STA_IF).ifconfig()[0])
        except Exception as e:
            print("Failed to start re-login page:", e)
        self.show_relogin_screen(reason, url)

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
