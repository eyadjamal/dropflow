The biggest DropFlow update so far: a new, simpler app that also talks to your phone. Everything still runs on your computer.

## What's new since 3.4.0

- **A new, simpler app.** One window with plain-language actions. Drop files, pick what you want, press Start.
- **Phone.** Scan a QR code to send files to your phone or bring photos and files back. No app, cable or account.
- **See before you compress.** The real size and a zoomed before/after for PDFs and images.
- **Nine themes**, including Glass, and a full right-to-left Arabic layout.
- **Fixed:** files that need no change in a mixed selection are no longer marked as failed.

## Good to know

- The floating drop zone is gone. **Ctrl+Shift+D** now opens the main window.
- This release is for Windows. On Linux, run it [from source](https://github.com/eyadjamal/dropflow/blob/main/LINUX.md) or stay on [3.4.0](https://github.com/eyadjamal/dropflow/releases/tag/v3.4.0).

## Which file do I need?

| File | For |
| --- | --- |
| `DropFlow-Setup-4.0.0.exe` | Most people. Replaces an older version and keeps your settings. |
| `DropFlow-4.0.0-Windows-Portable.zip` | Use without installing. Extract it all into a short path such as `C:\DropFlow`. |
| `SHA256SUMS.txt` | Checking your download |
| `ffmpeg-7.1.tar.xz` | Source code of the bundled FFmpeg, required by its license. You don't need it. |

DropFlow is not signed yet, so Windows SmartScreen may show a warning. For the phone page, both devices must be on the same network; if Windows asks, allow DropFlow on private networks.

[Full changelog](https://github.com/eyadjamal/dropflow/blob/main/CHANGELOG.md)
