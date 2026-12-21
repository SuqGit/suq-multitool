# suq_multitool

A single-file toolbox for transfer.it, MEGA, Gofile, Archive.org and YouTube
downloads — one window, no installer, no Python needed.

## Get started

1. Download **suq_multitool.exe** from the releases below (pick the newest version).
2. Put it in its own folder (e.g. `C:\Tools\suq_multitool\`) and double-click it.

That's it. On first use it downloads yt-dlp and ffmpeg into a `tools\`
subfolder automatically (or click **Install tools** on the yt-dlp tab).

> **SmartScreen warning?** The exe is unsigned. Click *More info* → *Run anyway*.

## What's inside

| Tab | Does |
|---|---|
| **yt-dlp** | Download YouTube videos/playlists/channels. Format picker, subtitles, custom output template, playlist per-video picker, format preview, mp3 export. |
| **Transfer.it** | Decrypt and download transfer.it shares (MEGA CDN). Multi-file picker, parallel connections, speed limit, resume. |
| **Upload** | Upload files to transfer.it with progress and resume. |
| **Links** | An index of every link you've seen: 90-day countdown, expiry warnings, search/filter, duplicate detection, bulk re-check, CSV export/import, .suqp packs (portable link bundles), resume scan, batch rename. |
| **Mega** | Browse and download public MEGA links/folders. |
| **Gofile** | Browse and download Gofile folders (token + guest). |
| **Archive.org** | Download from Archive.org. |
| **Settings** | Theme (light/dark), accent color, sleep guard, tray mode, session report. |

Other niceties: **mini mode** (compact always-on-top bar), **toast
notifications**, **session report** on close, and it keeps the PC awake
during big transfers.

## Your data lives next to the exe

Settings, the links index and `tools\` are saved in the same folder as
`suq_multitool.exe`. To move to another PC, copy the **whole folder**, not
just the exe.

## Updating

Download the newer exe from the releases page and replace the old one (the
app will do this for you automatically once the in-app updater is enabled).

---

*Built with Python + tkinter, packaged with PyInstaller.*
