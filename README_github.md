# suq_multitool

A single-window toolbox for transfer.it, MEGA, Gofile, Archive.org, TitanCloud
and YouTube downloads. One portable exe — no installer, no Python needed.

**Current version: 1.5.15** · [Download](https://github.com/SuqGit/suq-multitool/releases/latest)

> Docs updated: TitanCloud tab is now fully working (was "coming soon"), plus full walkthroughs for the 111477, Compress and Quick tabs.

---

## Quick start

1. Download `suq_multitool.exe` from the [latest release](https://github.com/SuqGit/suq-multitool/releases/latest).
2. Put it in its own folder and double-click it.

First run downloads yt-dlp and ffmpeg into a `tools\` subfolder automatically
(or click **Install tools** on the yt-dlp tab). Tool installs fall back to
curl/PowerShell when certificate validation fails, so they work on machines
with broken CA stores.

> **SmartScreen?** The exe is unsigned — click *More info* → *Run anyway*.
>
> **Antivirus flagging the single-file exe?** It's the usual PyInstaller false positive (`Wacatac!ml` / `ATRAPS.Gen` — ML guesses about the packed layout, not real malware). Use the **folder build** instead: `suq_multitool_onedir.zip` on the release page. Same app, unpacked — no overlay, no quarantine, nothing for the heuristics to flag.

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
Download titancloud.site/zfile/ shares — the anti-bot proof-of-work gate is solved automatically

### Archive.org
Download from Archive.org.

### Settings
- Light/dark theme + 8 accent colors (re-tints the whole app instantly)
- **Sleep guard** — keeps the PC awake during transfers
- **Tray mode** — close button minimises to the system tray
- **Session report** — on close: files, data moved, average speed, failures

## App-wide features

- **Mini mode** — compact always-on-top bar with live status + progress
- **Toasts** — small corner notifications on finish/fail, never blocking
- **Keyboard-friendly tables** — multi-select with Ctrl+click
- All settings persist in `.settings.json` next to the exe

## Updates

The app never phones home. When a new version is out it's announced on the
[releases page](https://github.com/SuqGit/suq-multitool/releases) — download
the new exe from there and run it. The download link below always points at
the newest release.

## Your data

Everything (settings, links index, tools) is stored **next to the exe**.
To move PCs, copy the whole folder.

Donations:
https://ko-fi.com/suq
or dm @_suq on discord
---

*Built with Python + tkinter, packaged with PyInstaller.*

---

## What every tab does (plain English)

Each tab below has a screenshot and a plain-English walkthrough.

---

### yt-dlp — download videos from YouTube, X (Twitter), Facebook and more

![yt-dlp tab](tabs/tab_ytdlp.png)

1. Click **Install tools** once (downloads the helper programs; only needed the first time).
2. Paste a video link in **Link**.
3. Pick a **Save to** folder (**Choose folder**).
4. **Format** = quality (Best video is fine). Tick **Subtitles** if you want captions.
5. **Folder template** = auto-organize files into folders, e.g. `%uploader%` puts each channel in its own folder. Leave empty to keep files flat.
6. Click **Download**. **List formats** previews what qualities exist. **Stop** cancels. **Open folder** shows the result.

Video saves as **.mkv**. Paste a playlist link to grab the whole playlist (it remembers what it already did).

---

### Transfer.it — download encrypted shares (the links that live on MEGA's servers)

![Transfer.it tab](tabs/tab_transferit.png)

1. Paste one or more transfer.it links in **Links** (one per line).
2. **Add folders** = where each download goes. **Only** = download just files whose name contains a word. **Password** = if the share has one.
3. **Files at once** = how many downloads run together. **Connections / file** = more = faster. **Speed limit** = 0 means no limit.
4. Click **List files** to see what's inside, **Pick files (all)** to choose exactly which files, then **Start download**.
5. The **Download queue** runs links in order — **Include / Skip** decides which links actually download; **Up / Down** reorders; **Remove** deletes from the queue.

Decryption and resume are automatic — if it stops, press Start again and it continues.

---

### Upload — share files with a link (90 days free)

![Upload tab](tabs/tab_upload.png)

1. **Files** or **Folders** = pick what to upload. **Remove** / **Clear** fix mistakes.
2. **Title**, **Sender email**, **Description** = optional info shown to downloaders.
3. **Password** = lock the share. **Expiry** = how long the link lives. **Connections** = Light uses less RAM; Heavy is faster on big files.
4. Click **Upload**, then **Copy link** when it finishes.

---

### Links — your personal link locker (never lose a link again)

![Links tab](tabs/tab_links.png)

Every link you download or scan with this app is saved here automatically, with its creation date and a 90-day countdown.

- **Search / Kind / Service** = find links fast. **History** = only things you actually downloaded.
- **Scan links** = check a whole folder of .part.json files and re-add them. **Re-check** = test which links are dead now.
- **Remove expired** = clean up dead links in one click. **Duplicates** = find the same link twice.
- **Export / Import** = save your link list as a file / load it back. **Pack... / Open pack** = bundle links into a portable .suqp file with a note.
- **Resume scan** = find interrupted downloads on disk and continue them. **Rename...** = batch rename with patterns. **Copy / Open / Remove** = use a selected link.

---

### Mega — download from mega.nz (public links)

![Mega tab](tabs/tab_mega.png)

1. Paste a public mega.nz link (it must include the `#key` part — copy the whole link from the Mega page).
2. **Choose folder**, then **List files** to see contents, **Download** to grab them. **Stop** cancels.

No account needed. Public links only.

---

### Gofile — download from gofile.io (one or many links)

![Gofile tab](tabs/tab_gofile.png)

1. Paste gofile.io/d/ links, one per line (lines starting with # are ignored).
2. **Load list...** = load links from a text file instead of pasting. **Password** = if the share needs one.
3. **Save to** + **Choose folder**. **Files at once** = parallel downloads (each link gets its own subfolder).
4. **List files** to preview, **Download all** to batch-download everything.

Uses a guest account automatically — no login.

---

### TitanCloud — download titancloud.site links

![TitanCloud tab](tabs/tab_titancloud.png)

1. Paste one or more `titancloud.site/zfile/` links in **Links** (one per line).
2. Choose **Save to** folder.
3. **Add to list** shows every file with its size, then **Download**.

The site's anti-bot proof-of-work gate is solved automatically — no browser, no manual checks. Downloads run single-stream (the storage host only serves from offset 0), and files land next to the link name. Per-file speed shows in the list row while downloading.

---

### 111477 — browse the whole movie & show library

A private, Netflix-style index of a.111477.xyz built into the toolbox — about 22,500 movies and 10,000 shows.

1. Type what you want in **Search** and press Search. It matches folder names *and* reaches inside shows, so "pilot" finds every encode of an episode title, not just top-level folders.
2. Use **All / Movies / Shows** to scope the search (the active scope is highlighted; results are labelled, e.g. `Search "ice pilots" in Shows: 39 match(es)`).
3. Every row shows the **real file size** — see if that encode is an 80 GB remux or a 3 GB rip before clicking.
4. Double-click into folders; **Up / Back / Forward** for history, like Windows Explorer.
5. Select rows and hit **Download selected** (opens the site's own proxy links, staggered to respect its quota) or **Copy URLs** for your download manager.

The first deep scan walks the full catalog with live progress, then everything is cached — after that, searches are instant and the site is barely touched. Stop button if you change your mind mid-scan.

---

### Compress — shrink videos to a target size

VideoProc-style compression using ffmpeg, in two fields:

1. **Files** or **Folder** to add videos to the list (Remove/Clear manage it).
2. **Target size per file (MB)** — the app computes the exact video bitrate needed to land under that target. **Resolution cap** (720p/480p) is the single biggest size lever — capping resolution shrinks files far more than bitrate alone. **Quality/speed** preset trades encode time for quality.
3. **Choose** an output folder and hit **Compress**. Live per-file and overall progress, Stop button, and a summary of total space saved when done.

---

### Quick — one box for every host

For when you just want to paste links and go:

1. Paste `transfer.it`, `gofile.io`, `titancloud.site` or `archive.org` links into one box — the tab works out the host per link.
2. **Save to** + **Choose folder**. **Connections** applies to transfer.it only; gofile, titancloud and archive.org download single-stream.
3. **Add to list** shows host / file / size, then **Download** runs them all.

---

### Archive.org — download from archive.org items

![Archive.org tab](tabs/tab_archive.png)

1. Paste an archive.org details or download link.
2. **Only** = filter by filename if the item is huge. **Choose folder**.
3. **List files** → **Pick files (all)** to untick what you don't want → **Download**.

Public items only, no account.

---

### Settings — make it yours

![Settings tab](tabs/tab_settings.png)

- **Light mode / Dark mode** + **Accent color** (8 colors) — applies instantly, remembered between runs.
- **Keep the PC awake while transfers run** — stops Windows sleeping mid-download.
- **Close button minimises to the tray** — the app keeps running hidden; right-click the tray icon → Open/Quit.
- **Show a session report when closing** — summary of files, data, speed, failures.

---

### The toolbar above the tabs

- **+** = open another copy of the current tab (e.g. three Upload tabs). **−** = close the current tab.
- **◀ ▶** = move the current tab left/right. You can also **drag any tab** with the mouse.
- **Reset** = restores the default nine tabs in order (your original tabs keep their contents).

### Mini mode (bottom-left, every tab)

Shrinks the app into a small always-on-top bar with live status and progress — start a big download, keep working.

## Themes

Four UI editions, each with a light and dark mode. Theme, accent colour and dark mode apply instantly to every tab and are remembered between runs (Settings → Appearance).

| Vista Aero (light) | Vista Aero Midnight |
|---|---|
| ![Vista Aero light](screenshots/theme-vista.png) | ![Vista Aero Midnight](screenshots/theme-vista-dark.png) |

| Windows XP (Luna) | Windows XP dark |
|---|---|
| ![Windows XP](screenshots/theme-xp.png) | ![Windows XP dark](screenshots/theme-xp-dark.png) |

| Windows 11 (Fluent) | Windows 11 dark |
|---|---|
| ![Windows 11](screenshots/theme-win11.png) | ![Windows 11 dark](screenshots/theme-win11-dark.png) |

| Linux (Yaru) | Linux dark |
|---|---|
| ![Linux](screenshots/theme-linux.png) | ![Linux dark](screenshots/theme-linux-dark.png) |

## 1.5.15 patch notes

**111477: fixed the "Deep sync done - 0 folders" bug + faster fetches**

*The bug:* when the site answered with a Cloudflare challenge page instead of a directory listing, the parser found zero rows and the code accepted that as a legitimate empty folder. Deep sync then reported "done - 0 new folders cached" while having fetched nothing - and worse, it *cached the empty result*, poisoning the local index so searches returned 0 results and later syncs claimed "up to date". Fetch errors were also silently swallowed, making "site unreachable" indistinguishable from "all done".

*The fix:*
- Empty listings are never cached - deep sync, quick sync, search and browse all reject them. A challenge page can't poison the index anymore.
- Already-poisoned caches self-heal: empty entries are dropped automatically when the cache loads. No manual delete needed.
- Honest reporting: deep sync now counts failures and says so - "could not fetch anything (N fetches failed)" as a red toast instead of a fake success. Quick sync on a challenge page keeps the previous good copy and warns.

*Faster fetches:*
- Keep-alive connections: every folder fetch used to pay a fresh 300-800ms TLS handshake to Cloudflare. Threads now reuse one persistent connection - measured 0.2s -> 0.07s per reused request. Same request rate to the site, less waiting.
- Gzip: the Movies listing is an 11.5 MB page fetched raw; requests now ask for gzip (~8x less data when the site honors it).

## 1.5.14 patch notes

**Live deep-sync progress**
- The 111477 Deep sync now reports constantly instead of sitting on "starting...": the status line updates with folders fetched this run, the total cached across all runs, and the current rate (folders/sec).
- A real progress bar appears under the file list while syncing - done vs (done + queued) - and disappears when the sync finishes or is stopped.

## 1.5.13 patch notes

**111477: local index mirror + Sync button**
- **Deep sync** button: downloads a local copy of the whole site index (every folder listing) so all searches become instant and work offline. Resumable (cancel and re-run anytime, it picks up where it stopped), incremental after the first run (later syncs only fetch new folders), and gzipped on disk (~6 MB for the entire catalog).
- **Sync** button: quick refresh of the top-level Movies/Shows listings in seconds, so brand-new titles show up in searches without waiting for a full deep sync.
- The on-disk cache is now gzip-compressed and written atomically (a crash mid-save can't corrupt it); caches from older versions still load and migrate automatically.

## 1.5.12 patch notes

**111477 search is dramatically faster**
- The search used to crawl every matched folder one at a time with pauses between requests — "dune" took 40+ seconds, broad queries minutes, and the site's rate limiter (429) often killed the search halfway, which looked like "search stopped working."
- Now all missing folder listings (matched shows *and* their season folders) are fetched in one small parallel burst, anything already cached is matched instantly in memory, and 429s are backed off patiently instead of failing.
- Measured: repeat searches 40s → **0.04s**; cold searches like "fallout" ~10s → **0.7s**; cancel is instant.

## 1.5.11 patch notes

**Folder build alongside the single exe (anti-antivirus)**
- `suq_multitool_onedir.zip` on the release page: same 1.5.11 app as a PyInstaller *one-folder* build. The single-file exe's packed `overlay` structure is what triggers `Wacatac!ml` / `TR/ATRAPS.Gen` ML guesses — the folder build has no overlay, so there's nothing for the heuristics to flag. Extract and run `suq_multitool.exe` inside.
- The single-file exe still works — add a Defender exclusion for it if your AV eats it.

**Built-in updater removed entirely — because antivirus kept false-flagging it**
- Windows Defender (and several other engines) detect the app as `Trojan:Win32/Wacatac.C!ml` / `.H!ml` — **false positives**. The `!ml` suffix means the detection is a machine-learning guess based on the file's shape (a packed, unsigned PyInstaller exe), not on any known malware signature. Every vendor that flagged it used a generic/ML heuristic; none found actual malware. This is a well-documented, long-standing problem with PyInstaller one-file builds.
- The app's own auto-updater made it worse: downloading a new exe from the internet and replacing itself with it is **behaviorally identical to what a trojan does**, so behavior-based engines flinched at it and quarantined the exe. That is why the updater is gone — removing it removes the most suspicious behavior the scanners could see.
- The app no longer checks for updates or downloads anything itself — zero background network traffic beyond what you explicitly start, and nothing on disk that resembles trojan behavior.
- Updates are announced manually on the releases page; download the new exe and run it. The "Update feed", "Update now" UI and the `version.json` feed file are all gone.
- If Defender still flags the exe, that's the PyInstaller false positive, not the code: add an exclusion for the folder, or build from source with Python.

## 1.5.10 patch notes

**111477: no more 503s from the download proxy**
- The site's download proxy has a hard quota (~2 files at a time, ~30 downloads/IP) and Cloudflare answers 429/503 the moment it's exceeded. Download selected now opens at most 3 links per click, 5s apart, and asks before opening another batch within 90 seconds.
- The toast now explains what a 503/429 means (rate limiting - wait a few minutes, open fewer files) instead of leaving you staring at a Cloudflare error page.

## 1.5.9 patch notes

**Fix: "Download selected" on 111477 opened the browser but never downloaded**
- Two bugs stacked on each other. First, the app was re-encoding the download URL that the site had already encoded (`%20` became `%2520`), so the proxy got a path that pointed at nothing. It now builds the link exactly the way the site's own download button does — byte for byte.
- Second, the download proxy (`p.111477.xyz`) has its *own* Cloudflare check, separate from the pages you already passed on `a.111477.xyz`. So the first tab may ask you to "Verify you are human" — tick it once and the file starts; the check's cookie lets every link after it flow straight through. The toast now says exactly that, and links open a slower 4s apart so the check only ever appears on the first one.

## 1.5.8 patch notes

**Scoped search: Movies / Shows / All**
- The 111477 tab's nav row now has All | Movies | Shows buttons. Click Shows and Search looks only at shows; click Movies and it looks only at movies; All covers both. The active scope is highlighted, and results are labelled (e.g. `Search "ice pilots" in Shows: 39 match(es)`).

**Fix: searches were re-downloading the whole index every time**
- The search read its cached top-level listing under a key that browsing never wrote, so every search silently re-fetched the full 10k-row directory listing from the site. Now a search right after browsing that section costs zero network and returns instantly.

**Fix: Search did nothing while the tab was busy**
- Hitting Search during a folder load was silently dropped. It now shows a toast telling you to wait for the current load to finish.

**Fix: "Download selected" opened a flood of dead browser tabs**
- The download proxy is Cloudflare-protected, and firing up to 10 tabs at once tripped its rate limits so no download ever started. Links now open one at a time (staggered), and a toast explains that a brief "Just a moment..." check may appear before each download begins.

## 1.5.7 patch notes

**The 111477 tab — a full movie & show library browser, built in**

Think of it as a private Netflix-style index for a.111477.xyz, right inside the toolbox:

- 🎬 **22,532 movies and 9,965 shows** — the entire catalog, indexed locally. Hit "Movies" or "Shows" and browse the whole library like a file explorer.
- 🔍 **Search that actually finds things** — not just folder names. Type "pilot" and it digs *inside* every show to find `Breaking Bad S01E01 - Pilot` across all its encodes (Remux, x264, WEBDL...). The first scan walks the full catalog (a couple of minutes, with live progress), then everything is cached — after that, searches are instant.
- 📦 **Real file sizes on every row** — see exactly whether that encode is a 8 GB remux or a 700 MB rip before you click anything.
- ⬇️ **One-click download** — the Download button opens the site's own proxy link in your browser (passes Cloudflare, serves the file). Right-click any row for Download / Copy URL / Open in browser, or select a batch and hit "Copy URLs" for your download manager.
- 🧭 **Proper navigation** — double-click into folders, Up / Back / Forward history, live path display. Feels like Windows Explorer, but for a site that normally gives you nothing but raw directory listings.
- 🛡️ **Built to be polite** — retries with backoff when the site rate-limits, an on-disk cache so repeat searches barely touch the network, and a Stop button if you change your mind mid-scan.

No scraping scripts, no browser tabs, no manual URL hunting — open the app, type what you want to watch, and it's three clicks to the download.

**Fix: 111477 tab crash (UnboundLocalError on launch)**
- The tab's callbacks (_up, _browse, _show, etc.) were defined after the widgets that referenced them, so Python treated them as unbound locals and the tab crashed the moment it was built. Reordered so all callbacks exist before any widget uses them.
- Up / Back / Forward / Movies / Shows / Download / Copy URLs all verified working against the live site.

## 1.5.6 patch notes

**New: 111477 tab (index browser for a.111477.xyz - movies + shows)**
- Search across the Movies and Shows sections: folder names match instantly, and episode/file names inside shows are found too (one level deep, so "pilot" finds Breaking Bad S01E01).
- Results show exact file sizes; double-click folders to browse, Back/Forward/Up navigation, right-click menu (download / copy URL / open in browser).
- Download button opens the site's own proxy link (p.111477.xyz) in your browser - it passes Cloudflare and serves the file. Copy URLs for batch downloads.
- Robust fetching: retries with backoff on rate limits, HTML-entity-safe parsing, and an on-disk cache of folder listings so repeat searches are fast and gentle on the site.
- Note: the proxy has its own limits (1 connection per file, ~2 files at a time, ~30 downloads/IP quota) - those are the site's, not the app's.

## 1.5.5 patch notes

**New: Rename tab (Plex file-naming, two modes)**
- *Clean up mode:* pick a folder (optionally including subfolders), scan, preview the Plex-friendly renames, apply — junk tags stripped, episode codes normalised to SxxExx, bare years become (Year) for movie matching, illegal characters removed. Undo last supported.
- *Show builder mode:* for shows like Kill Tony — drop all episode files in one folder, set show name / season / first episode number, paste the episode list (one title per line), and Build library moves + renames everything into `Show/Season XX/Show - SxxExx - Title.ext`, the layout Plex expects. Undo last restores every file and cleans up created folders.
- Both modes preview before doing anything, and your settings (folder, show name, season) are remembered.
- **AV false-positive fix:** the exe was rebuilt without UPX packing. The original packed build triggered Wacatac/ATRAPS generic detections and could be blocked or quarantined by Windows Defender on launch. If you downloaded 1.5.5 earlier, replace the exe with the one on the release page.

## 1.5.4 patch notes

**New: Rename tab (dedicated Plex file-naming tool)**
- The Plex rename block moved out of the yt-dlp tab into its own "Rename" tab, next to yt-dlp.
- Pick a folder, optionally include subfolders (whole show libraries), scan, review the before/after preview, then apply.
- Same Plex-optimal cleanup: junk tags stripped, episode codes normalised to SxxExx, bare years become (Year) for movie matching, illegal characters removed.
- New: Undo last rename batch, and the last-used folder is remembered.

## 1.5.3 patch notes

**New: Compress tab (VideoProc-AI style)**
- Pick videos (files or whole folders), enter a target size per file in MB, and the app computes the exact video bitrate and forces the output under that target with ffmpeg.
- Optional resolution cap (1080p/720p/480p) — the single biggest size lever — plus a Fast/Medium/Slow quality-speed choice.
- Live per-file and overall progress, stop button, and a summary of total space saved.

**New: Plex rename in the yt-dlp tab**
- "Plex rename" block: scans the download folder and previews Plex-friendly renames before applying them.
- Strips junk tags ([1080p], (Official Video), WEB-DL, x264, release groups, channel prefixes...), fixes episode codes to SxxExx (s1e2, 1x02 -> S01E02), turns bare years into (Year) for movie matching, removes illegal characters.

## 1.5.2 patch notes

**Upload fix**
- Fixed "could not link ... No copy was made" when bundling multiple items: hardlinks can't cross drives and symlinks/junctions can be blocked, so the uploader now falls back to a real copy instead of failing.
- The bundle folder is now created on the same drive as your first file when possible, so hardlinks succeed more often (faster bundling, no extra disk usage).

## 1.5.1 patch notes

**Resizable UI blocks**
- Every major block in every tab (link boxes, path/show/file lists, queues, logs, the Links table) now has a drag-sash on its bottom edge: grab it and drag to make big blocks smaller or give small blocks more room.
- Until you drag, blocks keep their natural size; once dragged, your height sticks — window resizes won't override it.
- The app icon is back on the exe and taskbar.

## 1.4.9 patch notes

**Window**
- The window is now freely resizable, and its **size and position are remembered** between runs — resize once, and every reopen comes back exactly how you left it. A size that no longer fits the screen (e.g. from another monitor) falls back to the auto-fit.

**Per-file / per-share download speed**
- **Transfer.it**: each queue row now shows the live speed of that share while it downloads (e.g. `⏳ Abc123  4 files  1.2 GB  downloading · 8.4 MB/s`) — selected rows survive the refresh.
- **TitanCloud / Quick**: the file list row for the file being downloaded now shows its own speed next to the percentage.

## 1.4.8 patch notes

**Update guard**
- "Update now" now checks for transfers in progress first. If any are running, a dialog lists them (tab + what it's doing) and warns they will be stopped before the app closes and reopens itself.
- Finished, failed or cancelled transfers drop off the list automatically; the normal quiet confirm is shown when nothing is running.
- Covers all eight: yt-dlp, Transfer.it, Upload, Mega, Gofile, TitanCloud, Archive.org and Quick.

**Window layout (since 1.4.7)**
- The app now opens at 800×800 and every tab fits without scrolling: list heights, logs and table columns trimmed to suit.

**Header fixes (since 1.4.7)**
- The header now shows the selected tab's description live — the tab-change event never fired before, so it was stuck on yt-dlp's blurb.
- The dark-mode toggle's Light/Dark label no longer renders with a stray sunken border box.
- The three hamburger lines were removed from the Linux/Yaru header.

## 1.4.6 patch notes

**Downloader tabs, unified**
- Every downloader (Transfer.it, Mega, Archive.org, Gofile, yt-dlp) now uses the same layout: inputs, action buttons, log, progress bar, speed and status — in that order.
- The primary action is an accent-coloured **Download** button; Stop sits beside it, Open folder on the right.
- yt-dlp gained a progress bar that animates while it works and resets when done, stopped or failed.

**yt-dlp options**
- New formats: **4K (2160p)** and **1440p** alongside the existing ones.
- New **Save as** choice: **MKV** (default) or **MP4** — ffmpeg remuxes either way.
- Both choices are remembered between runs.

**Transfer.it**
- Hint text under the options explains what each setting means and what to use:
  - Files at once: 1-2 calm, 4 good speed-up, 8 max.
  - Connections / file: 2-6 suits most connections; small files use fewer automatically; lower it if you see HTTP 509.
  - Speed limit: caps the whole tab in MB/s, 0 = unlimited.

**Fixes**
- Upload tab: Files / Folders / Remove / Clear buttons no longer disappear when the window is squashed vertically.
- Links tab: buttons stack into rows as the window narrows instead of being clipped.
