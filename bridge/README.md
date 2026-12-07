# PokeCave OTCv8 position bridge (experimental)

Read-only exporter for compatible OTCv8 clients. Reads local-player getPosition() and rewrites `pokecave_position.json` every 250 ms, with X/Y/Z and Unix timestamp.

## Setup
1. Run `otcv8_position_export.lua` through the client's trusted user-script mechanism.
2. Check the OTCv8 write directory (if exposed by `g_resources.getWriteDir()`) for `pokecave_position.json`.
3. Confirm file and coordinates update while walking.

## Compatibility caveats
- Proof of concept. OTCv8 forks may sandbox `io.open`, omit `g_resources.getWriteDir()`, or restrict script execution.
- If writes are denied, no coordinate file is produced. Do not bypass anti-cheat/security restrictions.
- The external PokeCave EXE does not yet consume this file; next step is a file picker/status panel and stale-data guard.
- Coordinates can be unavailable during login, map transitions, or disconnects.
