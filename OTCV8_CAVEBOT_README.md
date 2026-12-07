# OTCv8 CaveBot waypoint runner — prototype

This is a Lua script prototype, not a compiled OTCv8 module/APK/EXE. It uses the client's native pathfinder (getPath) and CaveBot walking API where available, rather than screen-coordinate A*.

## Install / test

1. Back up your OTCv8 client and route/config.
2. Open the Lua script editor in your OTCv8/vBot build.
3. Paste the file otcv8_pokecave_route.lua.
4. Add actual map coordinates to ROUTE (x/y/z) before running.
5. Start the script, then call PokeCaveRoute.start(); use PokeCaveRoute.status() and PokeCaveRoute.stop() to control it.
6. Test first in a safe, empty area. Keep the client's emergency stop available.

## Limitations / compatibility

- This prototype targets the vBot 4.8-style API. OTCv8 forks differ; validate the script API in your exact client.
- It loops waypoints and stops after repeated path failures/no progress. It does not infer map obstacles from screenshots, auto-detect stairs/teleports, or guarantee recovery from server-side movement restrictions.
- CaveBot.walkTo in upstream vBot is a stateful action; if your fork expects the built-in CaveBot action scheduler rather than external script calls, integrate it as a CaveBot action instead of invoking it from a macro.
- No coordinates were invented; route is intentionally empty until you supply waypoints.
