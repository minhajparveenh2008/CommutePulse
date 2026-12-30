"""Small geometry helpers for the Crowd Map: put stops and GPS fixes on route shapes and cut pieces out of them."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from math import cos, radians

import numpy as np

LAT0 = 13.05   # Chennai; flat x/y metres are accurate enough over the city
M_PER_LAT = 110_600.0
M_PER_LON = 111_320.0 * cos(radians(LAT0))

LonLat = tuple[float, float]


def to_xy(lonlat: np.ndarray) -> np.ndarray:
    return np.column_stack((lonlat[:, 0] * M_PER_LON, lonlat[:, 1] * M_PER_LAT))


def distance_m(a: LonLat, b: LonLat) -> float:
    return float(np.hypot((a[0] - b[0]) * M_PER_LON, (a[1] - b[1]) * M_PER_LAT))


@dataclass(frozen=True, eq=False)
class Track:
    """One route shape. Positions along it are metres from its first point."""

    lonlat: np.ndarray

    @cached_property
    def xy(self) -> np.ndarray:
        return to_xy(self.lonlat)

    @cached_property
    def along(self) -> np.ndarray:
        steps = np.hypot(*np.diff(self.xy, axis=0).T)
        return np.concatenate(([0.0], np.cumsum(steps)))

    @property
    def length(self) -> float:
        return float(self.along[-1])

    def project(self, point: LonLat) -> tuple[float, float]:
        """(metres along the track, metres away from it) of the closest point."""
        p = np.array([point[0] * M_PER_LON, point[1] * M_PER_LAT])
        start, step = self.xy[:-1], np.diff(self.xy, axis=0)
        size = np.maximum((step ** 2).sum(axis=1), 1e-9)
        share = np.clip(((p - start) * step).sum(axis=1) / size, 0.0, 1.0)
        gap = np.hypot(*(start + step * share[:, None] - p).T)
        i = int(gap.argmin())
        return float(self.along[i] + share[i] * (self.along[i + 1] - self.along[i])), float(gap[i])

    def at(self, s: float) -> LonLat:
        return float(np.interp(s, self.along, self.lonlat[:, 0])), float(np.interp(s, self.along, self.lonlat[:, 1]))

    def cut(self, a: float, b: float) -> list[LonLat]:
        """The piece from a to b, reversed when b is before a."""
        lo, hi = min(a, b), max(a, b)
        inside = self.lonlat[(self.along > lo + 0.5) & (self.along < hi - 0.5)]
        piece = [self.at(lo), *((float(x), float(y)) for x, y in inside), self.at(hi)]
        return piece if a <= b else piece[::-1]


def simplified(path: list[LonLat], tolerance_m: float) -> list[LonLat]:
    """Drops points that lie on a straight stretch, so the browser downloads less. Corners stay."""
    kept = [path[0]]
    for here, after in zip(path[1:-1], path[2:]):
        if Track(np.array([kept[-1], after])).project(here)[1] > tolerance_m or distance_m(kept[-1], here) > 400:
            kept.append(here)
    return [*kept, path[-1]]


def without_kinks(path: list[LonLat], max_turn_deg: float, max_leg_m: float) -> list[LonLat]:
    """Removes short sideways jogs. Published rail shapes hop between the up and down track, which no train does."""
    path = list(path)
    i = 1
    while i < len(path) - 1:
        before, here, after = to_xy(np.array(path[i - 1:i + 2]))
        turn = np.degrees(np.arctan2(*(after - here)[::-1]) - np.arctan2(*(here - before)[::-1]))
        sharp = abs((turn + 180) % 360 - 180) > max_turn_deg
        if sharp and min(np.hypot(*(here - before)), np.hypot(*(after - here))) < max_leg_m:
            del path[i]
            i = max(1, i - 1)   # the point before it now has a new neighbour
        else:
            i += 1
    return path


def path_length(path: list[LonLat]) -> float:
    return sum(distance_m(a, b) for a, b in zip(path, path[1:]))


def rounded(path: list[LonLat]) -> list[list[float]]:
    return [[round(x, 5), round(y, 5)] for x, y in path]
