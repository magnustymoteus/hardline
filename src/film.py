"""ASCII motion rig with a signal display for empty portrait slots."""

from functools import lru_cache
from math import sin, tau
from pathlib import Path

INK = " .:;-~=+*ox%#M@"


def signal(index, width, height, breath, pose):
    """Light a stationary bank of bars so transitions stay inside its mask."""

    def cell(x, y):
        u = (x + 0.5) / width
        v = abs((y + 0.5) / height - 0.5) * 2
        if x % 3 == 0 or v > 0.92 - 0.65 * abs(2 * u - 1):
            return " ", 0
        wave = sin(tau * (u * (2 + index * 0.5) + breath / 7 + pose / 5))
        level = round(1 + 13 * max(0, 0.62 + 0.34 * wave - v + pose * 0.05))
        level = min(14, level)
        return INK[level], level

    return tuple(tuple(cell(x, y) for x in range(width)) for y in range(height))


@lru_cache(maxsize=30)
def has_grid(index, small):
    width = 48 if small == "medium" else 32 if small else 80
    return (Path(__file__).with_name("stills") / f"{index}-{width}.txt").is_file()


@lru_cache(maxsize=30)
def still(index, small):
    width, height = (48, 26) if small == "medium" else (32, 17) if small else (80, 44)
    if not has_grid(index, small):
        return signal(index, width, height, 0, 0)
    path = Path(__file__).with_name("stills") / f"{index}-{width}.txt"
    rows = [line.ljust(width) for line in path.read_text(encoding="ascii").splitlines()]
    if len(rows) != height or any(len(row) != width for row in rows):
        raise ValueError(f"Unexpected dimensions in {path.name}")
    return tuple(tuple((k, INK.index(k)) for k in row) for row in rows)


# Mouth center, radius, lip slope and lens centers in the 80-column layout.
LANDMARKS = (
    (40, 26, 8, 0, (30, 16), (51, 16)),
    (41, 28, 7, 0.10, (34, 18), (53, 19)),
    (34, 30, 7, 0.06, (22, 20), (41, 19)),
    (39, 27, 8, 0.03, (29, 17), (48, 17)),
    (37, 23, 7, -0.02, (28, 12), (47, 11)),
    (40, 27, 7, -0.02, (30, 17), (48, 17)),
)


def portrait(a, small, now):
    index = a["style"] % len(LANDMARKS)
    offset = sum(map(ord, a["key"]))
    phase = (now / (4.8 + index * 0.35) + offset * 0.217) % 1
    breath = round(3 * (1 - sin(tau * phase)))
    pose = 0
    if a["until"] > now:
        # Pace the mouth to the text reveal, closing briefly at punctuation.
        elapsed = max(0, now - a["at"])
        tick = int(elapsed * 10)
        excerpt = a["msg"][int(elapsed * 53) : int(elapsed * 53) + 5]
        if not any(ch in ".,!?\n" for ch in excerpt):
            pose = (1, 3, 2, 0, 4, 2, 1, 0, 2, 3, 1)[tick % 11]
    return pose_grid(index, small, breath, pose)


@lru_cache(maxsize=210)
def pose_grid(index, small, breath, pose):
    grid = still(index, small)
    if not has_grid(index, small):
        return signal(index, len(grid[0]), len(grid), breath, pose)
    cx, cy, radius, slope, left, right = LANDMARKS[index]
    sx, sy = 80 / len(grid[0]), 44 / len(grid)
    aperture = (0, 0.52, 0.98, 1.53, 1.35)[pose]
    width = radius * (1, 0.77, 0.87, 0.94, 0.5)[pose]
    mouth_row = int((cy + 0.5) / sy)

    def cell(j, i):
        k, v = grid[i][j]
        if not v:
            return k, v
        x, y = (j + 0.5) * sx - 0.5, (i + 0.5) * sy - 0.5
        # Inhale raises the lapels while the neck remains anchored.
        lift = max(0, min(1, (y - 33) / 6)) * breath / (7 * sy)
        if lift and i + 1 < len(grid):
            v += (grid[i + 1][j][1] - v) * lift
        for lx, ly in (left, right):
            if abs(y - ly) < 2.7 and abs(x - lx) < 8:
                v += max(0, 3 - abs(x - lx + 4 - breath * 1.35 - 0.65 * (y - ly)))
        if pose:
            dx = x - cx
            dy = 0 if small and i == mouth_row else y - cy - slope * dx
            arc = max(0, 1 - (dx / width) ** 2)
            if arc and -0.24 <= dy <= aperture * arc:
                if small or dy < aperture * arc - 0.18:
                    return ("." if pose == 1 else " ", 1 if pose == 1 else 0)
                v = 2
            elif 0 < dy < 7 and abs(dx) < radius * 1.45:
                drop = (
                    min(1, aperture / sy)
                    * (1 - dy / 7)
                    * (1 - (dx / (radius * 1.45)) ** 2)
                )
                v += (grid[i - 1][j][1] - v) * drop
                if arc and dy < aperture * arc + 1:
                    v += 2
        level = max(1, min(14, round(v)))
        return INK[level], level

    return tuple(
        tuple(cell(j, i) for j in range(len(row))) for i, row in enumerate(grid)
    )
