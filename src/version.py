"""PrestoDeck's version, and the check for a newer one on GitHub."""
import gc

import aiohttp
import uasyncio as asyncio

VERSION = "2026.12.20"  # the release date. The release on GitHub has the same text as its tag.
PROJECT = "github-0/PrestoDeck-v2"
PROJECT_URL = "github.com/" + PROJECT
LATEST_URL = "https://api.github.com/repos/" + PROJECT + "/releases/latest"
CHECK_TIMEOUT = 10  # seconds


async def newer_version():
    """Returns the latest release's version if it's newer than this one, or else None."""
    async def get():
        async with aiohttp.ClientSession() as client:
            async with client.get(LATEST_URL) as response:
                return await response.json()
    gc.collect()  # free the last connection's SSL context before opening the next one
    latest = (await asyncio.wait_for(get(), CHECK_TIMEOUT))["tag_name"]
    return latest if _numbers(latest) > _numbers(VERSION) else None


def _numbers(version):
    return [int(part) for part in version.split(".")]
