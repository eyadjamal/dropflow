# Changelog

## 4.1.0

### New

- Watermark for PDFs and images: any text, live preview, four positions, size, strength and color. Each page is measured by itself.
- Phone scanner: photograph several sheets, accept or retake each one, then get one clean PDF. Corners can be adjusted on the computer. Photos already on the computer work too.
- Combine Word, Excel, PowerPoint, text, images and PDFs into one PDF.
- Bulk rename with numbers, photo dates or word replacement, and a preview of every name.
- Undo after a job, with Ctrl+Z or later from Recent. New files go to the Recycle Bin.
- Mini mode: a small drop square above other windows.

### Improved

- Chosen files appear as thumbnails with size and page count. Drag to reorder, or remove one.
- "Continue with result" uses the new files as the next input.
- The window opens where you left it.
- Sliders fill from the correct side in Arabic, and drop-down lists show an arrow.

## 4.0.1

- New app icon, with a simplified version for the taskbar and tray.
- One-click updates: DropFlow checks once a day, tells you about a new version and installs it when you agree.
- New setting: keep DropFlow on top of other windows.

## 4.0.0

Changes since 3.4.0.

### New

- New PySide6 interface: one window, plain-language actions, quality choices and a "More options" section.
- Phone page: scan a QR code to download files on a phone, or send photos and files from the phone to the computer.
- Before/after preview with real sizes when compressing PDFs and images.
- Nine themes: System, Glass, Midnight, Light, Ocean, Forest, Rose, Sepia and High contrast.
- Full right-to-left Arabic layout, and an Arabic installer.

### Improved

- Files that need no change in a mixed selection are skipped instead of reported as failed.
- Files dropped during a running job show a clear message.
- The installer replaces older versions, keeps settings and lists DropFlow only once in the installed apps.
- The conversion engine is separate from the interface, with new tests for every conversion menu.
- FFmpeg and Qt license texts are included with the app.

### Changed

- The floating quick drop zone is gone. The shortcut now opens the main window.
- Custom accent colors and the Slate theme are no longer offered in Settings.
- Linux runs from source in this version. The packaged Linux app remains in 3.4.0.

## 3.4.0

- Refreshed Windows workspace colors, pointer lighting and opening transition.

- Shared Windows/Linux workspace, first-launch onboarding and direct workspace shortcuts.
- Bounded local recent activity with reusable inputs, output-folder actions and privacy controls.
- Intent-aware English/Arabic action search, debounce, keyboard navigation and stable scrolling.
- Bounded asynchronous thumbnail worker with cache invalidation and safe widget lifecycle.
- Live batch counts, stable result details, meaningful failure/cancellation headings and next actions.
- Refined dark/light tables and cards, platform fonts and Linux action/output scrolling.


- Added Linux runtime support alongside Windows.
- Added a Linux control window, optional tray, X11 shortcuts and Wayland shortcut guidance.
- Added per-user Linux installer, application launcher, autostart and optional Nautilus/Dolphin actions.
- Isolated platform paths, process termination, output opening and desktop integration in platform_runtime.py.
- Added Linux font/theme fallbacks and portable media/Office subprocess handling.
- Added cross-platform CI and native GUI workflow checks.


## 3.3.0

This release consolidates the work developed in this session under the requested public version 3.3.0.

- Grouped action menu, favorites and usage ranking.
- Quality presets and expandable advanced controls.
- Structured per-file results, errors, output paths and retry.
- Saved conversion/output presets with update and deletion.
- Output folders, filename patterns, collision protection and output actions.
- Visual PDF organizer: reorder, rotate, delete, add PDFs, undo and preview.
- Refreshed dark/light layouts, typography, cards, selection/focus states and native controls.
- Arabic labels and RTL form alignment; keyboard/scaling checks.
- Module boundaries and architecture/design documentation.
- HEIC/HEIF image support, codec imports and packaging dependency removed.
- Tests and Windows CI updated for supported formats.
