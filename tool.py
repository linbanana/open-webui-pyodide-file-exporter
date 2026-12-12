"""
title: Pyodide File Exporter
author: linbanana
version: 0.2.0
description: Export a Pyodide file, attach it to the current Open WebUI chat, and return a download link.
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
        __chat_id__: str = None,
        __message_id__: str = None,
        __event_emitter__=None,
    ) -> str:
        """Export a Pyodide file, attach it to the current saved chat, and return a download link.

        Call this after the Pyodide code interpreter has created the file and its exact
        filename is known. The file must be directly inside /mnt/uploads/ and no larger
        than 10 MiB. When chat context is available, the file is attached to the current
        assistant message and linked to the chat so shared-chat viewers can access it.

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

        def export_result(
            status: str,
            message: str,
            *,
            attachment_saved: bool = False,
            share_access_saved: bool = False,
            **extra,
        ) -> str:
            result = {
                "status": status,
                "file_id": file_id,
                "display_path": file_id,
                "filename": filename,
                "attachment_saved": attachment_saved,
                "share_access_saved": share_access_saved,
                "download_url": download_url,
                "message": message,
                **extra,
            }
            return (
                json.dumps(result, ensure_ascii=False)
                + f"\n\n備用下載連結：[{link_filename}]({download_url})"
            )

        metadata = __metadata__ if isinstance(__metadata__, dict) else {}
        chat_id = __chat_id__ or metadata.get("chat_id")
        if not chat_id or not __message_id__:
            return export_result(
                "uploaded_only",
                "The file was uploaded, but a saved chat and assistant message were not available for attachment. Call display_file with display_path to show it; use the download link as a fallback.",
            )

        from open_webui.utils.chat_id import is_saved_chat_id

        if not is_saved_chat_id(chat_id):
            return export_result(
                "uploaded_only",
                "The file was uploaded, but this is not a saved chat, so it could not be attached to chat history. Call display_file with display_path to show it; use the download link as a fallback.",
            )

        from open_webui.models.chats import Chats

        attachment = {
            "type": "file",
            "id": file_id,
            "url": file_id,
            "name": filename,
            "filename": filename,
            "content_type": content_type,
            "size": file_size,
        }

        try:
            chat_files = await Chats.add_message_files_by_id_and_message_id(
                chat_id,
                __message_id__,
                [attachment],
            )
        except Exception as error:
            return export_result(
                "partial_success",
                f"The file was uploaded, but chat attachment failed ({type(error).__name__}). Call display_file with display_path to show it; use the download link as a fallback.",
            )

        if not isinstance(chat_files, list) or not any(
            isinstance(item, dict) and item.get("id") == file_id
            for item in chat_files
        ):
            return export_result(
                "partial_success",
                "The file was uploaded, but Open WebUI did not confirm the chat attachment. Call display_file with display_path to show it; use the download link as a fallback.",
            )

        event_error = None
        if __event_emitter__:
            try:
                await __event_emitter__(
                    {
                        "type": "chat:message:files",
                        "data": {"files": chat_files},
                    }
                )
            except Exception as error:
                event_error = type(error).__name__

        try:
            chat_file_records = await Chats.insert_chat_files(
                chat_id,
                __message_id__,
                [file_id],
                __user__["id"],
            )
        except Exception as error:
            return export_result(
                "partial_success",
                f"The file is attached to this chat, but its shared-chat access link could not be saved ({type(error).__name__}). Shared viewers may not be able to open it. Call display_file with display_path to show it; use the download link as a fallback.",
                attachment_saved=True,
                display_event_error=event_error,
            )

        if not isinstance(chat_file_records, list) or not any(
            getattr(item, "file_id", None) == file_id
            for item in chat_file_records
        ):
            return export_result(
                "partial_success",
                "The file is attached to this chat, but Open WebUI did not confirm its shared-chat access link. Shared viewers may not be able to open it. Call display_file with display_path to show it; use the download link as a fallback.",
                attachment_saved=True,
                display_event_error=event_error,
            )

        return export_result(
            "success",
            "The file is attached to this chat and linked for shared-chat access. Create or refresh the shared-chat link after attaching so recipients can see the file. Call display_file with display_path to show it.",
            attachment_saved=True,
            share_access_saved=True,
            display_event_error=event_error,
        )
