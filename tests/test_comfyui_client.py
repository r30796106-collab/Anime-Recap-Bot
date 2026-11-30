import json
from unittest.mock import patch

import pytest

from anime_recap.images.comfyui import ComfyUIClient, ComfyUIError


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload if isinstance(payload, bytes) else json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]


def test_submit_workflow_posts_json_and_returns_id():
    client = ComfyUIClient("http://localhost:8188")
    with patch("anime_recap.images.comfyui.urlopen", return_value=FakeResponse({"prompt_id": "abc"})) as call:
        assert client.submit_workflow({"1": {"class_type": "SaveImage"}}) == "abc"
    assert call.call_args.args[0].full_url == "http://localhost:8188/prompt"


def test_invalid_server_url_is_rejected():
    with pytest.raises(ValueError, match="http"):
        ComfyUIClient("localhost:8188")


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_download_limit_is_rejected(limit):
    with pytest.raises(ValueError, match="Maximum image download size"):
        ComfyUIClient("http://localhost:8188", max_download_bytes=limit)


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_upload_limit_is_rejected(limit):
    with pytest.raises(ValueError, match="Maximum reference upload size"):
        ComfyUIClient("http://localhost:8188", max_upload_bytes=limit)


def test_missing_prompt_id_is_reported():
    client = ComfyUIClient("http://localhost:8188")
    with (
        patch("anime_recap.images.comfyui.urlopen", return_value=FakeResponse({})),
        pytest.raises(ComfyUIError, match="prompt_id"),
    ):
        client.submit_workflow({"1": {}})


def test_upload_image_posts_multipart_and_returns_descriptor(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"reference-image-bytes")
    response = {"name": "reference.png", "subfolder": "anime-recap", "type": "input"}

    with patch(
        "anime_recap.images.comfyui.urlopen",
        return_value=FakeResponse(response),
    ) as call:
        uploaded = client.upload_image(reference)

    request = call.call_args.args[0]
    assert request.full_url == "http://localhost:8188/upload/image"
    assert request.get_method() == "POST"
    assert request.headers["Content-type"].startswith("multipart/form-data; boundary=")
    assert b'name="image"; filename="reference.png"' in request.data
    assert b'name="type"' in request.data
    assert b"input" in request.data
    assert b"reference-image-bytes" in request.data
    assert uploaded == response


def test_upload_image_rejects_oversized_file_before_network_call(tmp_path):
    client = ComfyUIClient("http://localhost:8188", max_upload_bytes=4)
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"12345")

    with (
        patch("anime_recap.images.comfyui.urlopen") as call,
        pytest.raises(ComfyUIError, match="exceeds configured limit"),
    ):
        client.upload_image(reference)

    call.assert_not_called()


def test_upload_image_rejects_unsafe_subfolder(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    reference = tmp_path / "reference.png"
    reference.write_bytes(b"image")

    with pytest.raises(ValueError, match="safe relative path"):
        client.upload_image(reference, subfolder="../outside")


def test_download_image_saves_comfyui_output(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    payload = b"\x89PNG\r\n\x1a\nsmall-image-payload"
    with patch("anime_recap.images.comfyui.urlopen", return_value=FakeResponse(payload)) as call:
        destination = client.download_image(
            {"filename": "scene.png", "subfolder": "output", "type": "output"},
            tmp_path / "scene.png",
        )
    assert destination.read_bytes() == payload
    assert "filename=scene.png" in call.call_args.args[0].full_url


def test_download_image_rejects_oversized_response_without_writing(tmp_path):
    client = ComfyUIClient("http://localhost:8188", max_download_bytes=8)
    destination = tmp_path / "scene.png"
    with (
        patch(
            "anime_recap.images.comfyui.urlopen",
            return_value=FakeResponse(b"\x89PNG\r\n\x1a\nX"),
        ) as call,
        pytest.raises(ComfyUIError, match="exceeds configured limit"),
    ):
        client.download_image(
            {"filename": "scene.png", "subfolder": "", "type": "output"},
            destination,
        )
    assert call.return_value.payload == b"\x89PNG\r\n\x1a\nX"
    assert not destination.exists()


def test_download_image_accepts_response_at_exact_limit(tmp_path):
    client = ComfyUIClient("http://localhost:8188", max_download_bytes=8)
    with patch(
        "anime_recap.images.comfyui.urlopen",
        return_value=FakeResponse(b"\x89PNG\r\n\x1a\n"),
    ) as call:
        destination = client.download_image(
            {"filename": "scene.png", "subfolder": "", "type": "output"},
            tmp_path / "scene.png",
        )
    assert destination.read_bytes() == b"\x89PNG\r\n\x1a\n"
    assert "subfolder=" in call.call_args.args[0].full_url



def test_download_image_rejects_literal_escaped_png_header(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    destination = tmp_path / "scene.png"
    # These are literal backslash sequences, not the binary PNG signature.
    payload = b"\\\\x89PNG\\\\r\\\\n\\\\x1a\\\\n"
    with (
        patch("anime_recap.images.comfyui.urlopen", return_value=FakeResponse(payload)),
        pytest.raises(ComfyUIError, match="not a supported PNG, JPEG or WebP image"),
    ):
        client.download_image(
            {"filename": "scene.png", "subfolder": "", "type": "output"}, destination
        )
    assert not destination.exists()


def test_download_image_rejects_non_image_payload_before_writing(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    destination = tmp_path / "scene.png"
    with (
        patch("anime_recap.images.comfyui.urlopen", return_value=FakeResponse(b"not-an-image")),
        pytest.raises(ComfyUIError, match="not a supported PNG, JPEG or WebP image"),
    ):
        client.download_image(
            {"filename": "scene.png", "subfolder": "", "type": "output"}, destination
        )
    assert not destination.exists()


def test_download_image_rejects_empty_response(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    with (
        patch("anime_recap.images.comfyui.urlopen", return_value=FakeResponse(b"")),
        pytest.raises(ComfyUIError, match="empty image"),
    ):
        client.download_image(
            {"filename": "scene.png", "subfolder": "", "type": "output"},
            tmp_path / "scene.png",
        )


def test_download_image_rejects_non_object_descriptor(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    with pytest.raises(TypeError, match="descriptor must be an object"):
        client.download_image(None, tmp_path / "scene.png")


def test_download_image_rejects_blank_descriptor_fields(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    with pytest.raises(ValueError, match="non-empty"):
        client.download_image(
            {"filename": " ", "subfolder": "", "type": "output"},
            tmp_path / "scene.png",
        )


def test_download_image_rejects_non_string_subfolder(tmp_path):
    client = ComfyUIClient("http://localhost:8188")
    with pytest.raises(ValueError, match="string subfolder"):
        client.download_image(
            {"filename": "scene.png", "subfolder": None, "type": "output"},
            tmp_path / "scene.png",
        )


def test_wait_for_completion_returns_successful_outputs(monkeypatch):
    client = ComfyUIClient("http://localhost:8188")
    record = {"outputs": {"1": {"images": [{"filename": "scene.png"}]}},
              "status": {"status_str": "success", "completed": True}}
    monkeypatch.setattr(client, "get_history", lambda _prompt_id: {"abc": record})
    assert client.wait_for_completion("abc") == record


def test_wait_for_completion_fails_immediately_on_execution_error(monkeypatch):
    client = ComfyUIClient("http://localhost:8188")
    record = {
        "outputs": {},
        "status": {
            "status_str": "error",
            "completed": False,
            "messages": [
                ["execution_error", {
                    "exception_type": "MissingModelError",
                    "exception_message": "Checkpoint not found",
                }]
            ],
        },
    }
    monkeypatch.setattr(client, "get_history", lambda _prompt_id: {"abc": record})
    monkeypatch.setattr(
        "anime_recap.images.comfyui.time.sleep",
        lambda _seconds: pytest.fail("failed workflows must not keep polling"),
    )
    with pytest.raises(ComfyUIError, match="workflow abc failed.*Checkpoint not found"):
        client.wait_for_completion("abc")


def test_wait_for_completion_rejects_completed_workflow_without_outputs(monkeypatch):
    client = ComfyUIClient("http://localhost:8188")
    record = {"outputs": {}, "status": {"status_str": "success", "completed": True}}
    monkeypatch.setattr(client, "get_history", lambda _prompt_id: {"abc": record})
    with pytest.raises(ComfyUIError, match="completed without outputs"):
        client.wait_for_completion("abc")
