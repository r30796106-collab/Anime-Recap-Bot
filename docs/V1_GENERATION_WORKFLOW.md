# Version 1.0 — Flow + Meta generation handoff

## Scope

The user supplies a topic to an AI story-writing step outside Termux. That step produces one JSON file containing:

- complete story script;
- voiceover script;
- one image-generation prompt per scene;
- one image-to-video prompt per scene.

The Termux program is intentionally limited to generation operations. It does not write stories, generate narration audio, edit videos, or upload to YouTube.

## Termux manager

`tools/generation_manager.py` uses only the Python standard library.

### Prepare Google Flow image batch

```bash
python tools/generation_manager.py prepare-images examples/generation_project_v1.json --out work/flow
```

Creates:

- `work/flow/flow_prompts.txt` — one image prompt per line, in scene order, suitable for a bulk prompt extension;
- `work/flow/flow_manifest.json` — stable scene IDs and expected filenames.

Run the Flow bulk extension in a supported browser, then place downloaded images in `outputs/images/`. Preferred filenames are `scene_001.png`, `scene_002.png`, etc. The manager also recognizes numbered names such as `image_001.png`.

### Prepare Meta image-to-video batch

```bash
python tools/generation_manager.py prepare-videos examples/generation_project_v1.json --images outputs/images --out work/meta
```

Creates `work/meta/meta_video_jobs.json`, pairing each exact image path with its scene-specific video prompt. The manager refuses to create the queue if any scene image is missing.

Run a Meta-compatible image-to-video client/extension for each job and save each result as `outputs/videos/scene_001.mp4`, etc.

### Check progress

```bash
python tools/generation_manager.py status examples/generation_project_v1.json --images outputs/images --videos outputs/videos
```

## Important integration boundary (not hidden)

The Flow bulk generator is a Chrome extension. Its documented workflow accepts a line-separated prompt list and downloads images, but does not document a Termux command/API or a JSON import endpoint. This manager therefore creates the exact handoff file; it does not remotely click the extension.

The MetaAI-Video-Automator repository currently documents text-to-video submission and marks batch processing and download automation as in progress. It does not document an image-upload/image-to-video command. The separate `cliat/meta-ai` CLI documents `image create --animate`, but that animates an image created by that CLI; it does not document accepting an existing Flow image as input. Do not treat these as a verified Flow-image-to-Meta-video bridge.

Consequently, this first commit delivers the deterministic Termux queue/asset-matching layer. Direct unattended browser control and true uploaded-image animation remain gated on verifying a compatible Android browser/extension or a supported image-to-video interface. No login cookies, passwords, or session files are stored by this manager.

## Android / Termux

The manager itself is standard-library Python and can run in Termux. The browser automation extensions require a browser that supports unpacked Chrome extensions; standard Android Chrome does not provide desktop extension loading. Validate the chosen Android browser before promising end-to-end automation.

## Security and service limits

- Sign in directly on the official provider site.
- Never put browser cookies or session files in this repository.
- Respect provider quotas, rate limits, and terms.
- Generated images/videos remain subject to each provider's retention and download behavior.
