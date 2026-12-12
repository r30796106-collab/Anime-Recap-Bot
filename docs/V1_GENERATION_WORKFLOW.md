# Version 1.0 — Flow + Meta generation workflow

## Scope

The user supplies a topic to an AI story-writing step outside Termux. That step produces one JSON file containing:

- complete story script;
- voiceover script;
- one image-generation prompt per scene;
- one image-to-video prompt per scene.

The Termux program is intentionally limited to image generation orchestration and image-to-video generation. It does not write stories, generate narration audio, edit a final documentary video, or upload to YouTube.

## Stage A — Google Flow images

### Selected existing project

Use [Yeamin-Sheikh/Flow-Automation](https://github.com/Yeamin-Sheikh/Flow-Automation), an MIT-licensed Manifest V3 extension. Its README documents text-to-image, image-to-image, prompt-file import, queue processing, completion detection, and automatic downloads.

The earlier Pabzoli/flow-bulk-image-generator candidate is not selected: its README claims auto-download, but the inspected source files do not implement `chrome.downloads` or image-completion/download handling.

### Prepare prompts in Termux

Run once to grant Termux access to Android shared storage, then export the prompt list and copy it where the browser can import it:

```bash
termux-setup-storage
python tools/generation_manager.py prepare-images project.json \
  --out work/flow \
  --share-to "$HOME/storage/downloads/AnimeRecap"
```

Creates:

- `work/flow/flow_prompts.txt` — one image prompt per line in scene order;
- `work/flow/flow_manifest.json` — scene IDs and expected filenames;
- `$HOME/storage/downloads/AnimeRecap/flow_prompts.txt` — browser-importable copy.

Open Google Flow in a browser that supports the extension, import the shared-storage `flow_prompts.txt`, select Nano Banana 2.1 (or the model available to the account), set one output per prompt, and set the download folder to `AnimeRecap/images` with a filename prefix that preserves scene order. Start the queue. Android browser downloads should then appear under `$HOME/storage/downloads/AnimeRecap/images/`; no manual image copying is needed.

The manager recognizes scene names and common numbered filenames such as `001.png`, `image_001.png`, and `scene_001.png`.

**Android caveat:** standard Chrome on Android does not install desktop Chrome extensions. Some alternative Android browsers support Chromium extensions, but support varies by extension. Flow-Automation uses Manifest V3, the side-panel API, and the debugger permission; its operation on a specific Android browser is not verified yet. Do not assume Quetta/Yandex support guarantees this particular extension works.

## Stage B — Meta AI image-to-video

### Selected existing project

Use [MTcong/metaai-bridge](https://github.com/MTcong/metaai-bridge), MIT licensed. Its documented API includes:

- `POST /upload` — upload an existing local image and return a Meta media entity ID;
- `POST /image-to-video/download` — animate that uploaded image using a prompt and save the generated MP4.

This is an unofficial, reverse-engineered Meta web-flow client, not an official Meta API. Meta can change its web requests at any time and break the integration.

### Install the bridge in Termux

Clone the existing repository alongside this project (do not copy its credentials into Anime-Recap-Bot):

```bash
mkdir -p external
git clone --depth 1 https://github.com/MTcong/metaai-bridge external/metaai-bridge
cd external/metaai-bridge
python -m pip install fastapi uvicorn requests pydantic python-multipart
cp .env.example .env
```

Edit the bridge's local `.env` and set your own Meta session cookie string. Also set `META_DOWNLOAD_DIR` to an absolute path inside the Anime-Recap-Bot output directory, for example:

```text
META_DOWNLOAD_DIR=/data/data/com.termux/files/home/Anime-Recap-Bot/outputs/meta-bridge-downloads
```

Keep `.env` private and never commit it. Start the server on localhost only:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 18081
```

Do not bind the cookie-authenticated bridge to `0.0.0.0` or expose it to the public internet.

### Run sequential image-to-video generation

In a second Termux session, from the Anime-Recap-Bot root:

```bash
python tools/meta_bridge_runner.py project.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --out outputs/videos \
  --bridge-downloads outputs/meta-bridge-downloads \
  --bridge http://127.0.0.1:18081
```

The runner:

1. reads each scene in JSON order;
2. matches its image by scene ID / sequence number;
3. uploads that image to the local Meta bridge;
4. submits that scene's own `video_prompt`;
5. waits for the bridge to download the MP4;
6. copies the MP4 to `outputs/videos/<scene_id>.mp4`;
7. skips scenes whose final MP4 already exists, so reruns resume instead of repeating completed scenes;
8. writes `outputs/videos/meta_generation_report.json`.

The runner uses only Python's standard library. Meta cookies remain in the external bridge's local `.env`; the Anime-Recap-Bot runner never reads or prints them.

## Progress and queue preparation

### Check generated assets

```bash
python tools/generation_manager.py status project.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --videos outputs/videos
```

### Prepare Meta jobs without running them

If you only want to inspect the scene-to-image mapping:

```bash
python tools/generation_manager.py prepare-videos project.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --out work/meta
```

## Verification boundaries

- The Termux JSON parser, queue export, shared-storage prompt copy, scene/image matching, and Meta bridge client have automated tests.
- GitHub CI verifies Python 3.11 and 3.12, plus the existing FFmpeg smoke test.
- The external Flow extension has not yet been tested on the user's Android browser.
- The Meta bridge has not yet been authenticated or run against the user's Meta account from Termux.
- No live provider generation is claimed until a real device test succeeds.

## Security and service limits

- Sign in only through official provider pages.
- Never put Google or Meta cookies, passwords, or session files in this repository.
- Keep the Meta bridge bound to `127.0.0.1`; do not expose it to LAN/public networks.
- Respect provider quotas, rate limits, and terms.
- This unofficial bridge depends on private web flows and may stop working when Meta changes them.
- Generated assets remain subject to provider retention and download behavior.
