"""The time zone for the idle screen's clock. The Presto only knows UTC, from Spotify's answers."""
import gc
import time

import aiohttp
import uasyncio as asyncio

from language import tr

# Free services that need no account. The first one names the time zone of the internet address that asks
# (non-commercial use only), the second one knows that time zone's details.
ZONE_NAME_URL = "http://ip-api.com/json/?fields=timezone"
ZONE_URL = "https://timeapi.io/api/timezone/zone?timeZone="
ZONE_TIMEOUT = 10  # seconds per attempt
ZONE_ATTEMPTS = 2  # the services sometimes fail once

# The time zones to choose from, in minutes ahead of UTC: the whole hours, and those in between that are in use
UTC_OFFSETS = sorted([hour * 60 for hour in range(-11, 15)] + [-570, -210, 210, 270, 330, 345, 390, 570, 630])

# When summer time starts and ends: (month, the first Sunday from this day on, hour in standard time, for the EU in UTC)
EU = (3, 25, 1), (10, 25, 1)
NORTH_AMERICA = (3, 8, 2), (11, 1, 1)
AUSTRALIA = (10, 1, 2), (4, 1, 2)
NEW_ZEALAND = (9, 24, 2), (4, 1, 2)


async def detect_time_zone():
    """Returns the time zone at the Presto's internet address, as (name, minutes ahead of UTC in standard time, whether
    it has summer time), or None."""
    async def get(url):
        async with aiohttp.ClientSession() as client:
            async with client.get(url) as response:
                return await response.json()

    async def detect():
        name = (await get(ZONE_NAME_URL))["timezone"]
        zone = await get(ZONE_URL + name.replace("/", "%2F"))
        return name, zone["standardUtcOffset"]["seconds"] // 60, zone["hasDayLightSaving"]
    for _ in range(ZONE_ATTEMPTS):
        gc.collect()  # free the last connection's SSL context before opening the next one
        try:
            return await asyncio.wait_for(detect(), ZONE_TIMEOUT)
        except Exception as e:
            print("Failed to detect the time zone:", repr(e))
            await asyncio.sleep(1)
    return None


def _passed(now, change):
    """Whether one of the changes above has happened this year."""
    month, first_day, hour = change
    _, now_month, day, now_hour, _, _, weekday = time.gmtime(now)[:7]  # weekday: 0 is Monday
    if now_month != month:
        return now_month > month
    sunday = first_day + (day + 6 - weekday - first_day) % 7
    return (day, now_hour) >= (sunday, hour)


def summer_dates(offset):
    """Returns when summer time starts and ends in the part of the world with that offset."""
    return NORTH_AMERICA if offset <= -180 else EU if offset < 570 else AUSTRALIA if offset < 720 else NEW_ZEALAND


def summer_dates_text(offset):
    """Returns summer_dates() in words, as two lines."""
    return {
        EU: (tr("From the last Sunday of March"), tr("to the last Sunday of October")),
        NORTH_AMERICA: (tr("From the second Sunday of March"), tr("to the first Sunday of November")),
        AUSTRALIA: (tr("From the first Sunday of October"), tr("to the first Sunday of April")),
        NEW_ZEALAND: (tr("From the last Sunday of September"), tr("to the first Sunday of April")),
    }[summer_dates(offset)]


def is_summer_time(now, offset):
    """Whether it's summer time at the Unix time now, in the part of the world with that offset."""
    start, end = summer_dates(offset)
    if start != EU[0]:
        now += offset * 60
    if start[0] < end[0]:
        return _passed(now, start) and not _passed(now, end)
    return _passed(now, start) or not _passed(now, end)  # over New Year, in the southern half of the world


def utc_text(offset):
    """Returns e.g. "UTC+5:30"."""
    hours, minutes = divmod(abs(offset), 60)
    return "UTC{}{}{}".format("-" if offset < 0 else "+", hours, ":{:02}".format(minutes) if minutes else "")


def local_time(now, offset, summer_time):
    """Returns the time at the Unix time now, e.g. "20:48". offset: minutes ahead of UTC in standard time.
    summer_time: whether to add an hour in summer."""
    if summer_time and is_summer_time(now, offset):
        offset += 60
    return "{:02}:{:02}".format(*time.gmtime(now + offset * 60)[3:5])
