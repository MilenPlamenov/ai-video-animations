#!/usr/bin/env python3
"""Create a short local image-to-video clip for low-VRAM machines.

This is intentionally not a giant diffusion pipeline. It is a lightweight
CPU renderer for RTX 2050/4GB-class laptops where modern I2V models are too
large to run comfortably.
"""

from __future__ import annotations

import argparse
import math
import random
import re
from dataclasses import dataclass
from pathlib import Path

import imageio.v3 as iio
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter


CANVAS_PRESETS = {
    "vertical": (576, 1024),
    "square": (768, 768),
    "landscape": (1024, 576),
}

STYLE_PRESETS = (
    "auto",
    "cinematic",
    "sports-doc",
    "dreamy",
    "neon",
    "horror",
    "vintage",
    "clean",
)


@dataclass(frozen=True)
class RenderPlan:
    motion: str
    style: str
    subject: str
    effects: tuple[str, ...]
    contrast: float
    color: float
    brightness: float
    vignette: float
    grain: float
    sharpen: float
    letterbox: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local low-VRAM image + prompt to 3-5 second MP4."
    )
    parser.add_argument("image", type=Path, help="Input image path.")
    parser.add_argument(
        "-p",
        "--prompt",
        default="cinematic subtle camera movement",
        help="Prompt describing the desired mood/motion/effects.",
    )
    parser.add_argument("-o", "--output", type=Path, help="Output .mp4 path.")
    parser.add_argument("--seconds", type=float, default=4.0, help="Video length.")
    parser.add_argument("--fps", type=int, default=24, help="Frames per second.")
    parser.add_argument(
        "--preset",
        choices=sorted(CANVAS_PRESETS),
        default="vertical",
        help="Output aspect preset. Vertical is best for reels/shorts.",
    )
    parser.add_argument("--width", type=int, help="Override output width.")
    parser.add_argument("--height", type=int, help="Override output height.")
    parser.add_argument(
        "--motion",
        choices=["auto", "push-in", "pull-back", "pan-left", "pan-right", "orbit", "drift"],
        default="auto",
        help="Camera move. Auto reads keywords from the prompt.",
    )
    parser.add_argument(
        "--style",
        choices=STYLE_PRESETS,
        default="auto",
        help="Color/effect preset. Auto reads keywords from the prompt.",
    )
    parser.add_argument(
        "--subject",
        choices=["auto", "face", "scene", "tactical"],
        default="auto",
        help="What to keep visually important. Face mode avoids tactical circles over portraits.",
    )
    parser.add_argument(
        "--face-center",
        help="Optional face center as x,y percentages, for example 52,32.",
    )
    parser.add_argument(
        "--no-sports-overlays",
        action="store_true",
        help="Disable pitch/arrows/ball/focus overlays while keeping cinematic sports grade.",
    )
    parser.add_argument(
        "--disable-effects",
        default="",
        help="Comma-separated effects to remove, for example ball-path,bokeh,stadium-lights.",
    )
    parser.add_argument(
        "--intensity",
        type=float,
        default=1.0,
        help="Effect strength multiplier. Try 0.6 for subtle or 1.4 for dramatic.",
    )
    parser.add_argument(
        "--frames-dir",
        type=Path,
        help="Optional folder for a PNG frame sequence, useful for ComfyUI post-processing.",
    )
    parser.add_argument("--seed", type=int, default=7, help="Repeatable random seed.")
    parser.add_argument(
        "--quality",
        type=int,
        default=8,
        choices=range(1, 11),
        metavar="1-10",
        help="Encoding quality. Higher means bigger files.",
    )
    return parser.parse_args()


def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:48] or "clip"


def choose_style(prompt: str, style: str) -> str:
    if style != "auto":
        return style
    p = prompt.lower()
    if any(word in p for word in ("neon", "cyber", "sci-fi", "city night")):
        return "neon"
    if any(
        word in p
        for word in (
            "football",
            "soccer",
            "midfield",
            "striker",
            "tactical",
            "pitch",
            "stadium",
            "sports documentary",
        )
    ):
        return "sports-doc"
    if any(word in p for word in ("dream", "magic", "ethereal", "fantasy")):
        return "dreamy"
    if any(word in p for word in ("horror", "dark", "scary", "creepy")):
        return "horror"
    if any(word in p for word in ("vintage", "old film", "retro", "analog")):
        return "vintage"
    if "clean" in p:
        return "clean"
    return "cinematic"


def choose_subject(prompt: str, subject: str) -> str:
    if subject != "auto":
        return subject
    p = prompt.lower()
    if any(word in p for word in ("face", "portrait", "close-up", "close up", "headshot")):
        return "face"
    if any(word in p for word in ("tactical", "pitch", "arrow", "passing lane", "ball movement", "defense")):
        return "tactical"
    return "scene"


def parse_disabled_effects(value: str) -> set[str]:
    return {item.strip().lower() for item in value.split(",") if item.strip()}


def make_plan(
    prompt: str,
    motion: str,
    style: str,
    subject: str,
    intensity: float,
    disable_effects: set[str],
    no_sports_overlays: bool,
) -> RenderPlan:
    p = prompt.lower()
    style = choose_style(prompt, style)
    subject = choose_subject(prompt, subject)
    effects: list[str] = []

    keyword_effects = {
        "rain": ("rain", "cool"),
        "storm": ("rain", "cool", "flash"),
        "snow": ("snow", "cool"),
        "fog": ("smoke", "cool"),
        "mist": ("smoke", "cool"),
        "smoke": ("smoke",),
        "dust": ("dust", "warm"),
        "sand": ("dust", "warm"),
        "fire": ("embers", "warm"),
        "flame": ("embers", "warm"),
        "magic": ("sparkles", "glow", "bokeh"),
        "dream": ("sparkles", "glow", "bokeh"),
        "neon": ("glow", "scanlines", "bokeh"),
        "cyber": ("glow", "scanlines", "bokeh"),
        "sun": ("light-leak", "warm"),
        "sunset": ("light-leak", "warm"),
        "lens flare": ("lens-flare",),
        "flare": ("lens-flare",),
        "stadium": ("stadium-lights", "smoke", "cool"),
        "lights": ("stadium-lights",),
        "pulsing": ("stadium-lights",),
        "haze": ("smoke", "cool"),
        "football": ("pitch-lines",),
        "soccer": ("pitch-lines",),
        "pitch": ("pitch-lines",),
        "tactical": ("pitch-lines", "tactical-arrows", "passing-lanes"),
        "arrow": ("tactical-arrows",),
        "arrows": ("tactical-arrows",),
        "passing lane": ("passing-lanes",),
        "passing lanes": ("passing-lanes",),
        "forward lane": ("passing-lanes",),
        "lanes close": ("passing-lanes",),
        "lane appears": ("passing-lanes",),
        "ball movement": ("ball-path",),
        "ball": ("ball-path",),
        "midfield": ("sports-focus",),
        "playmaker": ("sports-focus", "overlay-space"),
        "striker": ("sports-focus",),
        "attackers": ("sports-focus",),
        "compact defense": ("defense-shift",),
        "defense shifts": ("defense-shift",),
        "overlay space": ("overlay-space",),
        "stat overlay": ("overlay-space",),
        "documentary": ("stadium-lights", "smoke"),
        "old film": ("grain", "flicker"),
        "vintage": ("grain", "flicker", "warm"),
    }
    for key, values in keyword_effects.items():
        if key in p:
            effects.extend(values)

    style_effects = {
        "cinematic": ("dust", "glow", "letterbox"),
        "sports-doc": ("stadium-lights", "smoke", "glow"),
        "dreamy": ("sparkles", "bokeh", "glow"),
        "neon": ("glow", "scanlines", "bokeh"),
        "horror": ("smoke", "grain", "flicker", "cool"),
        "vintage": ("grain", "flicker", "warm", "letterbox"),
        "clean": (),
    }
    effects.extend(style_effects.get(style, ()))

    if not effects:
        effects.append("grain")

    tactical_effects = {
        "pitch-lines",
        "tactical-arrows",
        "passing-lanes",
        "ball-path",
        "sports-focus",
        "defense-shift",
    }
    if subject == "face" or no_sports_overlays:
        effects = [effect for effect in effects if effect not in tactical_effects]
    elif subject == "tactical" and style == "sports-doc":
        effects.extend(("pitch-lines", "tactical-arrows", "passing-lanes"))

    if disable_effects:
        effects = [effect for effect in effects if effect not in disable_effects]

    if motion == "auto":
        if any(word in p for word in ("zoom out", "pull back", "reveal")):
            motion = "pull-back"
        elif any(word in p for word in ("side-to-side", "side to side", "glides", "glide")):
            motion = "drift"
        elif any(word in p for word in ("pan left", "camera pan left", "drift left")):
            motion = "pan-left"
        elif any(word in p for word in ("pan right", "camera pan right", "drift right")):
            motion = "pan-right"
        elif any(word in p for word in ("orbit", "rotate", "parallax")):
            motion = "orbit"
        elif any(word in p for word in ("drift", "float", "handheld")):
            motion = "drift"
        else:
            motion = "push-in"

    warm = "warm" in effects or any(word in p for word in ("sunset", "golden", "fire"))
    cool = "cool" in effects or any(word in p for word in ("night", "moon", "rain"))
    color = 1.08 + (0.08 if warm else 0.0) - (0.04 if cool else 0.0)
    brightness = 1.0 + (0.04 if warm else 0.0) - (0.07 if cool else 0.0)
    contrast = 1.12 if style in ("cinematic", "sports-doc", "neon", "horror") else 1.05
    if style == "sports-doc":
        color = 1.02 + (0.04 if warm else 0.0) - (0.04 if cool else 0.0)
        brightness -= 0.02
    if style == "dreamy":
        contrast = 1.02
        brightness += 0.05
    if style == "clean":
        contrast = 1.04
        color = 1.02
        brightness = 1.0

    return RenderPlan(
        motion=motion,
        style=style,
        subject=subject,
        effects=tuple(dict.fromkeys(effects)),
        contrast=contrast,
        color=max(0.88, color),
        brightness=max(0.86, brightness),
        vignette=(0.42 if style in ("cinematic", "sports-doc", "horror", "vintage") else 0.25) * intensity,
        grain=(0.025 if "grain" in effects else 0.010) * intensity,
        sharpen=1.12 if style in ("sports-doc",) else 1.10 if style in ("cinematic", "neon", "clean") else 1.0,
        letterbox="letterbox" in effects,
    )


def cover_resize(image: Image.Image, size: tuple[int, int], scale: float = 1.0) -> Image.Image:
    resized = resize_cover_uncropped(image, size, scale)
    target_w, target_h = size
    left = (resized.width - target_w) // 2
    top = (resized.height - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def resize_cover_uncropped(image: Image.Image, size: tuple[int, int], scale: float = 1.0) -> Image.Image:
    target_w, target_h = size
    src_w, src_h = image.size
    ratio = max(target_w / src_w, target_h / src_h) * scale
    return image.resize((math.ceil(src_w * ratio), math.ceil(src_h * ratio)), Image.Resampling.LANCZOS)


def parse_face_center(value: str | None) -> tuple[float, float] | None:
    if not value:
        return None
    try:
        x_text, y_text = value.split(",", 1)
        x = max(0.0, min(1.0, float(x_text.strip()) / 100.0))
        y = max(0.0, min(1.0, float(y_text.strip()) / 100.0))
        return x, y
    except ValueError as exc:
        raise SystemExit("--face-center must look like 52,32") from exc


def estimate_face_center(image: Image.Image) -> tuple[float, float]:
    """Very small skin-tone heuristic for portraits, no heavy CV dependency."""
    thumb = image.resize((160, max(2, round(160 * image.height / image.width))), Image.Resampling.BILINEAR)
    arr = np.asarray(thumb.convert("RGB")).astype(np.float32)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    maxc = np.maximum.reduce((r, g, b))
    minc = np.minimum.reduce((r, g, b))
    upper = np.zeros(arr.shape[:2], dtype=bool)
    upper[: int(arr.shape[0] * 0.64), :] = True
    skin = (
        (r > 70)
        & (g > 40)
        & (b > 25)
        & ((maxc - minc) > 12)
        & (r > g * 1.03)
        & (r > b * 1.18)
        & upper
    )
    ys, xs = np.nonzero(skin)
    if len(xs) < 30:
        return 0.50, 0.34
    return float(np.median(xs) / thumb.width), float(np.median(ys) / thumb.height)


def sample_camera(plan: RenderPlan, t: float) -> tuple[float, float, float, float]:
    ease = 0.5 - 0.5 * math.cos(math.pi * t)
    wobble_x = math.sin(t * math.tau * 1.2) * 0.012
    wobble_y = math.cos(t * math.tau * 0.9) * 0.010

    if plan.motion == "pull-back":
        zoom = 1.18 - 0.12 * ease
        x = wobble_x
        y = wobble_y
    elif plan.motion == "pan-left":
        zoom = 1.12
        x = 0.075 - 0.15 * ease + wobble_x
        y = wobble_y
    elif plan.motion == "pan-right":
        zoom = 1.12
        x = -0.075 + 0.15 * ease + wobble_x
        y = wobble_y
    elif plan.motion == "orbit":
        zoom = 1.12 + 0.035 * math.sin(math.pi * ease)
        x = 0.055 * math.sin(math.tau * ease) + wobble_x
        y = 0.035 * math.cos(math.tau * ease) + wobble_y
    elif plan.motion == "drift":
        zoom = 1.10 + 0.03 * math.sin(math.pi * ease)
        x = 0.025 * math.sin(math.tau * ease * 0.55) + wobble_x
        y = 0.025 * math.cos(math.tau * ease * 0.45) + wobble_y
    else:
        zoom = 1.06 + 0.14 * ease
        x = wobble_x
        y = wobble_y

    angle = 0.35 * math.sin(math.tau * t) if plan.motion == "orbit" else 0.08 * math.sin(math.tau * t)
    return zoom, x, y, angle


def transform_foreground(
    image: Image.Image,
    size: tuple[int, int],
    zoom: float,
    x_offset: float,
    y_offset: float,
    angle: float,
    anchor: tuple[float, float] | None = None,
) -> Image.Image:
    canvas_w, canvas_h = size
    base = resize_cover_uncropped(image, size, scale=zoom)
    if abs(angle) > 0.001:
        base = base.rotate(angle, resample=Image.Resampling.BICUBIC, expand=False)

    max_x = max(0, base.width - canvas_w)
    max_y = max(0, base.height - canvas_h)
    if anchor:
        anchor_x, anchor_y = anchor
        target_x = canvas_w * 0.50
        target_y = canvas_h * 0.36
        left = int(base.width * anchor_x - target_x)
        top = int(base.height * anchor_y - target_y)
    else:
        left = max_x // 2
        top = max_y // 2
    left += int(x_offset * canvas_w)
    top += int(y_offset * canvas_h)
    left = max(0, min(max_x, left))
    top = max(0, min(max_y, top))
    return base.crop((left, top, left + canvas_w, top + canvas_h))


def apply_grade(frame: Image.Image, plan: RenderPlan, t: float) -> Image.Image:
    frame = ImageEnhance.Contrast(frame).enhance(plan.contrast)
    frame = ImageEnhance.Color(frame).enhance(plan.color)
    flicker = 1.0
    if "flicker" in plan.effects:
        flicker += 0.018 * math.sin(80 * t) + 0.012 * math.sin(37 * t)
    frame = ImageEnhance.Brightness(frame).enhance(plan.brightness * flicker)
    if "cool" in plan.effects:
        frame = tint(frame, (0.92, 0.97, 1.08))
    if "warm" in plan.effects:
        frame = tint(frame, (1.08, 1.01, 0.92))
    if plan.style == "horror":
        frame = tint(frame, (0.82, 0.94, 0.90))
    if plan.style == "neon":
        frame = split_tone(frame, shadows=(0.80, 0.92, 1.14), highlights=(1.16, 0.88, 1.08))
    if plan.style == "dreamy":
        frame = split_tone(frame, shadows=(0.96, 0.94, 1.08), highlights=(1.08, 1.02, 1.04))
    if plan.style == "sports-doc":
        frame = split_tone(frame, shadows=(0.86, 0.93, 1.02), highlights=(1.04, 1.02, 0.94))
    return frame


def tint(frame: Image.Image, rgb: tuple[float, float, float]) -> Image.Image:
    arr = np.asarray(frame).astype(np.float32)
    arr *= np.array(rgb, dtype=np.float32)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def split_tone(
    frame: Image.Image,
    shadows: tuple[float, float, float],
    highlights: tuple[float, float, float],
) -> Image.Image:
    arr = np.asarray(frame).astype(np.float32)
    luma = (arr[..., 0] * 0.2126 + arr[..., 1] * 0.7152 + arr[..., 2] * 0.0722) / 255.0
    shadow_mix = np.clip(1.0 - luma[..., None] * 1.55, 0, 1)
    highlight_mix = np.clip((luma[..., None] - 0.45) * 1.4, 0, 1)
    arr *= 1.0 + shadow_mix * (np.array(shadows) - 1.0)
    arr *= 1.0 + highlight_mix * (np.array(highlights) - 1.0)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def vignette_mask(size: tuple[int, int], strength: float) -> np.ndarray:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    nx = (xx - width / 2) / (width / 2)
    ny = (yy - height / 2) / (height / 2)
    dist = np.clip(np.sqrt(nx * nx + ny * ny), 0, 1)
    mask = 1.0 - strength * (dist ** 1.8)
    return mask[..., None].astype(np.float32)


def add_vignette_and_grain(
    frame: Image.Image,
    mask: np.ndarray,
    grain_strength: float,
    rng: np.random.Generator,
) -> Image.Image:
    arr = np.asarray(frame).astype(np.float32)
    arr *= mask
    if grain_strength > 0:
        noise = rng.normal(0, 255 * grain_strength, arr.shape[:2]).astype(np.float32)
        arr += noise[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def draw_particles(
    frame: Image.Image,
    effects: tuple[str, ...],
    t: float,
    seed: int,
) -> Image.Image:
    if not any(
        e in effects
        for e in (
            "rain",
            "snow",
            "dust",
            "embers",
            "sparkles",
            "scanlines",
            "flash",
            "smoke",
            "bokeh",
            "light-leak",
            "lens-flare",
            "stadium-lights",
        )
    ):
        return frame

    overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = frame.size

    if "rain" in effects:
        for i in range(140):
            local = random.Random(seed + i * 17)
            x = (local.random() * width + t * width * 0.35) % width
            y = (local.random() * height + t * height * 2.8) % height
            length = 18 + local.random() * 26
            draw.line((x, y, x - 9, y + length), fill=(185, 210, 235, 85), width=1)

    if "snow" in effects:
        for i in range(90):
            local = random.Random(seed + i * 31)
            x = (local.random() * width + math.sin(t * math.tau + i) * 18) % width
            y = (local.random() * height + t * height * (0.25 + local.random() * 0.55)) % height
            r = 1 + local.random() * 2.3
            draw.ellipse((x - r, y - r, x + r, y + r), fill=(245, 248, 255, 105))

    if "dust" in effects or "embers" in effects or "sparkles" in effects:
        count = 70 if "sparkles" in effects else 55
        for i in range(count):
            local = random.Random(seed + i * 43)
            x = (local.random() * width + math.sin(t * 3.0 + i) * 12) % width
            y = (local.random() * height - t * height * (0.08 + local.random() * 0.16)) % height
            pulse = 0.5 + 0.5 * math.sin(t * math.tau * (1.0 + local.random() * 2.0) + i)
            r = 0.8 + local.random() * 2.2 + pulse * 0.9
            if "embers" in effects:
                color = (255, 132 + int(70 * pulse), 42, 65 + int(85 * pulse))
            elif "sparkles" in effects:
                color = (220, 235, 255, 50 + int(120 * pulse))
            else:
                color = (235, 216, 178, 34 + int(50 * pulse))
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color)

    if "smoke" in effects:
        smoke = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        smoke_draw = ImageDraw.Draw(smoke)
        for i in range(16):
            local = random.Random(seed + i * 59)
            x = (local.random() * width + math.sin(t * 1.5 + i) * 28) % width
            y = (height * (0.25 + local.random() * 0.75) - t * height * 0.12) % height
            rx = 70 + local.random() * 160
            ry = 28 + local.random() * 90
            alpha = 14 + int(16 * math.sin(t * math.tau + i) ** 2)
            smoke_draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=(210, 220, 225, alpha))
        smoke = smoke.filter(ImageFilter.GaussianBlur(radius=18))
        overlay = Image.alpha_composite(overlay, smoke)
        draw = ImageDraw.Draw(overlay)

    if "bokeh" in effects:
        for i in range(22):
            local = random.Random(seed + i * 67)
            x = (local.random() * width + math.sin(t * math.tau * 0.3 + i) * 20) % width
            y = (local.random() * height + math.cos(t * math.tau * 0.2 + i) * 16) % height
            r = 6 + local.random() * 34
            pulse = 0.5 + 0.5 * math.sin(t * math.tau * (0.5 + local.random()) + i)
            alpha = 12 + int(34 * pulse)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=(170, 210, 255, alpha))

    if "light-leak" in effects:
        leak = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        leak_draw = ImageDraw.Draw(leak)
        x = int(width * (0.05 + 0.18 * math.sin(t * math.tau * 0.5)))
        leak_draw.ellipse(
            (x - width * 0.35, -height * 0.15, x + width * 0.45, height * 0.55),
            fill=(255, 165, 80, 38),
        )
        leak = leak.filter(ImageFilter.GaussianBlur(radius=32))
        overlay = Image.alpha_composite(overlay, leak)
        draw = ImageDraw.Draw(overlay)

    if "lens-flare" in effects:
        cx = int(width * (0.18 + 0.55 * t))
        cy = int(height * 0.24 + math.sin(t * math.tau) * height * 0.05)
        draw.line((cx - 80, cy, cx + 80, cy), fill=(255, 240, 190, 85), width=2)
        draw.ellipse((cx - 18, cy - 18, cx + 18, cy + 18), fill=(255, 238, 190, 75))
        for k in range(3):
            r = 8 + k * 13
            px = cx + 80 + k * 55
            py = cy + int(math.sin(k + t * 3) * 16)
            draw.ellipse((px - r, py - r, px + r, py + r), fill=(130, 210, 255, 30))

    if "stadium-lights" in effects:
        pulse = 0.58 + 0.42 * math.sin(t * math.tau * 1.15) ** 2
        for i, x_ratio in enumerate((0.16, 0.36, 0.64, 0.84)):
            x = int(width * x_ratio)
            y = int(height * (0.08 + 0.03 * math.sin(i)))
            glow = Image.new("RGBA", frame.size, (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            radius = int(width * (0.10 + 0.035 * pulse))
            alpha = int(28 + 48 * pulse)
            glow_draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(210, 230, 255, alpha))
            glow = glow.filter(ImageFilter.GaussianBlur(radius=22))
            overlay = Image.alpha_composite(overlay, glow)
            draw = ImageDraw.Draw(overlay)
            draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(245, 250, 255, 120))

    if "scanlines" in effects:
        alpha = 20 + int(12 * math.sin(t * math.tau * 2))
        for y in range(0, height, 5):
            draw.line((0, y, width, y), fill=(110, 210, 255, alpha), width=1)

    if "flash" in effects and math.sin(t * math.tau * 1.7) > 0.965:
        draw.rectangle((0, 0, width, height), fill=(220, 235, 255, 45))

    return Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[float, float],
    end: tuple[float, float],
    fill: tuple[int, int, int, int],
    width: int,
) -> None:
    draw.line((start[0], start[1], end[0], end[1]), fill=fill, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    head = 16 + width * 2
    left = (
        end[0] - math.cos(angle - 0.55) * head,
        end[1] - math.sin(angle - 0.55) * head,
    )
    right = (
        end[0] - math.cos(angle + 0.55) * head,
        end[1] - math.sin(angle + 0.55) * head,
    )
    draw.polygon((end, left, right), fill=fill)


def draw_sports_overlays(frame: Image.Image, effects: tuple[str, ...], t: float) -> Image.Image:
    sports_effects = {
        "pitch-lines",
        "tactical-arrows",
        "passing-lanes",
        "ball-path",
        "sports-focus",
        "defense-shift",
        "overlay-space",
    }
    if not any(effect in effects for effect in sports_effects):
        return frame

    overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = frame.size
    pitch_top = int(height * 0.28)
    pitch_bottom = int(height * 0.88)
    pitch_h = pitch_bottom - pitch_top

    if "pitch-lines" in effects:
        line = (205, 235, 210, 60)
        draw.rectangle((int(width * 0.08), pitch_top, int(width * 0.92), pitch_bottom), outline=line, width=2)
        draw.line((width * 0.50, pitch_top, width * 0.50, pitch_bottom), fill=line, width=2)
        draw.ellipse(
            (width * 0.38, pitch_top + pitch_h * 0.36, width * 0.62, pitch_top + pitch_h * 0.64),
            outline=line,
            width=2,
        )
        for x_ratio in (0.24, 0.76):
            draw.rectangle(
                (
                    width * (x_ratio - 0.09),
                    pitch_top + pitch_h * 0.30,
                    width * (x_ratio + 0.09),
                    pitch_top + pitch_h * 0.70,
                ),
                outline=(205, 235, 210, 42),
                width=1,
            )

    if "sports-focus" in effects:
        focus_alpha = int(45 + 30 * math.sin(t * math.tau) ** 2)
        draw.ellipse(
            (width * 0.30, height * 0.33, width * 0.70, height * 0.63),
            outline=(255, 232, 130, focus_alpha),
            width=3,
        )

    if "tactical-arrows" in effects:
        progress = min(1.0, t * 1.35)
        starts = ((0.26, 0.56), (0.48, 0.48), (0.40, 0.66))
        ends = ((0.62, 0.46), (0.76, 0.56), (0.70, 0.70))
        for idx, (start, end) in enumerate(zip(starts, ends)):
            delay = idx * 0.12
            local = min(1.0, max(0.0, (progress - delay) / 0.58))
            sx, sy = width * start[0], height * start[1]
            ex = sx + (width * end[0] - sx) * local
            ey = sy + (height * end[1] - sy) * local
            alpha = int(130 * min(1.0, local * 1.8))
            draw_arrow(draw, (sx, sy), (ex, ey), (80, 205, 255, alpha), 4)

    if "passing-lanes" in effects:
        open_phase = math.sin(t * math.pi)
        alpha = int(110 * open_phase)
        lane_color = (255, 215, 85, alpha)
        lane_pairs = (((0.30, 0.55), (0.72, 0.44)), ((0.43, 0.62), (0.78, 0.70)))
        for start, end in lane_pairs:
            draw.line(
                (width * start[0], height * start[1], width * end[0], height * end[1]),
                fill=lane_color,
                width=5,
            )
        close_alpha = int(115 * max(0.0, t - 0.45) / 0.55)
        if close_alpha:
            for x_ratio, y_ratio in ((0.58, 0.50), (0.63, 0.66)):
                size = 18
                draw.line(
                    (width * x_ratio - size, height * y_ratio - size, width * x_ratio + size, height * y_ratio + size),
                    fill=(255, 80, 80, close_alpha),
                    width=4,
                )
                draw.line(
                    (width * x_ratio + size, height * y_ratio - size, width * x_ratio - size, height * y_ratio + size),
                    fill=(255, 80, 80, close_alpha),
                    width=4,
                )

    if "ball-path" in effects:
        path = ((0.34, 0.60), (0.48, 0.55), (0.63, 0.58))
        segment = min(1.999, t * 2.2)
        idx = min(1, int(segment))
        local = segment - idx
        sx, sy = path[idx]
        ex, ey = path[idx + 1]
        bx = width * (sx + (ex - sx) * local)
        by = height * (sy + (ey - sy) * local)
        draw.line((width * path[0][0], height * path[0][1], bx, by), fill=(245, 245, 245, 70), width=2)
        r = 7
        draw.ellipse((bx - r, by - r, bx + r, by + r), fill=(245, 245, 245, 210))
        draw.ellipse((bx - r, by - r, bx + r, by + r), outline=(20, 20, 20, 180), width=1)

    if "defense-shift" in effects:
        shift = math.sin(t * math.pi) * width * 0.045
        y = height * 0.72
        for i, x_ratio in enumerate((0.34, 0.45, 0.56, 0.67)):
            x = width * x_ratio + shift
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=(70, 145, 255, 125))
            if i:
                prev_x = width * (0.34 + (i - 1) * 0.11) + shift
                draw.line((prev_x, y, x, y), fill=(70, 145, 255, 90), width=3)

    if "overlay-space" in effects:
        panel = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        panel_draw = ImageDraw.Draw(panel)
        panel_draw.rectangle((0, 0, int(width * 0.38), height), fill=(0, 0, 0, 45))
        panel = panel.filter(ImageFilter.GaussianBlur(radius=2))
        overlay = Image.alpha_composite(overlay, panel)

    return Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")


def add_glow(frame: Image.Image, amount: float = 0.28) -> Image.Image:
    glow = frame.filter(ImageFilter.GaussianBlur(radius=10))
    return Image.blend(frame, ImageEnhance.Brightness(glow).enhance(1.25), amount)


def focus_depth_blend(frame: Image.Image, t: float, style: str) -> Image.Image:
    if style == "clean":
        return frame
    width, height = frame.size
    blurred = frame.filter(ImageFilter.GaussianBlur(radius=3 if style != "dreamy" else 7))
    yy, xx = np.mgrid[0:height, 0:width]
    cx = width * (0.50 + 0.018 * math.sin(t * math.tau))
    cy = height * (0.48 + 0.014 * math.cos(t * math.tau * 0.8))
    nx = (xx - cx) / (width * 0.42)
    ny = (yy - cy) / (height * 0.40)
    focus = np.clip(1.0 - (nx * nx + ny * ny), 0, 1) ** 0.75
    mask = Image.fromarray((focus * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(radius=18))
    return Image.composite(frame, blurred, mask)


def add_letterbox(frame: Image.Image) -> Image.Image:
    width, height = frame.size
    if height > width:
        return frame
    bar = max(8, int(height * 0.055))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((0, 0, width, bar), fill=(0, 0, 0))
    draw.rectangle((0, height - bar, width, height), fill=(0, 0, 0))
    return frame


def render(args: argparse.Namespace) -> Path:
    if not args.image.exists():
        raise SystemExit(f"Input image not found: {args.image}")

    preset_size = CANVAS_PRESETS[args.preset]
    size = (args.width or preset_size[0], args.height or preset_size[1])
    frame_count = max(2, int(args.seconds * args.fps))
    plan = make_plan(
        args.prompt,
        args.motion,
        args.style,
        args.subject,
        max(0.0, args.intensity),
        parse_disabled_effects(args.disable_effects),
        args.no_sports_overlays,
    )

    source = Image.open(args.image).convert("RGB")
    face_center = parse_face_center(args.face_center)
    if plan.subject == "face" and face_center is None:
        face_center = estimate_face_center(source)
    background = cover_resize(source, size, scale=1.2)
    background = background.filter(ImageFilter.GaussianBlur(radius=18))
    background = ImageEnhance.Brightness(background).enhance(0.62)
    vignette = vignette_mask(size, plan.vignette)
    rng = np.random.default_rng(args.seed)

    output = args.output
    if output is None:
        out_dir = Path("outputs")
        out_dir.mkdir(exist_ok=True)
        output = out_dir / f"{args.image.stem}-{slugify(args.prompt)}.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    if args.frames_dir:
        args.frames_dir.mkdir(parents=True, exist_ok=True)

    frames = []
    for index in range(frame_count):
        t = index / max(1, frame_count - 1)
        zoom, x, y, angle = sample_camera(plan, t)
        foreground = transform_foreground(source, size, zoom, x, y, angle, face_center)
        frame = Image.blend(background, foreground, 0.92)
        frame = apply_grade(frame, plan, t)
        if "glow" in plan.effects:
            frame = add_glow(frame)
        frame = focus_depth_blend(frame, t, plan.style)
        frame = draw_particles(frame, plan.effects, t, args.seed)
        frame = draw_sports_overlays(frame, plan.effects, t)
        frame = add_vignette_and_grain(frame, vignette, plan.grain, rng)
        if plan.sharpen != 1.0:
            frame = ImageEnhance.Sharpness(frame).enhance(plan.sharpen)
        if plan.letterbox:
            frame = add_letterbox(frame)
        if args.frames_dir:
            frame.save(args.frames_dir / f"frame_{index:05d}.png")
        frames.append(np.asarray(frame))

    iio.imwrite(
        output,
        frames,
        fps=args.fps,
        codec="libx264",
        quality=args.quality,
        macro_block_size=8,
    )
    print(f"Saved {output}")
    if args.frames_dir:
        print(f"Saved frames to {args.frames_dir}")
    print(
        f"Plan: style={plan.style}, subject={plan.subject}, "
        f"motion={plan.motion}, effects={', '.join(plan.effects)}"
    )
    if face_center:
        print(f"Face center: {face_center[0] * 100:.1f},{face_center[1] * 100:.1f}")
    return output


def main() -> None:
    args = parse_args()
    render(args)


if __name__ == "__main__":
    main()
