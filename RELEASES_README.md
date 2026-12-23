# suq-multitool releases

Portable downloads of suq_multitool (no Python needed).

## How updates work
- `version.json` at the repo root is the update feed the app checks on launch.
- Each release: upload `suq_multitool.exe` as a release asset, then bump
  `version` and `notes` in `version.json` and commit.

## version.json format
```json
{
  "version": "1.4.2",
  "url": "https://github.com/SuqGit/suq-multitool/releases/latest/download/suq_multitool.exe",
  "notes": "what changed"
}
```

The `url` uses the `/releases/latest/download/` pattern, which always points
at the asset of the newest release - so the URL never needs editing, only
the version number and notes.

## Release checklist
1. Bump APP_VERSION in suq_multitool.py (when the app has it).
2. Rebuild the exe with PyInstaller.
3. GitHub -> Releases -> Draft a new release -> tag like `v1.0.1`.
4. Attach `suq_multitool.exe`.
5. Edit `version.json`: bump version, update notes. Commit.

Done - every running copy offers the update on next launch.
