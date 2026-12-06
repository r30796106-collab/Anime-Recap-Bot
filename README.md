# Anime Recap Bot

An independent, modular pipeline for producing Hindi, Japanese 2D anime-style recap illustrations and selected-scene keyframe image sequences from user-provided story material.

## V1 scope

- Convert supplied story text into a structured recap script and scene plan.
- Generate relevant Japanese 2D anime-style still images for each scene.
- Generate 2–4 separate, pose/expression keyframe images for selected scenes while preserving character and background consistency.
- Keep image generation provider-neutral, with free/open-source options preferred and paid services opt-in only.
- Validate image integrity, dimensions, duplicates and scene coverage.
- Keep narration, interpolation and video assembly as later optional stages; they are not required for the current image-only V1.

**V1 is an anime recap workflow, not a full traditional frame-by-frame anime production system.** Advanced image-to-video and motion features are optional integrations after the reliable still-image recap pipeline works.

## Development principles

1. Keep integrations modular and replaceable; do not hard-code a single AI provider.
2. Prefer free/open-source components, but verify each dependency's license, hardware needs and maintenance status before adoption.
3. Never download copyrighted anime episodes, extract protected footage, or bypass platform protections. Use user-provided, authorized source material and assets.
4. Keep API keys and credentials out of source control.
5. Test each integration in isolation before enabling it in the end-to-end workflow.
6. Develop on feature branches and merge through reviewed pull requests.

## Quick start

Python 3.11+ is recommended.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

FFmpeg and any optional image/TTS backends must be installed separately when those stages are enabled.

## Project status

The repository now includes a provider-neutral story/scene plan, SRT generation, a ComfyUI HTTP adapter (workflow submission, history polling and output image download), character-aware prompt construction, a Kokoro adapter, per-scene narration orchestration, still-image motion filters, audio mixing helpers, FFmpeg export command construction and deterministic asset preflight checks. These components have unit/CI coverage, but external ComfyUI generation, real Kokoro Hindi audio quality and a complete end-to-end MP4 have not yet been verified.

### Current verification boundaries

- GitHub Actions CI validates Python tests, lint and compilation; it does not prove external model inference works.
- ComfyUI requires a user-managed reachable server, a compatible workflow JSON and model weights installed on that server.
- Kokoro requires its optional dependencies and model assets; no model is downloaded by default.
- Motion filters currently animate still images; they do not generate new character animation frames.
- Character consistency includes reusable character descriptions plus optional reference-image upload and explicit `LoadImage` node mapping. The ComfyUI workflow must already connect those nodes to compatible IP-Adapter/reference-conditioning nodes with installed weights. The repository does not install or wire those model-specific nodes automatically, and actual visual identity consistency still requires a real generation run and human review.

## License

No project license has been selected yet. Until a license is added, all rights are reserved by the repository owner. Third-party components retain their own licenses.

## Blue Ant read-only audit

This repository includes an on-demand **Blue Ant Read-only Project Audit** workflow.

1. Open the repository's **Actions** tab.
2. Select **Blue Ant Read-only Project Audit**.
3. Choose **Run workflow** and select the branch/ref to inspect.
4. Download the generated JSON report from the workflow run's artifacts.

Blue Ant's fixed specialists inspect repository structure, tests/CI, documentation and selected safety patterns. They are read-only: they do not execute this project's tests or modify files. GitHub Actions CI is the source of truth for test execution.


## One-command recap assembly

The `render` command now connects the scene plan, image preflight, optional narration,
subtitles, background music and FFmpeg export. It expects one image per scene in
`outputs/images/`, named `001_scene_001.png` (or `scene_001.png`); PNG, JPG,
JPEG and WebP are supported.

```bash
anime-recap plan examples/sample_story_hi.txt --title "दीये की आखिरी रोशनी"
anime-recap srt examples/sample_recap_plan.json --output outputs/recap.srt
# Generate scene images with your configured ComfyUI workflow and place them in outputs/images/.
anime-recap voice examples/sample_recap_plan.json --voice YOUR_KOKORO_HINDI_VOICE
anime-recap render examples/sample_recap_plan.json \
  --images-dir outputs/images \
  --voice-dir outputs/voice \
  --subtitles outputs/recap.srt \
  --music assets/background_music.wav \
  --output outputs/recap.mp4
```

Alternatively, pass one already-concatenated narration track with `--audio narration.wav`
instead of `--voice-dir`. The render step checks that every scene has a non-empty image before invoking FFmpeg. After
encoding, it uses FFprobe to verify that the MP4 is readable and has the expected 9:16 dimensions,
60 fps, scene-plan duration and (when narration or music was supplied) an audio stream. Install
FFmpeg and FFprobe and pass `--ffprobe` if the executable is not named `ffprobe`. External ComfyUI
and Kokoro services still need to be configured separately; this command does not claim to generate
those assets by itself. A passing mocked CI test validates the probe logic, not an actual sample MP4.


### Generate scene images with ComfyUI

Export a workflow from ComfyUI using **Save (API Format)**. The workflow must be the API-format
JSON object (node IDs mapped to node definitions), not the regular UI workflow export. Identify
the positive and optional negative `CLIPTextEncode` node IDs, plus the optional sampler seed
node ID. The command injects a character-aware scene prompt into the positive text node, applies
the negative prompt when configured, submits one workflow per scene, waits for completion and
downloads the first image output for each scene.

```bash
# This checked-in sample plan contains six 5-second scenes and fixed Aarav/Dadi profiles.
export COMFYUI_URL="http://127.0.0.1:8188"
anime-recap images examples/sample_recap_plan.json \
  --workflow /path/to/your_api_workflow.json \
  --prompt-node YOUR_POSITIVE_TEXT_NODE_ID \
  --negative-prompt-node YOUR_NEGATIVE_TEXT_NODE_ID \
  --seed-node YOUR_SAMPLER_NODE_ID \
  --seed 4100 \
  --output-dir outputs/images

# Generate Hindi narration, subtitles and assemble the MP4
anime-recap voice examples/sample_recap_plan.json --voice YOUR_INSTALLED_HINDI_VOICE
anime-recap srt examples/sample_recap_plan.json --output outputs/recap.srt
anime-recap render examples/sample_recap_plan.json \
  --images-dir outputs/images \
  --voice-dir outputs/voice \
  --subtitles outputs/recap.srt \
  --output outputs/recap.mp4
```

Selected scenes can have a `keyframe_prompts` array containing 2–4 image prompts. The checked-in sample selects scene_003. Generate its separate still-image sequence with:

```bash
anime-recap keyframes examples/sample_recap_plan.json \
  --workflow /path/to/your_api_workflow.json \
  --prompt-node YOUR_POSITIVE_TEXT_NODE_ID \
  --negative-prompt-node YOUR_NEGATIVE_TEXT_NODE_ID \
  --seed-node YOUR_SAMPLER_NODE_ID \
  --output-dir outputs/keyframes
```

This writes `outputs/keyframes/scene_003/frame_01.png` and subsequent frames. These are separate images, not an MP4 or a video-generation output. Reference images can be configured through the same character reference-node mapping used by the `images` command.

The workflow path and node IDs above are placeholders, not files or IDs shipped by this repository. Export your own workflow from ComfyUI using **Save (API Format)**, then substitute its actual path and node IDs. The repository intentionally does not bundle a model-specific workflow because checkpoint names, custom nodes and graph structure depend on the user's ComfyUI installation. The workflow must
contain a positive text input named `text`; if supplied, the negative prompt node must also expose
`inputs.text`, and the seed node must expose `inputs.seed`. Use a workflow compatible with the
models and custom nodes installed on your ComfyUI server. The bot does not install model weights
or custom nodes automatically. For remote servers, use an authenticated/private network path;
do not expose an unauthenticated ComfyUI instance to the public internet.

## Pollinations image generation and anime upscaling

Pollinations is an optional cloud image-generation alternative to self-hosted ComfyUI. Its current unified gateway requires an API key; service availability, model access and costs/credits may change. Get a key from `enter.pollinations.ai`, store it in `POLLINATIONS_API_KEY` (never commit it), and review generated scene relevance.

```bash
export POLLINATIONS_API_KEY='YOUR_KEY_HERE'\nanime-recap images-pollinations examples/sample_recap_plan.json --output-dir outputs/images --model tongyi-mai/z-image-turbo
```

This creates one prompt-conditioned image per scene using the character-aware prompts, retries failed requests, validates image bytes, and varies the seed per scene. Authentication is required; use models with free credits/allowance only if available in your account. The endpoint is not a guaranteed free service or production SLA.

Optional anime image enhancement uses the Real-ESRGAN NCNN/Vulkan command-line executable, which must be installed separately:

```bash
anime-recap enhance-images outputs/images --output-dir outputs/enhanced --model realesr-animevideov3 --scale 2
```

The enhancer validates each input/output and does not run if the executable is missing. Enhancement is opt-in; use the enhanced directory as your render images directory only after checking quality.



## Decoded image-quality preflight

The `render` command uses Pillow to fully decode every scene image before FFmpeg starts.
It accepts JPEG, PNG and WebP, rejects truncated or unsupported files, and by default
requires each source image to be at least 512×512 pixels while limiting decoded images to
40 megapixels to avoid unexpectedly large allocations. Install the optional runtime support
with:

```bash
python -m pip install -e '.[quality]'
```

These checks validate file integrity and usable resolution. They also emit non-blocking
warnings for byte-identical files and near-duplicate 64x64 RGB thumbnails (mean absolute
channel difference <= 4.0). This is a coarse similarity heuristic only; it does not judge
story relevance, aesthetics, or character identity. Review the images visually before use.


You can run the same preflight independently, without narration, FFmpeg or video export:

```bash
anime-recap validate-images examples/sample_recap_plan.json --images-dir outputs/images
```

The command reports missing, corrupt, unsupported, undersized or oversized scene images and
prints duplicate/near-duplicate warnings. Warnings are non-fatal; integrity and resolution
issues return a non-zero exit status. This is useful for reviewing the image-only recap before
deciding whether to generate narration or assemble a video.

## Character reference-image conditioning

The ComfyUI image command can upload user-provided character reference images to the server's
`input/anime-recap` folder and inject the returned filenames into mapped `LoadImage` nodes.

1. Set each character's `reference_image` field in the recap plan to a local image path.
2. Export an API-format workflow containing one `LoadImage` node per referenced character.
3. Connect each `LoadImage` output to the workflow's IP-Adapter or other reference-conditioning node.
4. Create a JSON mapping from character IDs to the corresponding `LoadImage` node IDs.

Example mapping file:

```json
{
  "aarav": "12",
  "dadi": "15"
}
```

Run the normal ComfyUI generation command with the additional option:

```bash
anime-recap images examples/sample_recap_plan.json \
  --workflow /path/to/your_api_workflow.json \
  --prompt-node YOUR_POSITIVE_TEXT_NODE_ID \
  --reference-node-map /path/to/reference_nodes.json \
  --output-dir outputs/images
```

Reference files are uploaded once per unique local path for the generation run. The workflow
must already contain compatible reference-conditioning nodes and installed model weights;
this feature does not install IP-Adapter, checkpoints or custom nodes. It only supplies the
reference image to the explicitly mapped `LoadImage` node. A connected reference node is
required for visual conditioning to affect generated images. Prompt consistency is not a
guarantee of identity preservation, so inspect generated scenes before publishing.


## Selected-scene keyframe image sequences

For scenes that should appear to move, add 2–4 distinct entries to that scene's
optional `keyframe_prompts` array in the recap plan JSON. Describe an intentional
change in expression, gaze, hand position or body pose in each entry. Keep the
character's identifying details and scene setting consistent. Scenes without this
array remain single still illustrations.

Generate the selected image sequences with the same ComfyUI API workflow used by
the `images` command:

```bash
anime-recap keyframes examples/sample_recap_plan.json \
  --workflow /path/to/your_api_workflow.json \
  --prompt-node YOUR_POSITIVE_TEXT_NODE_ID \
  --negative-prompt-node YOUR_NEGATIVE_TEXT_NODE_ID \
  --seed-node YOUR_SAMPLER_SEED_NODE_ID \
  --reference-node-map /path/to/reference_nodes.json \
  --output-dir outputs/keyframes
```

Each selected scene is written to `outputs/keyframes/<scene_id>/frame_01.png`
through `frame_04.png` (depending on the number of prompts). The existing
character reference-image conditioning can be connected to IP-Adapter nodes in
the ComfyUI workflow; this command reuses those references and does not install
custom nodes or download model weights. A matching reference image helps but
does not guarantee identical character appearance, so review the sequence.

This stage produces image assets only. It does not create a video or automatically
invent intermediate poses. Optional RIFE interpolation can be evaluated later on
a capable GPU host, after distinct keyframes have been reviewed.


## Optional real ComfyUI integration smoke test

The normal test suite does not require a ComfyUI server. To verify a real generation and image download against a server you manage, export these environment variables:

```bash
export COMFYUI_URL="http://127.0.0.1:8188"
export COMFYUI_TEST_WORKFLOW="/absolute/path/to/workflow_api.json"
export COMFYUI_TEST_PROMPT_NODE="6"       # positive CLIPTextEncode node ID
# Optional, only when these nodes exist in your workflow:
export COMFYUI_TEST_NEGATIVE_PROMPT_NODE="7"
export COMFYUI_TEST_SEED_NODE="3"
export COMFYUI_TEST_SEED="20261130"
export COMFYUI_TEST_TIMEOUT="600"

python -m pip install -e '.[dev]'
pytest -m integration tests/test_comfyui_integration.py -v
```

The workflow must be exported in ComfyUI's API format and its checkpoint/custom nodes must already be installed on the server. The smoke test generates one original test illustration in a temporary directory, verifies the downloaded image can be decoded and checks its dimensions/format. Without the three required variables, it is skipped; it never downloads models or calls a paid provider.


## Google Flow + Meta AI generation handoff (experimental)

For projects whose scene JSON contains `image_prompt` (or `visual_prompt`) and `video_prompt`, the Termux helper can export an ordered Google Flow prompt queue and then animate the downloaded images through a local Meta AI Bridge.

```bash
termux-setup-storage
python tools/generation_manager.py prepare-images project.json \
  --out work/flow \
  --share-to "$HOME/storage/downloads/AnimeRecap"
```

Import `flow_prompts.txt` into the selected Flow browser extension and save generated images into `$HOME/storage/downloads/AnimeRecap/images/`. After setting up the separate Meta bridge as described in [the V1 generation workflow](docs/V1_GENERATION_WORKFLOW.md), run:

```bash
python tools/meta_bridge_runner.py project.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --out outputs/videos \
  --bridge-downloads outputs/meta-bridge-downloads \
  --bridge http://127.0.0.1:18081
```

This integration is experimental. The Flow extension has not been verified on Android browsers, and Meta generation requires a separately authenticated unofficial bridge. The runner accepts localhost bridge URLs only; never expose the cookie-authenticated bridge to a network. No live provider generation is claimed until device acceptance tests pass.
