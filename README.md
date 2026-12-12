# Open WebUI Pyodide File Exporter

An Open WebUI Tool that copies a file created in the browser-based Pyodide environment into the current user's Open WebUI file storage and returns a download link.

**Open WebUI project page:** [Pyodide File Exporter](https://openwebui.com/posts/pyodide_file_exporter_9f5ccb0f) · **GitHub:** [linbanana/open-webui-pyodide-file-exporter](https://github.com/linbanana/open-webui-pyodide-file-exporter)

## How it works

1. The code interpreter creates a file directly under `/mnt/uploads/`.
2. `display_pyodide_file` uses Open WebUI's `__event_call__` channel to ask the current Pyodide session to read that file as bytes.
3. The Tool transfers the bytes to the Open WebUI server, validates the filename and size, stores the file through Open WebUI's upload handler, and returns an authenticated download link.

The file's Base64 data is used only for the browser-to-server transfer. It is not included in the Tool result sent back to the model. No Open WebUI frontend patch is required.

## Requirements

- Open WebUI with the Pyodide Code Interpreter enabled for the chat.
- An active chat session with the Pyodide event channel available.
- The requested file must exist directly under `/mnt/uploads/` in that Pyodide session.

## Compatibility

- **Tested version:** Open WebUI v0.14.0 (test environment).
- **API reference version:** Open WebUI v0.14.0 (source reviewed).
- Compatibility with other versions has not been verified.

## Installation

1. In Open WebUI, open **Workspace → Tools** and create a Tool.
2. Paste the contents of [`tool.py`](tool.py) and save it.
3. Enable the Tool for the model that has Code Interpreter enabled.

The Tool uses Open WebUI's bundled FastAPI and file-upload handler; it does not require extra Python packages.

## Usage

Ask the model to save the generated file under `/mnt/uploads/`, then have it call `display_pyodide_file` with the exact filename. For example:

> Create the Word document at `/mnt/uploads/report.docx`. After it is created, call `display_pyodide_file` with `filename="report.docx"` and include the returned download link.

The Tool returns a link with `attachment=true`, so the browser downloads the file using its original filename.

## Limits and security

- One file per call; subdirectories and path components are rejected.
- Maximum file size: **10 MiB**. The bytes are Base64-encoded during the Pyodide event transfer, so larger files need a separately tested transfer strategy.
- The Tool can export any file available to the current Pyodide session under `/mnt/uploads/`, including files mounted there from chat uploads. It does not distinguish generated files from uploaded files.
- The exported copy is stored as an Open WebUI file owned by the current user. Access to the download endpoint remains subject to Open WebUI authentication and file access checks.

## Validation status

The Tool source passed a Python syntax check and whitespace checks. The live integration test was completed in an Open WebUI v0.14.0 test environment.

## Open WebUI source references

- [`execute_code` uses `__event_call__` with `execute:python`](https://github.com/open-webui/open-webui/blob/v0.14.0/backend/open_webui/tools/builtin.py)
- [File upload handler and authenticated download route](https://github.com/open-webui/open-webui/blob/v0.14.0/backend/open_webui/routers/files.py)
