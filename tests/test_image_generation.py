import json
from pathlib import Path

import pytest

from anime_recap.images.comfyui import ComfyUIError
from anime_recap.images.generation import generate_scene_images
from anime_recap.models import Character, RecapProject, Scene


class FakeComfyUI:
    def __init__(self):
        self.workflows = []
        self.downloads = []
        self.uploads = []

    def upload_image(self, image_path, subfolder="anime-recap"):
        path = Path(image_path)
        self.uploads.append((path, subfolder))
        return {"name": path.name, "subfolder": subfolder, "type": "input"}

    def submit_workflow(self, workflow):
        self.workflows.append(workflow)
        return f"prompt-{len(self.workflows)}"

    def wait_for_completion(self, prompt_id, timeout=600.0):
        return {
            "outputs": {
                "9": {
                    "images": [
                        {"filename": f"{prompt_id}.png", "subfolder": "", "type": "output"}
                    ]
                }
            }
        }

    def download_image(self, descriptor, output_path):
        path = Path(output_path)
        path.write_bytes(b"generated-image")
        self.downloads.append((descriptor, path))
        return path


def _project():
    return RecapProject(
        title="Sample",
        scenes=[
            Scene("scene_001", "आरव स्टेशन पहुँचा", "A boy reaches an old railway station"),
            Scene("scene_002", "दीया चमक उठा", "A golden oil lamp glows on the platform"),
        ],
    )


def _workflow():
    return {
        "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "old positive"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "old negative"}},
        "3": {"class_type": "KSampler", "inputs": {"seed": 99}},
    }


def _reference_project(aarav_path, dadi_path):
    return RecapProject(
        title="Reference sample",
        characters=[
            Character("aarav", "Aarav", "Boy in a teal hoodie", str(aarav_path)),
            Character("dadi", "Dadi", "Grandmother in a maroon sari", str(dadi_path)),
        ],
        scenes=[
            Scene(
                "scene_001",
                "आरव और दादी स्टेशन पहुँचे",
                "A boy and grandmother reach an old railway station",
                character_ids=["aarav", "dadi"],
            ),
            Scene(
                "scene_002",
                "आरव ने दीया उठाया",
                "The boy lifts a glowing oil lamp",
                character_ids=["aarav"],
            ),
        ],
    )


def test_generates_and_downloads_one_image_per_scene(tmp_path):
    project = _project()
    workflow = _workflow()
    original = json.loads(json.dumps(workflow))
    client = FakeComfyUI()

    outputs = generate_scene_images(
        project,
        workflow,
        client,
        tmp_path,
        prompt_node_id="1",
        negative_prompt_node_id="2",
        seed_node_id="3",
        seed=500,
    )

    assert [path.name for path in outputs] == [
        "001_scene_001.png",
        "002_scene_002.png",
    ]
    assert all(path.read_bytes() == b"generated-image" for path in outputs)
    assert client.workflows[0]["1"]["inputs"]["text"].startswith("high-quality 2D Japanese anime")
    assert "old positive" not in client.workflows[0]["1"]["inputs"]["text"]
    assert [item["3"]["inputs"]["seed"] for item in client.workflows] == [500, 501]
    assert workflow == original


def test_uploads_character_references_once_and_injects_only_used_characters(tmp_path):
    aarav = tmp_path / "aarav.png"
    dadi = tmp_path / "dadi.png"
    aarav.write_bytes(b"aarav-reference")
    dadi.write_bytes(b"dadi-reference")
    project = _reference_project(aarav, dadi)
    workflow = {
        **_workflow(),
        "10": {"class_type": "LoadImage", "inputs": {"image": "old-aarav.png"}},
        "11": {"class_type": "LoadImage", "inputs": {"image": "old-dadi.png"}},
    }
    original = json.loads(json.dumps(workflow))
    client = FakeComfyUI()

    generate_scene_images(
        project,
        workflow,
        client,
        tmp_path / "outputs",
        prompt_node_id="1",
        reference_node_map={"aarav": "10", "dadi": "11"},
    )

    assert client.uploads == [(aarav.resolve(), "anime-recap"), (dadi.resolve(), "anime-recap")]
    assert client.workflows[0]["10"]["inputs"]["image"] == "anime-recap/aarav.png"
    assert client.workflows[0]["11"]["inputs"]["image"] == "anime-recap/dadi.png"
    assert client.workflows[1]["10"]["inputs"]["image"] == "anime-recap/aarav.png"
    assert client.workflows[1]["11"]["inputs"]["image"] == "old-dadi.png"
    assert workflow == original


def test_reference_images_require_a_node_mapping(tmp_path):
    reference = tmp_path / "aarav.png"
    reference.write_bytes(b"reference")
    project = _reference_project(reference, reference)

    with pytest.raises(TypeError, match="mapping from character IDs"):
        generate_scene_images(
            project,
            _workflow(),
            FakeComfyUI(),
            tmp_path / "outputs",
            prompt_node_id="1",
        )


def test_reference_node_map_requires_string_keys_and_values(tmp_path):
    reference = tmp_path / "aarav.png"
    reference.write_bytes(b"reference")
    project = _reference_project(reference, reference)

    with pytest.raises(TypeError, match="keys and values must be strings"):
        generate_scene_images(
            project,
            _workflow(),
            FakeComfyUI(),
            tmp_path / "outputs",
            prompt_node_id="1",
            reference_node_map={"aarav": ["10"], "dadi": "11"},
        )


def test_reference_node_must_be_a_load_image_node(tmp_path):
    reference = tmp_path / "aarav.png"
    reference.write_bytes(b"reference")
    project = _reference_project(reference, reference)
    workflow = {
        **_workflow(),
        "10": {"class_type": "CLIPTextEncode", "inputs": {"text": "not an image"}},
        "11": {"class_type": "LoadImage", "inputs": {"image": "dadi.png"}},
    }

    with pytest.raises(ValueError, match="LoadImage node"):
        generate_scene_images(
            project,
            workflow,
            FakeComfyUI(),
            tmp_path / "outputs",
            prompt_node_id="1",
            reference_node_map={"aarav": "10", "dadi": "11"},
        )


def test_rejects_missing_prompt_node(tmp_path):
    with pytest.raises(TypeError, match="Positive prompt node"):
        generate_scene_images(
            _project(), _workflow(), FakeComfyUI(), tmp_path, prompt_node_id="missing"
        )


def test_rejects_workflow_without_image_outputs(tmp_path):
    class NoImageClient(FakeComfyUI):
        def wait_for_completion(self, prompt_id, timeout=600.0):
            return {"outputs": {"9": {"gifs": []}}}

    with pytest.raises(ComfyUIError, match="without image outputs"):
        generate_scene_images(
            _project(), _workflow(), NoImageClient(), tmp_path, prompt_node_id="1"
        )


def test_rejects_unsafe_scene_id(tmp_path):
    project = RecapProject(
        title="Unsafe", scenes=[Scene("../outside", "text", "visual")]
    )
    with pytest.raises(ValueError, match="Unsafe scene ID"):
        generate_scene_images(
            project, _workflow(), FakeComfyUI(), tmp_path, prompt_node_id="1"
        )
