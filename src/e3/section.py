"""Minimum-cost QEM levels under independent background and section limits."""
from dataclasses import dataclass

import numpy as np

from .solver import choose


@dataclass(frozen=True)
class SectionIndex:
    count: np.ndarray       # block x level, zero means absent
    surface: np.ndarray     # original lattice maximum per block and level
    bounds: np.ndarray      # block XYZ min/max
    owner: np.ndarray       # tile -> block
    boxes: np.ndarray       # tile XY min/max
    error: np.ndarray       # tile x level

    def __post_init__(self):
        n, k = self.count.shape
        m = len(self.owner)
        if (self.surface.shape != (n, k) or self.bounds.shape != (n, 6)
                or self.error.shape != (m, k) or self.boxes.shape != (m, 4)
                or not np.array_equal(np.unique(self.owner), np.arange(n))
                or not np.isfinite(self.boxes).all() or not np.isfinite(self.bounds).all()
                or np.any(self.boxes[:, :2] > self.boxes[:, 2:])
                or np.any(self.count[:, 0] <= 0) or np.any(self.surface[:, 0] != 0)
                or np.any(self.error[:, 0] != 0)):
            raise ValueError("Invalid section index or missing REF")
        for errors, counts in ((self.surface, self.count), (self.error, self.count[self.owner])):
            if np.any((counts > 0) & (~np.isfinite(errors) | (errors < 0))):
                raise ValueError("Invalid residual for existing level")

    @classmethod
    def from_blocks(cls, count, surface, bounds):
        return cls(count, surface, bounds, np.arange(len(count)), bounds[:, [0, 1, 3, 4]], surface)

    def whole(self):
        peak = np.zeros_like(self.surface)
        np.maximum.at(peak, self.owner, self.error)
        return SectionIndex(self.count, self.surface, self.bounds, np.arange(len(peak)),
                            self.bounds[:, [0, 1, 3, 4]], peak)

    def selector(self, background, tolerance):
        return Selector(self, background, tolerance)

    def budgeted(self, plane, active, background, divisor):
        """Minimize the worst predicted section residual at fixed active REF budget."""
        if divisor not in (2, 4, 8) or not np.isfinite(background) or background < 0:
            raise ValueError("Invalid budget or background")
        mask = np.asarray(active, dtype=bool)
        if mask.shape != (len(self.count),):
            raise ValueError("Active mask does not match blocks")
        normal, offset = vertical(plane)
        lo, hi = project(self.boxes, normal)
        hits = (lo <= offset) & (offset <= hi) & mask[self.owner]
        peak = np.zeros_like(self.surface, dtype=float)
        np.maximum.at(peak, self.owner[hits], self.error[hits])
        allowed = (self.count > 0) & (self.surface <= background)
        ids = np.flatnonzero(mask)
        candidates = [np.flatnonzero(allowed[b]) for b in ids]
        groups = [[(float(peak[b, k]), int(self.count[b, k])) for k in levels]
                  for b, levels in zip(ids, candidates)]
        result = choose(groups, int(self.count[ids, 0].sum()) // divisor)
        if result is None:
            return None
        eps, choices, total = result
        pick = np.full(len(self.count), -1, dtype=np.int8)
        pick[ids] = [levels[k] for levels, k in zip(candidates, choices)]
        return eps, pick, total


def vertical(plane):
    p = np.asarray(plane, dtype=float)
    if p.shape != (4,) or not np.isfinite(p).all() or p[2] != 0 or not p[:2].any():
        raise ValueError("Expected finite vertical cutting plane")
    return (p[0], p[1]), -p[3]


def project(boxes, normal):
    """Intervals of offsets at which a plane touches each closed XY box."""
    a, b = normal
    x, y, u, v = boxes.T
    if a < 0:
        x, u = u, x
    if b < 0:
        y, v = v, y
    return a*x + b*y, a*u + b*v


class Selector:
    def __init__(self, index, background, tolerance):
        if not np.isfinite([background, tolerance]).all() or min(background, tolerance) < 0:
            raise ValueError("Expected finite nonnegative limits")
        allowed = (index.count > 0) & (index.surface <= background)
        self.costs = np.where(allowed, index.count, np.inf)
        bad = (index.error > tolerance) & allowed[index.owner]
        keep = bad.any(axis=1)
        self.owner = index.owner[keep]
        self.boxes = index.boxes[keep]
        self.bad = bad[keep]

    def _active(self, active):
        mask = np.asarray(active, dtype=bool)
        if mask.shape != (len(self.costs),):
            raise ValueError("Active mask does not match blocks")
        return mask

    def full(self, plane, active):
        normal, offset = vertical(plane)
        mask = self._active(active)
        lo, hi = project(self.boxes, normal)
        hits = np.flatnonzero((lo <= offset) & (offset <= hi) & mask[self.owner])
        blocked = np.zeros(self.costs.shape, dtype=bool)
        np.logical_or.at(blocked, self.owner[hits], self.bad[hits])
        pick = np.where(blocked, np.inf, self.costs).argmin(axis=1)
        return np.where(mask, pick, -1).astype(np.int8)

    def sweep(self):
        return Sweep(self)


class Sweep:
    """One stream per session. A level is blocked iff its overlap count is positive."""

    def __init__(self, selector):
        self.selector = selector
        self.normal = None
        self.rebuilds = 0

    def _rebuild(self, normal, offset):
        s = self.selector
        lo, hi = project(s.boxes, normal)
        self.events = []
        # At exactly t, include starts at t but do not remove ends at t.
        for values, side, sign in ((lo, "right", 1), (hi, "left", -1)):
            order = np.argsort(values)
            keys = values[order]
            self.events.append((keys, order, side, sign, keys.searchsorted(offset, side)))
        hit = (lo <= offset) & (offset <= hi)
        self.overlaps = np.zeros(s.costs.shape, dtype=np.int32)
        np.add.at(self.overlaps, s.owner[hit], s.bad[hit])
        self.pick = np.where(self.overlaps, np.inf, s.costs).argmin(axis=1).astype(np.int8)
        self.normal = normal
        self.rebuilds += 1

    def step(self, plane, active):
        normal, offset = vertical(plane)
        s = self.selector
        mask = s._active(active)
        if normal != self.normal:
            self._rebuild(normal, offset)
        else:
            changed = []
            for i, (keys, order, side, sign, old) in enumerate(self.events):
                new = keys.searchsorted(offset, side)
                if new == old:
                    continue
                moved = order[min(old, new):max(old, new)]
                blocks = s.owner[moved]
                direction = sign if new > old else -sign
                np.add.at(self.overlaps, blocks, direction * s.bad[moved])
                changed.append(blocks)
                self.events[i] = keys, order, side, sign, new
            if changed:
                ids = np.unique(np.concatenate(changed))
                valid_costs = np.where(self.overlaps[ids], np.inf, s.costs[ids])
                self.pick[ids] = valid_costs.argmin(axis=1)
        # Keep counts for inactive tiles too, so newly exposed layers are current.
        return np.where(mask, self.pick, -1)


def load_index(path, pilot):
    """Refuse different block order or a different QEM cost/error table."""
    with np.load(path, allow_pickle=False) as data:
        for key in ("scene", "count", "surface", "bounds"):
            if not np.array_equal(data[key], pilot[key]):
                raise ValueError(f"Pilot and section index differ in {key}")
        return SectionIndex(**{k: data[k] for k in SectionIndex.__dataclass_fields__})
