# Optional LTX image-to-video provider

The Google Flow image workflow remains unchanged. This optional adapter sends each
scene image and its existing `video_prompt` to the official LTX API, then polls
for the MP4 and saves it under the matching scene ID.

## Important: paid API

LTX API generation is billable. The default model is `ltx-2-3-fast` at 720p.
The currently documented rate is USD $0.03 per generated second at 720p:
a five-second clip is estimated at USD $0.15 per scene. Pricing can change;
check the [official pricing page](https://docs.ltx.io/pricing) before use.

No generation request is sent by default. The CLI prints an estimate and exits
in dry-run mode. A paid run requires all three:
- a locally configured `LTX_API_KEY` environment variable;
- the explicit `--allow-paid` flag;
- a positive `--max-cost-usd` ceiling that covers the estimated batch cost.

Never paste API keys into chat, commit them, or put them directly in shell history.

## Termux setup

The runner uses Python's standard library and does not need an additional package.

Set the API key in the local Termux session using a hidden prompt:

```bash
read -rsp "LTX API key: " LTX_API_KEY; echo
export LTX_API_KEY
```

Preview the cost without sending any request:

```bash
cd ~/Anime-Recap-Bot
python tools/ltx_runner.py examples/generation_project_v1.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --out outputs/videos-ltx
```

For the two-scene example at five seconds per scene, the estimate is USD $0.30.
A paid run is deliberately opt-in:

```bash
python tools/ltx_runner.py examples/generation_project_v1.json \
  --images "$HOME/storage/downloads/AnimeRecap/images" \
  --out outputs/videos-ltx \
  --allow-paid --max-cost-usd 0.30
```

The runner uses a 5-second minimum-style short clip, 720p landscape, 24 fps,
and disables generated audio. Change `--duration`, `--resolution`, or
`--model` only after reviewing the official price table. The cost ceiling is
checked before any API call; it is an estimate, not a guaranteed final invoice.

## Provider details and limits

- API: `https://api.ltx.io/v2/image-to-video`
- Authentication: Bearer API key in `LTX_API_KEY`
- Image inputs: PNG, JPEG, WEBP; data URI inputs are limited to 7 MiB
- The generated job is polled until completed/failed; the signed result URL is
  downloaded immediately.
- This is a hosted paid API, not a free local model. Android only orchestrates
  requests; generation runs on LTX infrastructure.
- The open-source LTX model can be self-hosted, but model inference requires
  substantial GPU resources and is not suitable for this Android phone.

See the [image-to-video API reference](https://docs.ltx.io/api-documentation/api-reference/async-video-generation/submit-image-to-video),
[input formats](https://docs.ltx.io/input-formats), and
[pricing](https://docs.ltx.io/pricing).
