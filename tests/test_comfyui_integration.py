"""Optional real-server smoke test; skipped unless a user-managed ComfyUI is configured."""
import json
import os
from pathlib import Path

import pytest
from PIL import Image

from anime_recap.images.comfyui import ComfyUIClient
from anime_recap.images.generation import generate_scene_images
from anime_recap.models import RecapProject, Scene


@pytest.mark.integration
def test_real_comfyui_generates_and_downloads_a_valid_image(tmp_path):
    server_url = os.environ.get("COMFYUI_URL")
    workflow_path = os.environ.get("COMFYUI_TEST_WORKFLOW")
    prompt_node = os.environ.get("COMFYUI_TEST_PROMPT_NODE")
    if not all((server_url, workflow_path, prompt_node)):
        pytest.skip(
            "Set COMFYUI_URL, COMFYUI_TEST_WORKFLOW and "
            "COMFYUI_TEST_PROMPT_NODE to run the real ComfyUI smoke test"
        )

    workflow_file = Path(workflow_path).expanduser()
    if not workflow_file.is_file():
        pytest.fail(f"COMFYUI_TEST_WORKFLOW does not exist: {workflow_file}")
    try:
        workflow = json.loads(workflow_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        pytest.fail(f"COMFYUI_TEST_WORKFLOW is not valid JSON: {exc}")
    if not isinstance(workflow, dict):
        pytest.fail("COMFYUI_TEST_WORKFLOW must contain a ComfyUI API-format object")

    project = RecapProject(
        title="ComfyUI integration smoke test",
        scenes=[
            Scene(
                scene_id="smoke_scene",
                narration="एक छोटा परीक्षण दृश्य",
                visual_prompt=(
                    "A single original young traveler standing beside a glowing lantern, "
                    "Japanese 2D anime illustration, clean line art, detailed background"
                ),
            )
        ],
    )
    client = ComfyUIClient(server_url, timeout=30.0)
    outputs = generate_scene_images(
        project,
        workflow,
        client,
        tmp_path / "generated",
        prompt_node_id=prompt_node,
        negative_prompt_node_id=os.environ.get("COMFYUI_TEST_NEGATIVE_PROMPT_NODE"),
        seed_node_id=os.environ.get("COMFYUI_TEST_SEED_NODE"),
        seed=int(os.environ.get("COMFYUI_TEST_SEED", "20261130")),
        timeout=float(os.environ.get("COMFYUI_TEST_TIMEOUT", "600")),
    )

    assert len(outputs) == 1
    image_path = outputs[0]
    assert image_path.is_file() and image_path.stat().st_size > 0
    with Image.open(image_path) as generated:
        generated.verify()
    with Image.open(image_path) as generated:
        assert generated.width > 0 and generated.height > 0
        assert generated.format in {"PNG", "JPEG", "WEBP"}
