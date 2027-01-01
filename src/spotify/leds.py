"""The LEDs: they follow the screen, except for dark covers, the clock and while the screen is off."""
import time

# Set to False to disable minimum LED brightness.
LED_BRIGHTNESS_ENABLED = True
# Perceived brightness (0–255) of the cover's average colour below which the LEDs stop following
# the screen and all 7 show that colour instead.
# Raise to make the override trigger more eagerly; lower to only override very dark albums.
LED_DARK_THRESHOLD = 60
# During that override the average colour is brightened to at least this perceived
# brightness (0–255). Raise to brighten, lower to dim.
LED_MIN_BRIGHTNESS = 34
# RGB colour used instead when the cover is black or has no art.
LED_MIN_COLOR = (50, 30, 10)


class Leds:
    """The Spotify app's methods for the LEDs."""

    def hold_led_color(self, rgb):
        """Holds all LEDs at rgb, or lets them follow the screen again if rgb is None."""
        # Turning auto_ambient on again restarts its smoothing from black, which dims the LEDs for a moment
        if not LED_BRIGHTNESS_ENABLED or rgb == self.led_hold:
            return
        self.led_hold = rgb
        if not self.asleep and not self.showing_clock:
            self.update_leds()

    def update_leds(self):
        """Turns the LEDs off for the clock and while asleep, or else back to the colour they're held at or the screen's."""
        if self.asleep or self.showing_clock:
            self.set_leds((0, 0, 0))
        elif self.led_hold:
            self.set_leds(self.led_hold)
        else:
            self.presto.auto_ambient_leds(True)

    def set_leds(self, rgb):
        """Sets all LEDs to a colour and stops them following the screen."""
        # While following, the firmware keeps large sums in place of the LEDs' colours, which would flash brightly if
        # shown. Turning it on clears them. It may still be adding to them (~2 ms per pass), so then overwrite them
        # until that's surely over.
        self.presto.auto_ambient_leds(True)
        self.presto.auto_ambient_leds(False)
        end = time.ticks_add(time.ticks_ms(), 5)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            for i in range(7):
                self.presto.set_led_rgb(i, *rgb)


def perceived_brightness(r, g, b):
    return (r * 299 + g * 587 + b * 114) // 1000

def dark_led_color(rgb):
    """Returns the colour to hold the LEDs at for a cover of average colour rgb, or None if
    the cover is bright enough for the LEDs to follow the screen."""
    br = perceived_brightness(*rgb)
    if br >= LED_DARK_THRESHOLD:
        return None
    if br == 0:
        return LED_MIN_COLOR
    if br >= LED_MIN_BRIGHTNESS:
        return rgb
    # Scale all channels by the same factor to keep the hue
    return tuple(min(255, c * LED_MIN_BRIGHTNESS // br) for c in rgb)
