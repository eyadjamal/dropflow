<p align="center"><img src="dropflow.png" width="96" alt="DropFlow logo"></p>
<h1 align="center">DropFlow</h1>
<p align="center">Drop files, pick what you want, done.<br>Convert documents, images and video, organize PDFs, and move files to and from your phone. Everything runs on your computer.</p>

<p align="center">
<a href="https://github.com/eyadjamal/dropflow/releases/download/v4.0.1/DropFlow-Setup-4.0.1.exe"><img src="https://img.shields.io/badge/Download_for_Windows-Installer-5944d6?style=for-the-badge" alt="Download for Windows"></a>
</p>
<p align="center">
<a href="https://github.com/eyadjamal/dropflow/releases/download/v4.0.1/DropFlow-4.0.1-Windows-Portable.zip">Portable ZIP</a> · <a href="https://github.com/eyadjamal/dropflow/releases/tag/v4.0.1">Release notes</a> · <a href="LINUX.md">Linux</a> · <a href="README.ar.md">العربية</a>
</p>

![Choosing an action for a PDF](screenshots/actions.png)

## What's new in 4.0

- **A new, simpler app.** One window with plain-language actions. Advanced settings wait under "More options".
- **Phone.** Scan a QR code to send files to your phone or bring photos and files back. No app, cable or account.
- **See before you compress.** The real size and a zoomed before/after for PDFs and images.
- **Nine themes**, including Glass, and a full right-to-left Arabic layout.

Everything that changed is in the [changelog](CHANGELOG.md).

## What it does

| Files | Tasks |
| --- | --- |
| PDF | Organize pages, merge, compress, split, export as images, make scans searchable, get the text |
| PNG, JPG, WebP, BMP, TIFF, GIF | Convert, compress, combine into a PDF or animated GIF, read the text |
| Word, PowerPoint, Excel, TXT, CSV, JSON | Convert to PDF and other document formats |
| Video and audio | Compress, convert, save the audio |
| ZIP and RAR | Extract, including password-protected files, and pack into ZIP |

Your originals are never changed, and existing files are never overwritten. HEIC images are not supported.

## Screenshots

| Compression preview | Phone |
| --- | --- |
| ![Before and after comparison of a compressed floor plan](screenshots/compress.png) | ![QR code with received files](screenshots/phone.png) |
| **Organize pages** | **Themes and settings** |
| ![PDF page thumbnails](screenshots/organize.png) | ![Theme choices](screenshots/themes.png) |
| **Glass** | **Arabic** |
| ![Glass theme](screenshots/glass.png) | ![Arabic right-to-left layout](screenshots/arabic.png) |

<details><summary>What the phone shows</summary>
<img src="screenshots/phone-page.png" width="320" alt="Phone page with files to download and upload buttons">
</details>

## Install on Windows

You need 64-bit Windows 10 (version 1809 or newer) or Windows 11.

- **Installer:** run `DropFlow-Setup-4.0.1.exe`. It installs for your user only, replaces an older DropFlow and keeps your settings.
- **Portable:** extract the whole ZIP into a short path such as `C:\DropFlow`, then run `DropFlow.exe`. Keep the `_internal` folder next to it.

DropFlow is not signed yet, so Windows SmartScreen may show a warning. You can compare your download with `SHA256SUMS.txt` on the release page.

DropFlow stays in the system tray. Press **Ctrl+Shift+D** to open it from anywhere; you can change the shortcut in Settings.

### Optional helper programs

- **LibreOffice** gives the best results for Word, PowerPoint and Excel files.
- **Tesseract** is needed to read text from scans and images. Install the languages you use.
- **7-Zip or UnRAR** is needed for RAR files.

FFmpeg for video and audio is included.

## How the phone page is protected

The page works only while sharing is on, only on your local network, and stops after 15 minutes without activity. Each session has a new random link. A phone can download only the files you chose and can only add new files to `Downloads\DropFlow`. The transfer uses plain HTTP, so use it on a network you trust. If your phone can't open the page, allow DropFlow for private networks in Windows Firewall.

## Run from source

On Windows, install Python 3.12 and double-click `run-from-source.bat`. For Linux, see [LINUX.md](LINUX.md). To work on the code or build a release, see [DEVELOPMENT.md](DEVELOPMENT.md).

## Privacy and license

Files are processed on your computer. There is no account, upload or telemetry. The optional daily update check contacts the GitHub releases API, and an update is downloaded only when you press **Update now**. Recent jobs store file locations only, and you can clear them or turn them off.

[AGPL-3.0](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.txt)
