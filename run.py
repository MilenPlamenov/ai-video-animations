#!/usr/bin/env python3
"""Friendly launcher for the local image-to-video renderer."""

from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
DEFAULT_PROMPT = "Slow cinematic push-in, subtle motion, realistic documentary mood, no text"


@dataclass(frozen=True)
class Preset:
    key: str
    title: str
    description: str
    prompt: str
    style: str = "sports-doc"
    subject: str = "auto"
    seconds: float = 4.0
    quality: int = 9
    intensity: float = 1.0
    extra_args: tuple[str, ...] = ()


PRESETS = [
    Preset(
        key="custom",
        title="Custom Prompt",
        description="Free prompt mode. No recipe lock; paste any prompt you want.",
        prompt=DEFAULT_PROMPT,
        style="auto",
        subject="auto",
        seconds=4,
        quality=9,
    ),
    Preset(
        key="face",
        title="Face Portrait",
        description="Close-up player shot. Keeps the face framed and removes tactical circles.",
        prompt=(
            "Slow push-in toward the playmaker face, subtle background light movement, "
            "slight camera shake, emotional tension, stat overlay space left clean for editing, "
            "realistic documentary motion"
        ),
        subject="face",
        seconds=4,
    ),
    Preset(
        key="midfield",
        title="Midfield Trio",
        description="Tense documentary push-in with haze and stadium light pulses.",
        prompt=(
            "Slow camera push-in toward the midfield trio, slight fog movement, stadium lights "
            "pulsing softly, players standing tense and serious, mysterious documentary motion, no text"
        ),
        subject="scene",
        seconds=4,
    ),
    Preset(
        key="drift",
        title="Side Drift",
        description="Slow side-to-side documentary camera movement.",
        prompt=(
            "Slow side-to-side camera drift across the midfield unit, subtle stadium haze, "
            "dramatic lights glowing above, players remain still with serious expressions, "
            "premium sports documentary motion"
        ),
        subject="scene",
        seconds=4,
    ),
    Preset(
        key="tactical",
        title="Tactical Pitch",
        description="Pitch lines, animated arrows, passing lanes that close and fade.",
        prompt=(
            "Camera glides slowly over the tactical pitch, passing arrows animate sideways, "
            "forward lanes close and fade, isolated attackers remain ahead, subtle zoom-in, "
            "modern football analysis motion"
        ),
        subject="tactical",
        seconds=5,
    ),
    Preset(
        key="ball",
        title="Ball Movement",
        description="Midfield pan with a moving ball path and closing forward lane.",
        prompt=(
            "Smooth midfield camera pan, ball movement between two midfielders, forward passing "
            "lane appears then closes, isolated striker waits ahead, subtle tactical overlay motion, "
            "cinematic sports movement"
        ),
        subject="tactical",
        seconds=5,
    ),
    Preset(
        key="ending",
        title="Emotional Ending",
        description="Slow pull-back with smoke, fading lights, and darker ending mood.",
        prompt=(
            "Slow cinematic pull-back from the midfield silhouettes, stadium lights fading, "
            "subtle smoke drifting, emotional ending atmosphere, dark vignette, realistic football "
            "documentary motion"
        ),
        subject="scene",
        seconds=4,
        intensity=1.15,
    ),
    Preset(
        key="clean",
        title="Clean Motion",
        description="No sports overlays. Good when the image already has graphics/text space.",
        prompt="Slow cinematic push-in, subtle stadium haze, realistic sports documentary motion, no text",
        subject="scene",
        seconds=4,
        extra_args=("--no-sports-overlays",),
    ),
]

PRESET_KEYS = {preset.key for preset in PRESETS}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Easy launcher. Put images in input/, then run ./run.py.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  ./run.py\n"
            "  ./run.py bruno --prompt \"your own prompt\"\n"
            "  ./run.py bruno --prompt-file prompts/scene-01.txt\n"
            "  ./run.py bruno face\n"
            "  ./run.py image tactical --seconds 5\n"
            "  ./run.py --list-presets\n"
        ),
    )
    parser.add_argument("image", nargs="?", help="Image name from input/ or full path.")
    parser.add_argument("preset", nargs="?", help="Optional preset key, for example face or tactical.")
    parser.add_argument("-p", "--prompt", help="Any prompt you want. This is the main free mode.")
    parser.add_argument("--prompt-file", type=Path, help="Read the prompt from a text file.")
    parser.add_argument("--seconds", type=float, help="Video length.")
    parser.add_argument("--quality", type=int, choices=range(1, 11), metavar="1-10")
    parser.add_argument("--style", choices=["auto", "cinematic", "sports-doc", "dreamy", "neon", "horror", "vintage", "clean"])
    parser.add_argument("--subject", choices=["auto", "face", "scene", "tactical"])
    parser.add_argument("--intensity", type=float)
    parser.add_argument("--face-center", help="Face center as x,y percentages, for example 52,30.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--explain", action="store_true", help="Explain the chosen settings before running.")
    parser.add_argument("--dry-run", action="store_true", help="Print the ai_video.py command without running it.")
    parser.add_argument("--list-presets", action="store_true")
    return parser.parse_args()


def project_root() -> Path:
    return Path(__file__).resolve().parent


def input_images(root: Path) -> list[Path]:
    input_dir = root / "input"
    input_dir.mkdir(exist_ok=True)
    return sorted(path for path in input_dir.iterdir() if path.suffix.lower() in IMAGE_EXTENSIONS)


def find_image(root: Path, value: str | None) -> Path:
    images = input_images(root)
    if value:
        candidate = Path(value)
        if candidate.exists():
            return candidate
        input_candidate = root / "input" / value
        if input_candidate.exists():
            return input_candidate
        matches = [
            image
            for image in images
            if image.stem.lower() == value.lower() or image.name.lower() == value.lower()
        ]
        if matches:
            return matches[0]
        raise SystemExit(f"Image not found: {value}. Put it in {root / 'input'}")

    if not images:
        raise SystemExit(f"No images found. Put .png/.jpg files in {root / 'input'}")
    print("\nImages in input/:")
    for index, image in enumerate(images, start=1):
        print(f"  {index}. {image.name}")
    choice = ask_number("Choose image", 1, len(images), default=1)
    return images[choice - 1]


def find_preset(value: str | None, has_free_prompt: bool = False) -> Preset:
    if not value:
        return PRESETS[0]
    if value:
        value = value.lower()
        for preset in PRESETS:
            if preset.key == value:
                return preset
        keys = ", ".join(preset.key for preset in PRESETS)
        if has_free_prompt:
            print(f"Note: '{value}' is not a preset, using free prompt mode. Available presets: {keys}")
            return PRESETS[0]
        raise SystemExit(f"Unknown preset '{value}'. Available: {keys}")
    return PRESETS[0]


def choose_preset_interactively() -> Preset:
    print("\nMode:")
    for index, preset in enumerate(PRESETS, start=1):
        print(f"  {index}. {preset.title} ({preset.key})")
        print(f"     {preset.description}")
    choice = ask_number("Choose mode", 1, len(PRESETS), default=1)
    return PRESETS[choice - 1]


def ask_number(label: str, minimum: int, maximum: int, default: int) -> int:
    while True:
        raw = input(f"{label} [{default}]: ").strip()
        if not raw:
            return default
        try:
            value = int(raw)
        except ValueError:
            print("Please enter a number.")
            continue
        if minimum <= value <= maximum:
            return value
        print(f"Please enter a number from {minimum} to {maximum}.")


def ask_float(label: str, default: float, minimum: float = 0.1, maximum: float = 30.0) -> float:
    while True:
        raw = input(f"{label} [{default:g}]: ").strip()
        if not raw:
            return default
        try:
            value = float(raw)
        except ValueError:
            print("Please enter a number.")
            continue
        if minimum <= value <= maximum:
            return value
        print(f"Please enter a number from {minimum:g} to {maximum:g}.")


def ask_text(label: str, default: str) -> str:
    raw = input(f"{label} [Enter = default]: ").strip()
    return raw or default


def read_prompt(args: argparse.Namespace) -> str | None:
    if args.prompt_file:
        if not args.prompt_file.exists():
            raise SystemExit(f"Prompt file not found: {args.prompt_file}")
        return args.prompt_file.read_text(encoding="utf-8").strip()
    return args.prompt


def interactive_values(args: argparse.Namespace, preset: Preset) -> dict[str, object]:
    free_prompt = read_prompt(args)
    if args.image and (args.preset or free_prompt):
        return {"prompt": free_prompt} if free_prompt else {}

    if not args.preset and not free_prompt:
        preset = choose_preset_interactively()

    if free_prompt:
        return {"prompt": free_prompt}

    if args.image and args.preset:
        return {}

    print("\nSettings:")
    print("  seconds  = video length, normally 3-5 for Shorts")
    print("  quality  = 1-10 export quality, use 9 for final")
    print("  style    = color/effect mood, sports-doc is for football documentary")
    print("  subject  = face keeps portraits clean, tactical enables arrows/lanes")
    prompt = ask_text("Prompt", preset.prompt)
    seconds = ask_float("Seconds", args.seconds if args.seconds is not None else preset.seconds)
    quality = ask_number("Quality", 1, 10, args.quality if args.quality is not None else preset.quality)
    return {"prompt": prompt, "seconds": seconds, "quality": quality, "preset": preset}


def build_command(root: Path, image: Path, preset: Preset, args: argparse.Namespace, values: dict[str, object]) -> list[str]:
    prompt = str(values.get("prompt") or read_prompt(args) or preset.prompt)
    seconds = values.get("seconds") or args.seconds or preset.seconds
    quality = values.get("quality") or args.quality or preset.quality
    style = args.style or preset.style
    subject = args.subject or preset.subject
    intensity = args.intensity if args.intensity is not None else preset.intensity

    command = [
        str(root / ".venv" / "bin" / "python"),
        str(root / "ai_video.py"),
        str(image),
        "--prompt",
        prompt,
        "--style",
        style,
        "--subject",
        subject,
        "--seconds",
        str(seconds),
        "--quality",
        str(quality),
        "--intensity",
        str(intensity),
    ]
    command.extend(preset.extra_args)
    if args.face_center:
        command.extend(["--face-center", args.face_center])
    if args.output:
        command.extend(["--output", str(args.output)])
    return command


def explain_settings(image: Path, preset: Preset, args: argparse.Namespace, values: dict[str, object]) -> None:
    prompt = str(values.get("prompt") or read_prompt(args) or preset.prompt)
    style = args.style or preset.style
    subject = args.subject or preset.subject
    seconds = values.get("seconds") or args.seconds or preset.seconds
    quality = values.get("quality") or args.quality or preset.quality
    print("\nWhat these settings mean:")
    print(f"  image    = {image.name}")
    print(f"  mode     = {preset.key} ({preset.description})")
    print(f"  prompt   = {prompt}")
    print(f"  style    = {style}: auto lets the renderer infer the look; sports-doc is football documentary")
    print(f"  subject  = {subject}: auto infers it; face protects faces; tactical enables arrows/lanes")
    print(f"  seconds  = {seconds}: clip length")
    print(f"  quality  = {quality}: export quality, 9 is good for final Shorts")


def list_presets() -> None:
    for preset in PRESETS:
        print(f"{preset.key}: {preset.title}")
        print(f"  {preset.description}")
        print(f"  subject={preset.subject}, seconds={preset.seconds}, quality={preset.quality}")


def main() -> None:
    args = parse_args()
    if args.list_presets:
        list_presets()
        return

    root = project_root()
    if args.preset and args.preset.lower() not in PRESET_KEYS and not args.prompt and not args.prompt_file:
        args.prompt = args.preset
        args.preset = None
    image = find_image(root, args.image)
    preset = find_preset(args.preset, bool(args.prompt or args.prompt_file))
    values = interactive_values(args, preset)
    if "preset" in values:
        preset = values["preset"]
    command = build_command(root, image, preset, args, values)

    if args.explain:
        explain_settings(image, preset, args, values)

    print("\nRunning:")
    print(" ".join(f'"{part}"' if " " in part else part for part in command))
    if args.dry_run:
        return
    subprocess.run(command, cwd=root, check=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelled.")
