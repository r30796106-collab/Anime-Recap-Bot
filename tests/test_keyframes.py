from pathlib import Path

import pytest

from anime_recap.images import keyframes
from anime_recap.models import Character, RecapProject, Scene


def test_generates_distinct_keyframe_assets_for_selected_scenes(tmp_path, monkeypatch):
    project = RecapProject(
        title="Sample",
        characters=[Character("hero", "Hero", "short black hair, red scarf")],
        scenes=[
            Scene(
                "scene_001",
                "The hero reacts",
                "A quiet street",
                character_ids=["hero"],
                keyframe_prompts=[
                    "The hero looks left, eyes wide",
                    "The hero turns toward camera, mouth open",
                    "The hero raises one hand defensively",
                ],
            ),
            Scene("scene_002", "A static establishing shot", "An empty station"),
        ],
    )
    calls = []

    def fake_generate(project_arg, workflow, client, output_dir, **kwargs):
        scene = project_arg.scenes[0]
        calls.append((scene.visual_prompt, kwargs["seed"], project_arg.scenes[0].character_ids))
        folder = Path(output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        image = folder / "001_scene_001.png"
        image.write_bytes(b"image")
        return [image]

    monkeypatch.setattr(keyframes, "generate_scene_images", fake_generate)
    outputs = keyframes.generate_scene_keyframes(
        project, {"workflow": True}, object(), tmp_path, prompt_node_id="1", seed=70
    )

    assert [path.relative_to(tmp_path).as_posix() for path in outputs] == [
        "scene_001/frame_01.png",
        "scene_001/frame_02.png",
        "scene_001/frame_03.png",
    ]
    assert [call[0] for call in calls] == project.scenes[0].keyframe_prompts
    assert [call[1] for call in calls] == [70, 71, 72]
    assert all(call[2] == ["hero"] for call in calls)
    assert all(path.read_bytes() == b"image" for path in outputs)


def test_rejects_keyframe_scenes_with_fewer_than_two_prompts():
    project = RecapProject(
        title="Invalid",
        scenes=[Scene("scene_001", "text", "visual", keyframe_prompts=["only one"])],
    )
    with pytest.raises(ValueError, match="2 to 4 keyframe prompts"):
        project.validate()


def test_rejects_more_than_four_keyframe_prompts():
    project = RecapProject(
        title="Invalid",
        scenes=[
            Scene(
                "scene_001",
                "text",
                "visual",
                keyframe_prompts=["a", "b", "c", "d", "e"],
            )
        ],
    )
    with pytest.raises(ValueError, match="2 to 4 keyframe prompts"):
        project.validate()


def test_requires_at_least_one_selected_motion_scene():
    project = RecapProject(title="Static only", scenes=[Scene("scene_001", "text", "visual")])
    with pytest.raises(ValueError, match="No scenes contain keyframe_prompts"):
        keyframes.generate_scene_keyframes(
            project, {"workflow": True}, object(), "outputs", prompt_node_id="1"
        )
