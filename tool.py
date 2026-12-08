"""
title: Pyodide File Exporter
author: linbanana
version: 0.1.0
description: Export a file from the current browser Pyodide session as an Open WebUI download.
"""

# GitHub profile: https://github.com/linbanana

import base64
import binascii
import io
import json
import mimetypes
import uuid

from fastapi import Request, UploadFile


class Tools:
    async def display_pyodide_file(
        self,
        filename: str,
        __event_call__=None,
        __request__: Request = None,
        __user__: dict = None,
        __metadata__: dict = None,
    ) -> str:
        """Export a generated file from /mnt/uploads/ as an authenticated download link.

        Call this after the Pyodide code interpreter has created the file and its exact
        filename is known. The file must be directly inside /mnt/uploads/ and no larger
        than 10 MiB.

        :param filename: Exact filename in the current Pyodide /mnt/uploads/ directory.
        """
        if (
            not filename
            or filename in {".", ".."}
            or "/" in filename
            or "\\" in filename
            or "\x00" in filename
            or any(ord(character) < 32 for character in filename)
        ):
            return "Invalid filename. Provide one filename directly under /mnt/uploads/."

        if __event_call__ is None:
            return "The browser Pyodide event channel is unavailable in this call."

        if __request__ is None or not isinstance(__user__, dict) or not __user__.get("id"):
            return "Open WebUI request or user context is unavailable."

        metadata = __metadata__ if isinstance(__metadata__, dict) else {}
        session_id = metadata.get("session_id")
        if not session_id:
            return "The current Pyodide session is unavailable."

        max_file_size = 10 * 1024 * 1024
        pyodide_path = f"/mnt/uploads/{filename}"
        code = f"""
import base64
import json
import os

path = {pyodide_path!r}
max_file_size = {max_file_size}
if not os.path.isfile(path):
    raise FileNotFoundError(path)
if os.path.getsize(path) > max_file_size:
    raise ValueError("File exceeds the export size limit.")
with open(path, "rb") as source:
    content = source.read(max_file_size + 1)
if len(content) > max_file_size:
    raise ValueError("File exceeds the export size limit.")
print(json.dumps({{
    "filename": os.path.basename(path),
    "size": len(content),
    "content_base64": base64.b64encode(content).decode("ascii"),
}}, separators=(",", ":")))
"""

        output = await __event_call__(
            {
                "type": "execute:python",
                "data": {
                    "id": str(uuid.uuid4()),
                    "code": code,
                    "session_id": session_id,
                    "files": [],
                },
            }
        )

        if not isinstance(output, dict):
            return "Pyodide returned an unexpected response."

        stdout = output.get("stdout")
        if not isinstance(stdout, str) or not stdout.strip():
            return f"Could not read {filename} from the current Pyodide session."

        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            return f"Pyodide returned invalid file data for {filename}."

        if not isinstance(payload, dict) or payload.get("filename") != filename:
            return f"Pyodide returned invalid file data for {filename}."

        file_size = payload.get("size")
        encoded_content = payload.get("content_base64")
        if (
            type(file_size) is not int
            or file_size < 0
            or file_size > max_file_size
            or not isinstance(encoded_content, str)
        ):
            return f"Pyodide returned invalid file data for {filename}."

        try:
            content = base64.b64decode(encoded_content, validate=True)
        except (binascii.Error, ValueError):
            return f"Pyodide returned invalid binary data for {filename}."

        if len(content) != file_size:
            return f"Pyodide returned incomplete file data for {filename}."

        from open_webui.models.users import Users
        from open_webui.routers.files import upload_file_handler

        user = await Users.get_user_by_id(__user__["id"])
        if not user:
            return "The current Open WebUI user could not be found."

        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        file_item = await upload_file_handler(
            __request__,
            file=UploadFile(
                file=io.BytesIO(content),
                filename=filename,
                headers={"content-type": content_type},
            ),
            metadata={"source": "Pyodide File Exporter"},
            process=False,
            user=user,
        )

        file_id = getattr(file_item, "id", None)
        if not file_id:
            return f"Open WebUI could not store {filename}."

        download_url = str(
            __request__.app.url_path_for("get_file_content_by_id", id=file_id)
        )
        download_url = f"{download_url}?attachment=true"
        link_filename = (
            filename.replace("\\", "\\\\")
            .replace("[", "\\[")
            .replace("]", "\\]")
        )
        return f"已匯出檔案：[{link_filename}]({download_url})"
