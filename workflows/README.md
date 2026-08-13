# ComfyUI Workflow Bridge

`comfy_bridge.py` can run any ComfyUI workflow that was exported in API format.

In ComfyUI:

1. Enable dev mode in settings.
2. Build or load your workflow.
3. Export it with `Save (API Format)`.
4. Replace values in the JSON with placeholders where useful.

Supported placeholders:

- `{{PROMPT}}`
- `{{NEGATIVE}}`
- `{{IMAGE}}`
- `{{WIDTH}}`
- `{{HEIGHT}}`
- `{{FRAMES}}`
- `{{FPS}}`
- `{{SEED}}`
- `{{OUTPUT_PREFIX}}`

Example command:

```bash
cd /home/milen/projects/local-ai-video
./.venv/bin/python comfy_bridge.py workflows/my-i2v-api-workflow.json \
  --image /path/to/photo.jpg \
  --prompt "cinematic slow push in, warm sunset, subtle motion" \
  --width 576 \
  --height 1024 \
  --frames 97 \
  --fps 24
```

For RTX 2050 4GB, start with Comfy workflows that use lightweight upscaling,
frame interpolation, or very small/quantized video models. Wan/LTX full I2V
workflows are usually too heavy for this GPU.
