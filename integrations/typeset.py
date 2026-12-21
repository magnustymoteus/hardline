"""Typeset the three stills as plain ASCII text in all three terminal sizes."""

from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1] / "src/stills"
INK = " .:;-~=+*ox%#M@"
# Subject silhouettes in the original image coordinates, excluding the background.
FRAMES = [
    (
        "portrait.jpg",
        (10, 0, 466, 501),
        [
            (13, 442),
            (119, 404),
            (142, 371),
            (129, 277),
            (104, 254),
            (97, 193),
            (105, 180),
            (106, 108),
            (129, 55),
            (161, 15),
            (201, 0),
            (300, 0),
            (348, 31),
            (379, 105),
            (379, 177),
            (392, 188),
            (382, 248),
            (350, 278),
            (330, 349),
            (362, 400),
            (466, 448),
            (466, 505),
            (10, 505),
        ],
    ),
    (
        "rooftop.png",
        (145, 49, 551, 496),
        [
            (142, 431),
            (226, 370),
            (247, 358),
            (251, 319),
            (235, 268),
            (235, 226),
            (241, 196),
            (256, 133),
            (280, 99),
            (311, 80),
            (361, 74),
            (408, 90),
            (440, 123),
            (466, 174),
            (468, 222),
            (448, 301),
            (424, 363),
            (432, 394),
            (483, 419),
            (521, 480),
            (530, 500),
            (145, 500),
        ],
    ),
    (
        "rooftop.png",
        (763, 45, 1183, 507),
        [
            (822, 508),
            (888, 493),
            (934, 468),
            (949, 450),
            (951, 436),
            (926, 433),
            (912, 423),
            (901, 404),
            (892, 381),
            (886, 352),
            (875, 312),
            (879, 285),
            (858, 283),
            (848, 260),
            (847, 244),
            (852, 237),
            (870, 232),
            (882, 161),
            (901, 105),
            (930, 82),
            (976, 75),
            (1048, 90),
            (1102, 112),
            (1132, 161),
            (1140, 218),
            (1124, 295),
            (1088, 342),
            (1104, 396),
            (1180, 448),
            (1183, 509),
            (763, 509),
        ],
    ),
]


FRAMES.extend(
    [
        (
            "reloaded.jpg",
            (0, 0, 380, 419),
            [
                (0, 363),
                (74, 326),
                (96, 307),
                (89, 218),
                (73, 206),
                (70, 166),
                (80, 161),
                (73, 100),
                (95, 53),
                (135, 15),
                (180, 1),
                (234, 6),
                (275, 28),
                (304, 75),
                (305, 164),
                (312, 174),
                (302, 213),
                (285, 232),
                (263, 286),
                (270, 331),
                (297, 366),
                (380, 400),
                (380, 419),
                (0, 419),
            ],
        ),
        (
            "reloaded.jpg",
            (558, 0, 966, 450),
            [
                (558, 370),
                (677, 319),
                (689, 287),
                (684, 233),
                (673, 206),
                (658, 193),
                (644, 151),
                (642, 123),
                (654, 124),
                (641, 43),
                (652, 0),
                (899, 0),
                (906, 111),
                (915, 112),
                (910, 166),
                (883, 193),
                (874, 285),
                (927, 329),
                (966, 343),
                (966, 450),
                (558, 450),
            ],
        ),
        (
            "reloaded.jpg",
            (1233, 0, 1613, 419),
            [
                (1233, 420),
                (1365, 350),
                (1379, 315),
                (1364, 258),
                (1350, 222),
                (1330, 205),
                (1328, 170),
                (1336, 164),
                (1330, 106),
                (1343, 46),
                (1374, 7),
                (1479, 0),
                (1539, 40),
                (1567, 87),
                (1565, 150),
                (1578, 162),
                (1560, 216),
                (1545, 245),
                (1557, 305),
                (1599, 326),
                (1599, 419),
            ],
        ),
    ]
)


def typeset(i, w, h):
    name, (x0, y0, x1, y1), outline = FRAMES[i]
    with Image.open(ROOT / name) as src:
        im = src.convert("RGB")
    mask = Image.new("1", im.size)
    ImageDraw.Draw(mask).polygon(outline, fill=1)

    def lum(x, y):
        if x >= im.width or not mask.getpixel((x, y)):
            return 0
        r, g, b = im.getpixel((x, y))
        v = 0.43 * r + 0.48 * g + 0.09 * b
        if 3 <= i <= 5 and v > 5:
            return 255 * (v / 255) ** 0.65
        return v

    def cell(col, row):
        v = (
            sum(
                lum(
                    int(x0 + (col + (j + 0.5) / 4) * (x1 - x0) / w),
                    int(y0 + (row + (k + 0.5) / 6) * (y1 - y0) / h),
                )
                for j in range(4)
                for k in range(6)
            )
            / 24
        )
        return v

    grid = [[cell(x, y) for x in range(w)] for y in range(h)]
    vals = sorted(v for row in grid for v in row if v > 5)
    lo, hi = vals[len(vals) // 12], vals[int(len(vals) * 0.96)]

    def glyph(x, y):
        v = grid[y][x]
        if i == 2:
            # Retain the dark outer lens rim against the transparent terminal.
            u, t = (x + 0.5) * 80 / w, (y + 0.5) * 44 / h
            if (
                16 <= u < 30
                and 18 <= t < 23
                and abs(((u - 23) / 7) ** 2 + ((t - 20.5) / 2.5) ** 2 - 1) < 0.35
            ):
                return ":"
        if v < 6:
            return " "
        local = [
            k
            for row in grid[max(0, y - 2) : y + 3]
            for k in row[max(0, x - 4) : x + 5]
            if k > 5
        ]
        contrast = v + 0.55 * (v - sum(local) / len(local))
        return INK[round(14 * min(1, max(0, (contrast - lo) / (hi - lo))) ** 0.78)]

    return (
        "\n".join("".join(glyph(x, y) for x in range(w)).rstrip() for y in range(h))
        + "\n"
    )


if __name__ == "__main__":
    if not any((ROOT / frame[0]).exists() for frame in FRAMES):
        raise SystemExit(
            f"Place portrait.jpg, rooftop.png or reloaded.jpg under {ROOT} first."
        )
    for i in range(len(FRAMES)):
        if not (ROOT / FRAMES[i][0]).exists():
            continue
        for w, h in ((80, 44), (48, 26), (32, 17)):
            (ROOT / f"{i}-{w}.txt").write_text(typeset(i, w, h))
