"""Small standard-library client for a user-managed ComfyUI server."""
from __future__ import annotations

import json
import mimetypes
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class ComfyUIError(RuntimeError):
    """Raised when ComfyUI rejects a request or cannot be reached."""


class ComfyUIClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 30.0,
        max_download_bytes: int = 50 * 1024 * 1024,
        max_upload_bytes: int = 50 * 1024 * 1024,
    ) -> None:
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("ComfyUI URL must use http:// or https://")
        if timeout <= 0:
            raise ValueError("Timeout must be positive")
        if (
            not isinstance(max_download_bytes, int)
            or isinstance(max_download_bytes, bool)
            or max_download_bytes <= 0
        ):
            raise ValueError("Maximum image download size must be positive")
        if (
            not isinstance(max_upload_bytes, int)
            or isinstance(max_upload_bytes, bool)
            or max_upload_bytes <= 0
        ):
            raise ValueError("Maximum reference upload size must be positive")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_download_bytes = max_download_bytes
        self.max_upload_bytes = max_upload_bytes

    def submit_workflow(self, workflow: dict[str, Any], client_id: str | None = None) -> str:
        if not isinstance(workflow, dict) or not workflow:
            raise ValueError("A non-empty ComfyUI workflow is required")
        payload: dict[str, Any] = {"prompt": workflow}
        if client_id:
            payload["client_id"] = client_id
        response = self._json_request("POST", "/prompt", payload)
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyUIError("ComfyUI response did not contain a prompt_id")
        return prompt_id

    def get_history(self, prompt_id: str) -> dict[str, Any]:
        if not prompt_id:
            raise ValueError("prompt_id must not be empty")
        return self._json_request("GET", f"/history/{prompt_id}")

    def wait_for_completion(
        self, prompt_id: str, timeout: float = 600.0, poll_interval: float = 2.0
    ) -> dict[str, Any]:
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("Timeout and poll interval must be positive")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            history = self.get_history(prompt_id)
            record = history.get(prompt_id)
            if isinstance(record, dict):
                status = record.get("status")
                status_str = (
                    status.get("status_str", "")
                    if isinstance(status, dict)
                    else ""
                )
                if not isinstance(status_str, str):
                    status_str = ""
                messages = status.get("messages", []) if isinstance(status, dict) else []
                if not isinstance(messages, list):
                    messages = []
                execution_error = any(
                    isinstance(message, (list, tuple))
                    and message
                    and message[0] == "execution_error"
                    for message in messages
                )
                if status_str.lower() in {"error", "failed"} or execution_error:
                    details: list[str] = []
                    for message in messages:
                        if (
                            isinstance(message, (list, tuple))
                            and len(message) > 1
                            and message[0] == "execution_error"
                            and isinstance(message[1], dict)
                        ):
                            for key in ("exception_type", "exception_message"):
                                value = message[1].get(key)
                                if isinstance(value, str) and value.strip():
                                    details.append(value.strip()[:200])
                    summary = " - ".join(details) or status_str or "execution_error"
                    raise ComfyUIError(
                        f"ComfyUI workflow {prompt_id} failed: {summary}"
                    )
                if record.get("outputs"):
                    return record
                if isinstance(status, dict) and status.get("completed") is True:
                    raise ComfyUIError(
                        f"ComfyUI workflow {prompt_id} completed without outputs"
                    )
            time.sleep(min(poll_interval, max(0.0, deadline - time.monotonic())))
        raise TimeoutError(f"ComfyUI workflow {prompt_id} did not finish in time")

    def upload_image(
        self, image_path: str | Path, subfolder: str = "anime-recap"
    ) -> dict[str, str]:
        """Upload a local reference image to ComfyUI's input folder."""
        source = Path(image_path)
        if not source.is_file():
            raise FileNotFoundError(source)
        if not isinstance(subfolder, str):
            raise TypeError("ComfyUI upload subfolder must be a string")
        if subfolder and (
            subfolder.startswith("/")
            or "\\" in subfolder
            or any(part in {"", ".", ".."} for part in subfolder.split("/"))
        ):
            raise ValueError("ComfyUI upload subfolder must be a safe relative path")
        filename = source.name
        if not filename or "\r" in filename or "\n" in filename:
            raise ValueError("Reference image filename is invalid")

        with source.open("rb") as image_file:
            image_data = image_file.read(self.max_upload_bytes + 1)
        if not image_data:
            raise ValueError("Reference image is empty")
        if len(image_data) > self.max_upload_bytes:
            raise ComfyUIError(
                "ComfyUI reference upload exceeds configured limit "
                f"({self.max_upload_bytes} bytes)"
            )

        boundary = "----AnimeRecapBot" + uuid.uuid4().hex
        body = bytearray()
        for field_name, value in (
            ("type", "input"),
            ("subfolder", subfolder),
            ("overwrite", "false"),
        ):
            body.extend(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{field_name}"\r\n\r\n'
                    f"{value}\r\n"
                ).encode()
            )

        safe_filename = filename.replace("\\", "\\\\").replace('"', '\\"')
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        body.extend(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="image"; filename="{safe_filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode()
        )
        body.extend(image_data)
        body.extend(f"\r\n--{boundary}--\r\n".encode("ascii"))

        request = Request(
            self.base_url + "/upload/image",
            data=bytes(body),
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                response_data = response.read(64 * 1024 + 1)
        except (HTTPError, URLError, TimeoutError) as exc:
            raise ComfyUIError(f"ComfyUI reference image upload failed: {exc}") from exc
        if len(response_data) > 64 * 1024:
            raise ComfyUIError("ComfyUI reference upload response is too large")
        try:
            result = json.loads(response_data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ComfyUIError("ComfyUI returned an invalid reference upload response") from exc
        if not isinstance(result, dict):
            raise ComfyUIError("ComfyUI reference upload response must be an object")
        name = result.get("name")
        returned_subfolder = result.get("subfolder")
        upload_type = result.get("type")
        if (
            not isinstance(name, str)
            or not name.strip()
            or Path(name).name != name
            or "\\" in name
            or not isinstance(returned_subfolder, str)
            or not isinstance(upload_type, str)
            or not upload_type.strip()
        ):
            raise ComfyUIError("ComfyUI reference upload response has invalid fields")
        return {"name": name, "subfolder": returned_subfolder, "type": upload_type}

    def download_image(self, image: dict[str, str], output_path: str | Path) -> Path:
        """Download one bounded-size image descriptor returned by ComfyUI history."""
        if not isinstance(image, dict):
            raise TypeError("Image descriptor must be an object")
        filename = image.get("filename")
        subfolder = image.get("subfolder")
        image_type = image.get("type")
        if (
            not isinstance(filename, str)
            or not filename.strip()
            or not isinstance(subfolder, str)
            or (bool(subfolder) and not subfolder.strip())
            or not isinstance(image_type, str)
            or not image_type.strip()
        ):
            raise ValueError(
                "Image descriptor must contain non-empty filename and type, "
                "and a string subfolder (which may be empty)"
            )
        query = urlencode(
            {"filename": filename, "subfolder": subfolder, "type": image_type}
        )
        request = Request(self.base_url + "/view?" + query, method="GET")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                # Read one byte beyond the configured cap so oversized responses
                # are rejected without buffering the entire server response.
                data = response.read(self.max_download_bytes + 1)
        except (HTTPError, URLError, TimeoutError) as exc:
            raise ComfyUIError(f"ComfyUI image download failed: {exc}") from exc
        if len(data) > self.max_download_bytes:
            raise ComfyUIError(
                "ComfyUI image download exceeds configured limit "
                f"({self.max_download_bytes} bytes)"
            )
        if not data:
            raise ComfyUIError("ComfyUI returned an empty image")
        is_png = data.startswith(b"\\x89PNG\\r\\n\\x1a\\n")
        is_jpeg = data.startswith(b"\\xff\\xd8\\xff")
        is_webp = len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        if not (is_png or is_jpeg or is_webp):
            raise ComfyUIError(
                "ComfyUI returned data that is not a supported PNG, JPEG or WebP image"
            )
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        return destination

    def _json_request(self, method: str, path: str, payload: dict[str, Any] | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ComfyUIError(f"ComfyUI request failed: {exc}") from exc
