"""Numpy cumulus field seen from the ground: density in 3D, sun shadow through it, and pictures of it by direction.

Helper of cloud_sky.py, not a tool. Lengths are metres. Pictures hold sun light, sky light and opacity, so the
caller can light them with any sun and sky colour.
"""
import math

import numpy as np

SPAN, REACH, CELL, LAYER, BASE = 96000.0, 46000.0, 125.0, 80.0, 750.0
SIGMA, EARTH = 0.012, 1.7e7                                       # extinction per metre, twice the refracted Earth radius


def _fade(t):
    return t * t * (3 - 2 * t)


def _value_noise(rng, shape, cells):
    """Periodic smooth noise from 0 to 1 with `cells` blobs along each axis."""
    out = rng.random((cells,) * len(shape), dtype=np.float32)
    for axis, n in enumerate(shape):
        at = np.arange(n, dtype=np.float32) * cells / n
        i = at.astype(int)
        t = _fade(at - i).reshape([-1 if a == axis else 1 for a in range(len(shape))])
        out = np.take(out, i, axis) * (1 - t) + np.take(out, (i + 1) % cells, axis) * t
    return out


def _billows(rng, n, cells):
    """Periodic inverted cell noise: rounded lumps with sharp creases, like cauliflower tops."""
    seeds = rng.random((cells, cells, cells, 3), dtype=np.float32)
    at = (np.arange(n, dtype=np.float32) + 0.5) * cells / n
    i = at.astype(int)
    f = at - i
    best = np.full((n, n, n), 9.0, np.float32)
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            for c in (-1, 0, 1):
                s = seeds[np.ix_((i + a) % cells, (i + b) % cells, (i + c) % cells)]
                d = (s[..., 0] + a - f[:, None, None]) ** 2 + (s[..., 1] + b - f[None, :, None]) ** 2 + (s[..., 2] + c - f[None, None, :]) ** 2
                np.minimum(best, d, out=best)
    return 1 - np.clip(np.sqrt(best), 0, 1)


class Field:
    def __init__(self, sun, cover, bank, top_deg, softness, seed):
        rng = np.random.default_rng(seed)
        self.tall = max(math.tan(math.radians(top_deg)) * 24000.0 - BASE * 0.6, 300.0)
        self.soft = 40 + 160 * softness
        n = int(SPAN / CELL)
        # Lumps of 1100 m, 370 m and 120 m in one tile, and a finer tile for the edges.
        self.lumps = 0.55 * _billows(rng, 128, 4) + 0.30 * _billows(rng, 128, 11) + 0.15 * _billows(rng, 128, 29)
        self.lumps -= self.lumps.mean()
        self.tile = 4600.0
        self.wisps = 0.6 * _billows(rng, 64, 5) + 0.4 * _value_noise(rng, (64,) * 3, 13)
        self.wisps -= self.wisps.mean()
        self.fine = 610.0
        plan = sum(w * _value_noise(rng, (n, n), c) for w, c in ((0.30, 12), (0.34, 31), (0.24, 67), (0.12, 139)))
        rank = np.empty(n * n, np.float32)
        rank[np.argsort(plan, axis=None)] = np.linspace(0, 1, n * n, dtype=np.float32)
        rank = rank.reshape(n, n)                                 # share of the plan below each value, so cover is exact
        at = (np.arange(n) + 0.5) * CELL - SPAN / 2
        far = np.hypot(at[:, None], at[None, :])
        mix = _fade(np.clip((far - 13000) / 9000, 0, 1))
        share = np.clip(0.55 * cover * (1 - mix) + 0.62 * bank * mix, 0, 0.95)
        over = rank - (1 - share)
        size = np.where(over > 0, np.sqrt(np.clip(over, 0, 1) / 0.45), 0)
        big = 0.45 + 0.55 * mix                                   # clouds overhead stay smaller than the bank
        self.high = np.where(over > 0, self.tall * big * np.minimum(size, 1.15), over * 6000 - 60).astype(np.float32)
        self.n = n
        self._shadow(sun)

    def _lookup(self, table, x, y):
        i, j = np.floor((x + SPAN / 2) / CELL - 0.5), np.floor((y + SPAN / 2) / CELL - 0.5)
        u, v = (x + SPAN / 2) / CELL - 0.5 - i, (y + SPAN / 2) / CELL - 0.5 - j
        i, j, n = i.astype(np.int32) % self.n, j.astype(np.int32) % self.n, self.n
        i2, j2, flat = (i + 1) % n, (j + 1) % n, table.reshape(-1)
        return ((flat[i * n + j] * (1 - v) + flat[i * n + j2] * v) * (1 - u) + (flat[i2 * n + j] * (1 - v) + flat[i2 * n + j2] * v) * u)

    @staticmethod
    def _tiled(table, size, x, y, z):
        """Trilinear lookup in a repeating cube."""
        m, out = table.shape[0], 0.0
        p = [np.asarray(c) / size * m for c in (x, y, z)]
        i = [np.floor(c) for c in p]
        f = [(c - k).astype(np.float32) for c, k in zip(p, i)]
        i = [k.astype(np.int32) % m for k in i]
        flat = table.reshape(-1)
        for a in (0, 1):
            for b in (0, 1):
                ab = ((i[0] + a) % m * m + (i[1] + b) % m) * m
                w = (f[0] if a else 1 - f[0]) * (f[1] if b else 1 - f[1])
                out = out + w * (flat[ab + i[2]] * (1 - f[2]) + flat[ab + (i[2] + 1) % m] * f[2])
        return out

    def density(self, x, y, h, high, fine=True):
        """0-1 at height h above the cloud base."""
        rough = 1500 * np.clip(h / 500, 0.25, 1) * min(self.tall / 1500, 1)
        lift = high - h + rough * self._tiled(self.lumps, self.tile, x, y, h * 1.15)
        if fine:
            lift = lift + 0.32 * rough * self._tiled(self.wisps, self.fine, x, y, h)
        # Bases sit at one level but sag and fray, never a ruled line.
        sag = 260 * self._tiled(self.lumps, self.tile * 0.8, y, x, h * 0.3 + 900.0)
        return np.clip(lift / self.soft, 0, 1) * np.clip((h - 90 + sag) / 190, 0, 1) ** 1.5

    def _shadow(self, sun):
        """Optical depth toward the sun on a coarse grid, one layer at a time from the top down."""
        rise = max(math.asin(sun[2]), math.radians(4))
        flat = max(math.hypot(sun[0], sun[1]), 1e-6)
        run = LAYER / math.tan(rise) / CELL
        sx, sy = sun[0] / flat * run, sun[1] / flat * run
        at = ((np.arange(self.n) + 0.5) * CELL - SPAN / 2).astype(np.float32)
        X, Y = np.meshgrid(at, at, indexing="ij")
        layers = int((self.tall * 1.15 + 700) / LAYER) + 1
        self.dark = np.zeros((layers + 1, self.n, self.n), np.float32)

        def shift(a, dx, dy):
            i, j = math.floor(dx), math.floor(dy)
            u, v = dx - i, dy - j
            b = np.roll(a, (-i, -j), (0, 1))
            b = b * (1 - u) + np.roll(b, -1, 0) * u
            return b * (1 - v) + np.roll(b, -1, 1) * v
        for k in range(layers - 1, -1, -1):
            h = (k + 0.5) * LAYER
            d = np.zeros((self.n, self.n), np.float32)
            on = self.high - h > -900
            if on.any():
                d[on] = self.density(X[on], Y[on], h, self.high[on], fine=False)
            path = SIGMA * LAYER / math.sin(rise) * d
            self.dark[k] = shift(self.dark[k + 1], sx, sy) + 0.5 * path + 0.5 * shift(path, 0.5 * sx, 0.5 * sy)

    def sun_depth(self, x, y, h):
        k = np.clip(h / LAYER - 0.5, 0, self.dark.shape[0] - 1.001)
        i = k.astype(np.int32)
        u = k - i
        a = np.floor((x + SPAN / 2) / CELL).astype(np.int32) % self.n
        b = np.floor((y + SPAN / 2) / CELL).astype(np.int32) % self.n
        a2, b2 = (np.floor((c + SPAN / 2) / CELL + 0.5).astype(np.int32) % self.n for c in (x, y))
        return 0.5 * ((self.dark[i, a, b] + self.dark[i, a2, b2]) * (1 - u) + (self.dark[i + 1, a, b] + self.dark[i + 1, a2, b2]) * u)

    def picture(self, azimuth, elevation, sun, clear_air, step=0.0045):
        """Sun light, sky light and opacity for rays given in radians. clear_air fades distant cloud into the sky."""
        shape = np.broadcast(azimuth, elevation).shape
        az, el = (np.broadcast_to(a, shape).reshape(-1).astype(np.float32) for a in (azimuth, elevation))
        cx, cy, tan = np.cos(az), np.sin(az), np.tan(np.clip(el, 1e-4, 1.55))
        cos_el = np.cos(el)
        facing = cx * cos_el * sun[0] + cy * cos_el * sun[1] + np.sin(el) * sun[2]
        # Light that scattered several times is softer and less directional: three rounds, each weaker and flatter.
        rounds = []
        for i in range(3):
            g = 0.72 * 0.5 ** i
            fwd = (1 - g * g) / (1 + g * g - 2 * g * facing) ** 1.5
            back = (1 - 0.09) / (1 + 0.09 + 0.6 * facing) ** 1.5
            rounds.append((0.62 ** i * 1.25, 0.36 ** i, (0.7 * fwd + 0.3 * back) / (4 * math.pi)))
        clear = np.ones(az.size, np.float32)
        sunlit, skylit, solid = (np.zeros(az.size, np.float32) for _ in range(3))
        ceiling = self.tall * 1.15 + 700
        d, rng = 1500.0, np.random.default_rng(1)
        jitter = rng.random(az.size, dtype=np.float32)
        while d < REACH:
            gap = min(max(d * step, 40.0), 130.0)
            level = d * tan + d * d / EARTH - BASE
            on = np.flatnonzero((level > 0) & (level < ceiling) & (clear > 0.01))
            if on.size:
                r = d + gap * jitter[on]
                x, y = r * cx[on], r * cy[on]
                h = r * tan[on] + r * r / EARTH - BASE
                high = self._lookup(self.high, x, y)
                near = high - h > -900
                on, r, x, y, h, high = (v[near] for v in (on, r, x, y, h, high))
                if on.size:
                    dens = self.density(x, y, h, high) * np.clip((REACH - r) / 9000, 0, 1)
                    hit = dens > 0.002
                    on, r, x, y, h, dens = (v[hit] for v in (on, r, x, y, h, dens))
                if on.size:
                    stop = 1 - np.exp(-SIGMA * dens * gap / cos_el[on])
                    deep = self.sun_depth(x, y, h)
                    glow = sum(a * p[on] * np.exp(-deep * b) for a, b, p in rounds)
                    seen = clear[on] * stop
                    air = np.exp(-r / clear_air)
                    sunlit[on] += seen * glow * air
                    skylit[on] += seen * (0.30 + 0.50 * np.clip(h / self.tall, 0, 1)) * air
                    solid[on] += seen * air
                    clear[on] *= 1 - stop
            d += gap
        return np.stack([sunlit, skylit, solid], -1).reshape(*shape, 3)


def veil(azimuth, elevation, sun, amount, seed):
    """High thin ice cloud at 8 km: long, nearly straight fibres in patches with soft, broken edges."""
    rng, n = np.random.default_rng(seed + 77), 1024

    def cells(*mix):
        return sum(w * _value_noise(rng, (n, n), c) for w, c in mix)
    soft, mid = cells((0.55, 4), (0.30, 9), (0.15, 21)), cells((0.5, 17), (0.3, 41), (0.2, 97))
    hair = cells((0.45, 61), (0.35, 127), (0.20, 255))
    far = 8000 / np.tan(np.clip(elevation, math.radians(1.5), 1.55))
    x, y = far * np.cos(azimuth), far * np.sin(azimuth)
    turn = 0.6 + seed
    a, b = x * math.cos(turn) + y * math.sin(turn), y * math.cos(turn) - x * math.sin(turn)

    def look(t, u, v, size):
        u, v = u / size * n, v / size * n
        i, j = np.floor(u), np.floor(v)
        f, g = u - i, v - j
        i, j = i.astype(np.int64) % n, j.astype(np.int64) % n
        return ((t[i, j] * (1 - g) + t[i, (j + 1) % n] * g) * (1 - f) + (t[(i + 1) % n, j] * (1 - g) + t[(i + 1) % n, (j + 1) % n] * g) * f)
    patch = look(soft, a * 0.55, b, 70000.0)
    drift = look(soft, a + 31000, b + 12000, 120000.0) - 0.5
    across = b + 5000 * drift + 0.10 * a * drift              # a weak bend: strong ones curl the fibres into painted swirls
    broad, fine = look(mid, a * 0.16, across, 52000.0), look(hair, a * 0.055, across, 26000.0)
    fluff = look(hair, a * 0.5, b + 700 * fine, 17000.0)
    dens = np.clip((patch - (0.62 - 0.34 * amount)) / 0.30, 0, 1)
    body = np.clip((broad + 0.55 * (fine - 0.5) + 0.22 * (fluff - 0.5) - 0.36) / 0.42, 0, 1) ** 1.3
    thin = 0.62 * dens * dens * (3 - 2 * dens) * body * np.clip((np.degrees(elevation) - 2.5) / 7, 0, 1)
    facing = np.cos(elevation) * (np.cos(azimuth) * sun[0] + np.sin(azimuth) * sun[1]) + np.sin(elevation) * sun[2]
    glow = 0.13 + 0.30 * np.clip(facing, 0, 1) ** 8
    return np.stack(np.broadcast_arrays(thin * glow, thin * 0.55, thin), -1).astype(np.float32)


def over(front, back):
    """Lay one light and opacity picture over another."""
    return front + back * (1 - front[..., 2:3])
