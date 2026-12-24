import re


def composite(css, background):
    # Chrome computed colors use decimal RGB channels or normalized sRGB.
    match = re.fullmatch(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)", css)
    scale = 255
    if not match:
        match = re.fullmatch(r"color\(srgb ([\d.]+) ([\d.]+) ([\d.]+)(?: / ([\d.]+))?\)", css)
        scale = 1
    assert match, f"지원하지 않는 계산 색상: {css}"
    alpha = float(match[4] or 1)
    return [
        float(match[i]) / scale * alpha + under * (1 - alpha)
        for i, under in enumerate(background, 1)
    ]


def luminance(rgb):
    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(weight * linear(c) for weight, c in zip((0.2126, 0.7152, 0.0722), rgb, strict=True))


def minimum_contrast(colors):
    assert colors, "대비 검사 대상 티켓 요소가 없습니다."
    ratios = []
    for foreground, *layers in colors:
        background = [1, 1, 1]
        for layer in reversed(layers):
            background = composite(layer, background)
        a, b = luminance(background), luminance(composite(foreground, background))
        ratios.append((max(a, b) + 0.05) / (min(a, b) + 0.05))
    return min(ratios)
