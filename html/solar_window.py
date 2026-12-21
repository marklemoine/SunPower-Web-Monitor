"""Approximate daylight at configured coordinates, with no network access."""

import calendar
import math
from datetime import datetime, timezone


_HORIZON = math.cos(math.radians(90.833))


def _above_horizon(stamp, latitude, longitude):
    # NOAA equation of time and solar declination approximation.
    instant = datetime.fromtimestamp(stamp, timezone.utc)
    minutes = instant.hour * 60 + instant.minute + instant.second / 60
    year_length = 366 if calendar.isleap(instant.year) else 365
    gamma = math.tau / year_length * (instant.timetuple().tm_yday - 1 + (minutes - 720) / 1440)
    c1, s1 = math.cos(gamma), math.sin(gamma)
    c2, s2 = math.cos(2 * gamma), math.sin(2 * gamma)
    offset = 229.18 * (.000075 + .001868 * c1 - .032077 * s1 - .014615 * c2 - .040849 * s2)
    declination = (.006918 - .399912 * c1 + .070257 * s1 - .006758 * c2 + .000907 * s2
                   - .002697 * math.cos(3 * gamma) + .00148 * math.sin(3 * gamma))
    hour_angle = math.radians((minutes + offset + 4 * longitude) / 4 - 180)
    lat = math.radians(latitude)
    zenith_cosine = math.sin(lat) * math.sin(declination) + math.cos(lat) * math.cos(declination) * math.cos(hour_angle)
    return zenith_cosine >= _HORIZON


def daylight_intervals(start, end, latitude, longitude):
    """Find the intervals above the apparent horizon, including polar days and nights."""
    previous = start
    day = _above_horizon(start, latitude, longitude)
    rise = start if day else None
    while previous < end:
        sample = min(end, previous + 600)
        current_day = _above_horizon(sample, latitude, longitude)
        if current_day != day:
            low, high = previous, sample
            while high - low > 1:
                middle = (low + high) / 2
                if _above_horizon(middle, latitude, longitude) == day:
                    low = middle
                else:
                    high = middle
            if day:
                yield rise, high
            else:
                rise = high
        previous, day = sample, current_day
    if day and rise < end:
        yield rise, end
