# suq_multitool

A single-window toolbox for transfer.it, MEGA, Gofile, Archive.org, TitanCloud
and YouTube downloads. One portable exe — no installer, no Python needed.

**Current version: 1.4.2** · [Download](https://github.com/SuqGit/suq-multitool/releases/latest) ·
[Update feed](version.json)

---

## Quick start

1. Download `suq_multitool.exe` from the [latest release](https://github.com/SuqGit/suq-multitool/releases/latest).
2. Put it in its own folder and double-click it.

First run downloads yt-dlp and ffmpeg into a `tools\` subfolder automatically
(or click **Install tools** on the yt-dlp tab). Tool installs fall back to
curl/PowerShell when certificate validation fails, so they work on machines
with broken CA stores.

> **SmartScreen?** The exe is unsigned — click *More info* → *Run anyway*.

## Tabs

### yt-dlp
- YouTube videos, playlists and channels
- **Playlist picker** — paste a playlist URL, tick individual videos; a
  download archive skips what's already been fetched
- **Format preview** — list available resolutions/codecs before downloading
- Format memory (remembers your last choice), subtitles (srt), mp3 export
- Custom output template, e.g. `%uploader/%(title)s`

### Transfer.it
- Decrypts and downloads transfer.it shares straight from MEGA's CDN
- **Multi-file selection** — pick exactly which files to take
- Parallel connections, speed limit, files-at-once — all remembered between runs
- **Resume** — interrupted downloads continue from where they stopped

### Upload
- Upload files to transfer.it with progress, resume and error logging

### Links
An index of every link the tool has seen:
- **90-day countdown** with expiry warnings (⚠ under 7 days, red when expired)
- **Status column** — `downloaded` vs `listed`, plus a History view (downloads only)
- Search + Kind/Service filters
- **Bulk re-check** — re-verify links in parallel, flags dead ones
- **Duplicates** — finds same-name/same-size entries
- **Export/Import** as CSV
- **.suqp packs** — select links, add a note, save as one portable file;
  importing shows a preview and skips duplicates
- **Resume scan** — finds every interrupted download (`.part.json`) on disk
  and resumes them
- **Batch rename** — pattern tokens `{name} {ext} {n} {show} {date}`,
  find/replace, live preview

### MEGA
Browse and download public MEGA links and folders.

### Gofile
Browse and download Gofile folders — account token or guest access.

### TitanCloud
Work in progress — pack support is being built and tested.

### Archive.org
Download from Archive.org.

### Settings
- Light/dark theme + 8 accent colors (re-tints the whole app instantly)
- **Sleep guard** — keeps the PC awake during transfers
- **Tray mode** — close button minimises to the system tray
- **Session report** — on close: files, data moved, average speed, failures
- **Updates** — version, feed status and an **Update now** button (see below)

## App-wide features

- **Mini mode** — compact always-on-top bar with live status + progress
- **Toasts** — small corner notifications on finish/fail, never blocking
- **Keyboard-friendly tables** — multi-select with Ctrl+click
- All settings persist in `.settings.json` next to the exe

## Auto-update

On launch the app quietly checks `version.json` in this repo. When a newer
version exists you get a toast and the **Update now** button on the Settings
tab downloads it, verifies it, swaps the exe and relaunches — no browser,
no manual copying.

**Releasing:** upload a new exe as a GitHub release, then bump `"version"`
in `version.json`. The download URL never changes — it always follows the
latest release.

## Your data

Everything (settings, links index, tools) is stored **next to the exe**.
To move PCs, copy the whole folder.

Donations:
https://ko-fi.com/suq
or dm @_suq on discord
---

*Built with Python + tkinter, packaged with PyInstaller.*

## 1.4.2 patch notes

**Tabs**
- Draggable tabs: grab any tab with the mouse and drop it where you want (reorder works live while dragging).
- Reorder buttons (left/right) as an alternative to dragging.
- **+** opens an extra tab of the current tool (e.g. three Upload tabs, each independent).
- **-** closes the current tab (the last tab can't be closed).
- **Reset** button: destroys extra tabs and restores the default nine in order; original tabs keep their contents.

**Updates**
- The Update button now reacts immediately and shows live progress (Downloading / Verifying / Installing / Relaunching).
- Update failures show a clear error dialog instead of failing silently.
- Version inside the exe now matches the release (1.4.2).

**Fixes**
- Closing the app really closes it now: the tray icon is stopped and the process exits — no more ghost entry in Task Manager.
- Tab status icons (busy / done / failed) survive tab moves, duplicates and closes.

**Look**
- App icon everywhere: exe file, window title bar, and system tray (blue S + up/down arrows).
