# Local AI Video Lite

Local image-to-video helper for low-VRAM laptops such as RTX 2050 with 4GB
dedicated VRAM. It creates short 3-5 second MP4 clips from a still image and a
prompt using procedural camera motion, color grading, particles, depth-like
focus, glow, grain, rain/snow/embers/smoke/bokeh/light leaks, football tactical
overlays, stadium lights, and vertical reel-friendly output.

This is not Wan/LTX/Hunyuan diffusion inference. Those models are usually too
large for 4GB VRAM. This tool is the practical local/free path for fast clips on
your current hardware, with no credits and no cloud calls.

## Setup

```bash
cd /home/milen/projects/local-ai-video
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
```

## Usage

Easy mode:

```bash
./run.py
```

It shows the images from `input/`, starts in free prompt mode, explains the main
settings, then runs the video renderer. Presets are optional shortcuts, not a
limit.

Free prompt examples:

```bash
./run.py bruno --prompt "Slow push-in toward the player's face, stadium lights pulsing, subtle smoke, emotional sports documentary motion"
./run.py bruno "Slow cinematic pull-back, dark vignette, stadium lights fading, emotional ending"
./run.py image --prompt-file prompts/scene-01.txt
./run.py bruno --prompt-file prompts/scene-01.txt --explain
```

Optional presets:

```bash
./run.py bruno face
./run.py image midfield
./run.py image tactical --seconds 5
./run.py --list-presets
```

Put source images in `input/`. Finished videos go to `outputs/`.

Main settings:

- `preset`: optional ready-made motion recipe, for example `face`, `midfield`, `tactical`
- `prompt`: what mood/motion/effects you want
- `seconds`: video length, usually 3-5 for Shorts
- `quality`: export quality from 1-10, use 9 for final renders
- `style`: color/effect look, `sports-doc` is best for football Shorts
- `subject`: `face` protects portraits, `tactical` enables arrows/lanes, `scene` is general motion
- `face-center`: optional manual face position as percentages, like `52,30`
- `prompt-file`: read a long prompt from a `.txt` file instead of typing it in terminal
- `explain`: show what the launcher will pass to the renderer and what the settings mean

Advanced direct mode:

```bash
./.venv/bin/python ai_video.py /path/to/photo.jpg \
  --prompt "cinematic rain, slow push in, neon glow" \
  --seconds 4 \
  --preset vertical
```

Output goes to `outputs/`.

For a stronger look:

```bash
./.venv/bin/python ai_video.py /path/to/photo.jpg \
  --prompt "cinematic storm rain, lens flare, slow push in" \
  --style cinematic \
  --intensity 1.25 \
  --seconds 5 \
  --fps 24 \
  --quality 9
```

Export PNG frames for ComfyUI post-processing:

```bash
./.venv/bin/python ai_video.py /path/to/photo.jpg \
  --prompt "dream magic sparkles, gentle drift" \
  --frames-dir outputs/frames-dream \
  --seconds 4
```

## Prompt Cues

The prompt controls the render plan:

- Motion: `push in`, `pull back`, `pan left`, `pan right`, `orbit`, `parallax`, `drift`
- Weather: `rain`, `storm`, `snow`, `fog`, `mist`, `smoke`
- Sports: `football`, `midfield`, `tactical`, `pitch`, `passing lane`, `arrows`, `ball movement`, `striker`, `defense shifts`, `stadium lights`, `stat overlay`
- Atmosphere: `dust`, `sand`, `magic`, `dream`, `sparkles`, `embers`
- Light: `neon`, `lens flare`, `sunset`, `light leak`
- Look: `cinematic`, `sports-doc`, `dreamy`, `neon`, `horror`, `vintage`, `clean`, `old film`, `warm`, `night`

Examples:

```bash
./.venv/bin/python ai_video.py image.jpg -p "cinematic golden dust, slow orbit" --seconds 5
./.venv/bin/python ai_video.py image.jpg -p "storm rain, dramatic push in" --seconds 4
./.venv/bin/python ai_video.py image.jpg -p "dream magic sparkles, gentle pull back" --seconds 3
```

## YouTube Shorts Football Prompts

Use `--style sports-doc` for your football documentary shorts. It adds subtle
stadium light pulses, haze, tactical overlays, passing lanes, ball paths, and a
premium documentary grade.

```bash
./.venv/bin/python ai_video.py image.jpg \
  -p "Slow camera push-in toward the midfield trio, slight fog movement, stadium lights pulsing softly, players standing tense and serious, mysterious documentary motion, no text" \
  --style sports-doc --seconds 4 --quality 9
```

```bash
./.venv/bin/python ai_video.py image.jpg \
  -p "Slow side-to-side camera drift across the midfield unit, subtle stadium haze, dramatic lights glowing above, players remain still with serious expressions, premium sports documentary motion" \
  --style sports-doc --seconds 4 --quality 9
```

```bash
./.venv/bin/python ai_video.py image.jpg \
  -p "Camera glides slowly over the tactical pitch, passing arrows animate sideways, forward lanes close and fade, isolated attackers remain ahead, subtle zoom-in, modern football analysis motion" \
  --style sports-doc --seconds 5 --quality 9
```

```bash
./.venv/bin/python ai_video.py image.jpg \
  -p "Smooth midfield camera pan, ball movement between two midfielders, forward passing lane appears then closes, isolated striker waits ahead, subtle tactical overlay motion, cinematic sports movement" \
  --style sports-doc --seconds 5 --quality 9
```

For prompts that mention `stat overlay space`, the renderer darkens the left
side lightly so you can add stats/text later in CapCut, Premiere, DaVinci, etc.

## Face/Portrait Shots

For close-ups like `input/bruno.png`, use `--subject face`. This keeps the face
near the upper third and disables tactical circles/ball overlays over the face.

```bash
./.venv/bin/python ai_video.py input/bruno.png \
  -p "Slow push-in toward the playmaker face, subtle background light movement, slight camera shake, emotional tension, stat overlay space left clean for editing, realistic documentary motion" \
  --style sports-doc \
  --subject face \
  --seconds 4 \
  --quality 9
```

If the face framing is off, set the face center manually as percentages:

```bash
./.venv/bin/python ai_video.py input/bruno.png \
  -p "Slow push-in toward the playmaker face, subtle stadium haze, emotional football documentary motion" \
  --style sports-doc \
  --subject face \
  --face-center 52,30
```

To remove all sports overlays but keep the documentary grade:

```bash
./.venv/bin/python ai_video.py input/bruno.png \
  -p "Slow push-in toward the playmaker face, stadium lights, subtle smoke, emotional tension" \
  --style sports-doc \
  --no-sports-overlays
```

## ComfyUI Bridge

There is also a generic ComfyUI API bridge:

```bash
./.venv/bin/python comfy_bridge.py workflows/my-i2v-api-workflow.json \
  --image /path/to/photo.jpg \
  --prompt "cinematic slow push in, warm sunset, subtle motion" \
  --width 576 \
  --height 1024 \
  --frames 97 \
  --fps 24
```

It works with ComfyUI running at `http://127.0.0.1:8188`. Export your workflow
from ComfyUI as API JSON, then use placeholders like `{{PROMPT}}`, `{{IMAGE}}`,
`{{WIDTH}}`, `{{HEIGHT}}`, `{{FRAMES}}`, `{{FPS}}`, `{{SEED}}`, and
`{{OUTPUT_PREFIX}}`. See `workflows/README.md`.

On RTX 2050 4GB, the best Comfy use is usually post-processing: upscale,
interpolate, sharpen, or process the `--frames-dir` PNG sequence. Full local
Wan/LTX image-to-video may still be too heavy.

## RTX 2050 Reality Check

Your RTX 2050 has 4GB dedicated VRAM. Shared GPU memory shown by Windows is not
the same as real CUDA VRAM for video diffusion. Modern local image-to-video
models generally want much more:

- LTX-2.3 ComfyUI workflows: around 32GB+ VRAM recommended.
- HunyuanVideo 1.5: minimum around 14GB VRAM with offloading.
- Wan workflows: some FP8/GGUF community paths can attempt low VRAM, but 4GB is
  still tight and slow.

If you later upgrade to 12-16GB+ VRAM, the next step is ComfyUI with Wan or LTX.
