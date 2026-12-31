# Development

## Set up and test

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\python DropFlow.pyw --selftest
```

Use `.venv/bin/python` on Linux. The tests use temporary settings and never touch your own.

## Code

| File | Job |
| --- | --- |
| `DropFlow.pyw` | Starts the app |
| `engine.py`, `media_converter.py`, `office_converter.py` | Conversions, with no interface code |
| `batch_jobs.py`, `output_policy.py` | Running several files, and choosing safe output names |
| `compress_preview.py` | Before/after compression samples |
| `watermark.py` | Text watermarks for PDFs and images |
| `paper_scan.py` | Finding, straightening and cleaning paper in photos |
| `rename_files.py`, `undo.py` | Bulk rename, and undo for finished jobs |
| `phone_share.py` | The local phone server (standard library only) |
| `pdf_lock.py` | Lets only one thread use MuPDF at a time |
| `dropflow_ui/` | Window, pages, themes and new text |
| `i18n.py`, `dropflow_ui/strings.py` | English and Arabic text |

Conversions run on a worker thread and reach the interface through Qt signals. Any new code that uses PyMuPDF must hold `PDF_LOCK`.

## Build a Windows release

1. Install Python 3.12 and Inno Setup 6.
2. Set the version in `engine.py`, `build.ps1` and `installer/DropFlow-Setup.iss`.
3. Double-click `build-release.bat`. It runs the tests, builds and checks the app, and fills the `release` folder. If only the installer step needs repeating, use `build-installer.bat`.
4. Create a GitHub release with a tag such as `v4.1.0` and attach the files from `release`. The app's update check reads the latest release tag.
