# Android Google Flow bulk image workflow

This workflow keeps Google Flow generation in the user's signed-in browser. Anime-Recap-Bot only prepares prompt files and checks downloaded images; it does not collect Google credentials or automate login.

## 1. Browser choice

Use **Yandex Browser for Android** as the first browser to test. Yandex documents support for installing extensions from Chrome Web Store and Opera Add-ons. This is not a guarantee that every desktop extension works on Android.

Install the official Android browser, then open its Extensions page and install a Flow batch extension from the Chrome Web Store. Check the publisher, permissions and privacy details before installing. Do not install an extension from an unofficial APK or mirror.

## 2. Extension candidates

These are candidates, not verified Android integrations:

- **Flow Queue** — Chrome Web Store listing says it accepts TXT, CSV, TSV and JSON; supports text-to-image and automatic downloads; offers folder, filename-prefix and numbering controls. Listing: https://chromewebstore.google.com/detail/flow-queue-auto-veo-nano/jgfmgcoonfeifpbaciimdjeldpmjgoli
- **Flow Auto Batch** — listing says TXT/CSV import, numbered or custom filenames, pause/resume/retry. Listing: https://chromewebstore.google.com/detail/flow-auto-batch/plifmhgjbcbgbcclifjlidpgloelegfc
- **Flow Automation** — existing MIT-licensed source: https://github.com/Yeamin-Sheikh/Flow-Automation. It requires the Chrome sidePanel and debugger APIs; do not assume it works on Yandex Android.

The first compatibility test should use **one prompt**, then three prompts. Do not start a 100–400 prompt batch until the browser, extension controls, image downloads and filenames have all been verified on-device. Use TXT first because one-prompt-per-line is the broadest common import format. JSON and CSV exports are available as alternatives; the extension's exact JSON schema may differ, so test it before relying on it.

## 3. Export the prompt files in Termux

From the Anime-Recap-Bot repository:

```bash
cd ~/Anime-Recap-Bot
termux-setup-storage
python tools/generation_manager.py prepare-images \
  examples/generation_project_v1.json \
  --out work/flow \
  --share-to "$HOME/storage/downloads/AnimeRecap"
```

The command creates:

- `work/flow/flow_prompts.txt` — one prompt per line, in scene order;
- `work/flow/flow_prompts.csv` — columns: index, scene_id, filename, prompt;
- `work/flow/flow_prompts.json` — structured prompt list;
- `work/flow/flow_manifest.json` — expected scene-to-filename mapping;
- matching copies of all four files in `$HOME/storage/downloads/AnimeRecap/`.

## 4. Run a small batch first

1. Open Yandex Browser and sign in to Google Flow only on the official Flow website.
2. Install one candidate extension from its official Chrome Web Store listing.
3. Open a Flow project and choose Text-to-Image.
4. Import `flow_prompts.txt` for the first test.
5. Set one output per prompt, sequential processing, and a conservative delay. Do not increase concurrency to evade provider rate limits.
6. Set the filename prefix to `scene_` and numbering to three digits if the extension supports those options. The expected output names are `scene_001.png`, `scene_002.png`, etc. If the extension only numbers files as `001.png`, that is also recognized by the image matcher.
7. Save to the browser's Downloads folder or its `AnimeRecap/images` subfolder if the browser allows it.
8. Generate only three images and verify that all three files are present, non-empty, open correctly and match the prompt order.

If the extension fails to open its panel, cannot access Flow, or cannot download on Android, stop there. Do not try to bypass browser restrictions or anti-bot challenges; use manual prompt submission/download as a fallback.

## 5. Check the downloaded images

If the browser saved to Android's Downloads/AnimeRecap/images folder:

```bash
mkdir -p "$HOME/storage/downloads/AnimeRecap/images"
python tools/generation_manager.py status \
  examples/generation_project_v1.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --videos outputs/videos
```

The manager recognizes scene IDs and common serial names such as `scene_001.png`, `image_001.webp`, and `001.png`. It ignores zero-byte files.

For the current real project, replace `examples/generation_project_v1.json` with the path to your actual project JSON.

## 6. Scale only after verification

After the 3-image test succeeds, increase to a small 10-image batch, inspect ordering and downloads, then scale in batches that fit the account's Google Flow model quota and short-term rate limits. A browser extension cannot increase Google's quotas. Avoid running multiple concurrent queues on the same account.


## 7. Google Flow image-to-video handoff

After the still images have been generated and checked, prepare a separate image-to-video queue:

```bash
python tools/flow_video_queue.py examples/generation_project_v1.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --out work/flow-video \
  --share-to "$HOME/storage/downloads/AnimeRecap/flow-video"
```

The command creates:

- `flow_video_jobs.json` — ordered scene/image/prompt mapping;
- `flow_video_jobs.csv` — spreadsheet-friendly mapping;
- `flow_video_prompts.txt` — one motion prompt per line;
- `input_images/` — copied source images with their scene IDs.

For each job, select the matching image in Google Flow's Image-to-Video mode, paste its motion prompt, generate, and save the result as `scene_001.mp4`, etc. The JSON/CSV are handoff manifests, not a verified Flow Queue image-upload import format. Extension-based image attachment and Android downloads must be tested on-device first. No video is generated by this command and no paid request is sent.

The older `prepare-videos` command remains dedicated to the separate Meta bridge workflow; do not use it for Google Flow.
