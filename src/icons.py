"""The icons on the menu tiles' badges, drawn as vector shapes."""
import math

from picovector import Polygon


def icon_polygons(name, x, y, r):
    """Returns an icon as a list of polygons, centered on x, y and fitting in a square of half-width r."""
    if name == "heart":
        # The classic heart curve, which spans x -16...16 and y -12...17 (screen up is minus)
        s = r / 16
        points = []
        for i in range(36):
            t = 2 * math.pi * i / 36
            points.append((x + s * 16 * math.sin(t) ** 3,
                           y - s * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t) + 2.5)))
        return [Polygon().path(*points)]
    # play: as wide as 0.87 times its height, and a bit to the right, where it looks centered
    w, shift = 0.87 * 2 * r, 0.08 * 1.74 * r
    left = x - w / 2 + shift
    return [Polygon().path((left, y - r), (left + w, y), (left, y + r))]
