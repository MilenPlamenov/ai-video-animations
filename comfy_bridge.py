#!/usr/bin/env python3
"""Send a prepared ComfyUI workflow to a local ComfyUI server.

The bridge uses placeholders so the same workflow can be reused from scripts:
{{PROMPT}}, {{NEGATIVE}}, {{IMAGE}}, {{WIDTH}}, {{HEIGHT}}, {{FRAMES}}, {{FPS}},
{{SEED}}, and {{OUTPUT_PREFIX}}.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import time
import uuid
from pathlib import Path
from typing import Any
from urllib import error, parse, request


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Queue a ComfyUI API workflow.")
    parser.add_argument("workflow", type=Path, help="ComfyUI API-format workflow JSON.")
    parser.add_argument("-i", "--image", type=Path, help="Optional input image to upload to ComfyUI.")
    parser.add_argument("-p", "--prompt", default="cinematic subtle motion", help="Positive prompt.")
    parser.add_argument("--negative", default="", help="Negative prompt.")
    parser.add_argument("--width", type=int, default=576)
    parser.add_argument("--height", type=int, default=1024)
    parser.add_argument("--frames", type=int, default=97, help="Frame count for workflow placeholders.")
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--output-prefix", default="local-ai-video")
    parser.add_argument("--comfy-url", default="http://127.0.0.1:8188")
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/comfy"))
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Write the resolved workflow to output-dir and do not call ComfyUI.",
    )
    return parser.parse_args()


def http_json(url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = request.Request(url, data=data, headers=headers)
    with request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def upload_image(comfy_url: str, image_path: Path) -> str:
    if not image_path.exists():
        raise SystemExit(f"Image not found: {image_path}")

    boundary = f"----local-ai-video-{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
    image_bytes = image_path.read_bytes()
    parts = [
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n"
        ).encode("utf-8"),
        image_bytes,
        f"\r\n--{boundary}\r\n".encode("utf-8"),
        b'Content-Disposition: form-data; name="type"\r\n\r\ninput',
        f"\r\n--{boundary}\r\n".encode("utf-8"),
        b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue',
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = request.Request(
        comfy_url.rstrip("/") + "/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with request.urlopen(req, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))
    return result.get("name", image_path.name)


def replace_placeholders(value: Any, replacements: dict[str, Any]) -> Any:
    if isinstance(value, str):
        if value in replacements:
            return replacements[value]
        for key, replacement in replacements.items():
            value = value.replace(key, str(replacement))
        return value
    if isinstance(value, list):
        return [replace_placeholders(item, replacements) for item in value]
    if isinstance(value, dict):
        return {key: replace_placeholders(item, replacements) for key, item in value.items()}
    return value


def load_workflow(path: Path, replacements: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Workflow not found: {path}")
    workflow = json.loads(path.read_text(encoding="utf-8"))
    workflow = replace_placeholders(workflow, replacements)
    return workflow


def queue_prompt(comfy_url: str, workflow: dict[str, Any]) -> str:
    payload = {"prompt": workflow, "client_id": str(uuid.uuid4())}
    result = http_json(comfy_url.rstrip("/") + "/prompt", payload)
    if "prompt_id" not in result:
        raise SystemExit(f"ComfyUI did not return prompt_id: {result}")
    return result["prompt_id"]


def wait_for_history(
    comfy_url: str,
    prompt_id: str,
    poll_seconds: float,
    timeout: int,
) -> dict[str, Any]:
    start = time.monotonic()
    url = comfy_url.rstrip("/") + f"/history/{prompt_id}"
    while True:
        history = http_json(url)
        if prompt_id in history:
            return history[prompt_id]
        if time.monotonic() - start > timeout:
            raise SystemExit(f"Timed out waiting for ComfyUI prompt {prompt_id}")
        time.sleep(poll_seconds)


def iter_output_files(history: dict[str, Any]) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    outputs = history.get("outputs", {})
    for node_output in outputs.values():
        if not isinstance(node_output, dict):
            continue
        for value in node_output.values():
            if not isinstance(value, list):
                continue
            for item in value:
                if isinstance(item, dict) and "filename" in item:
                    files.append(
                        {
                            "filename": item["filename"],
                            "subfolder": item.get("subfolder", ""),
                            "type": item.get("type", "output"),
                        }
                    )
    return files


def download_outputs(comfy_url: str, files: list[dict[str, str]], output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for file_info in files:
        query = parse.urlencode(file_info)
        url = comfy_url.rstrip("/") + f"/view?{query}"
        destination = output_dir / Path(file_info["filename"]).name
        with request.urlopen(url, timeout=120) as response:
            destination.write_bytes(response.read())
        saved.append(destination)
    return saved


def main() -> None:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    image_name = ""
    if args.image:
        if args.dry_run:
            image_name = args.image.name
        else:
            print(f"Uploading image to ComfyUI: {args.image}")
            image_name = upload_image(args.comfy_url, args.image)

    replacements = {
        "{{PROMPT}}": args.prompt,
        "{{NEGATIVE}}": args.negative,
        "{{IMAGE}}": image_name,
        "{{WIDTH}}": args.width,
        "{{HEIGHT}}": args.height,
        "{{FRAMES}}": args.frames,
        "{{FPS}}": args.fps,
        "{{SEED}}": args.seed,
        "{{OUTPUT_PREFIX}}": args.output_prefix,
    }
    workflow = load_workflow(args.workflow, replacements)

    if args.dry_run:
        dry_run_path = args.output_dir / "resolved_workflow.json"
        dry_run_path.write_text(json.dumps(workflow, indent=2), encoding="utf-8")
        print(f"Wrote {dry_run_path}")
        return

    try:
        prompt_id = queue_prompt(args.comfy_url, workflow)
        print(f"Queued ComfyUI prompt: {prompt_id}")
        history = wait_for_history(args.comfy_url, prompt_id, args.poll_seconds, args.timeout)
        files = iter_output_files(history)
        saved = download_outputs(args.comfy_url, files, args.output_dir)
    except error.URLError as exc:
        raise SystemExit(f"Could not reach ComfyUI at {args.comfy_url}: {exc}") from exc

    if not saved:
        print("ComfyUI finished, but no downloadable outputs were found in history.")
        return
    for path in saved:
        print(f"Saved {path}")


if __name__ == "__main__":
    main()
