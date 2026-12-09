# PokeCave — CaveBot-native adapter (prototype)

This is a Lua action adapter, **not** an APK/EXE or a complete automated hunting bot. It registers a custom CaveBot action named `pokegoto` and delegates to vBot 4.8's built-in `goto` callback.

## Installation

1. Back up your OTCv8 client and CaveBot profile.
2. Confirm your client exposes the vBot 4.8-style `CaveBot.registerAction` and `CaveBot.Actions.goto.callback` APIs.
3. Load `otcv8_pokecave_route.lua` in the Lua/script environment **after** CaveBot's `actions.lua` has initialized. The script intentionally refuses to register if the native action is absent or the name is already occupied.
4. In CaveBot's waypoint/action editor, add an action named `pokegoto` with value `x,y,z` (example format: `1234,567,7`). Add one action per waypoint, in sequence.
5. Test with a single nearby waypoint in a safe area. Verify movement and stop CaveBot immediately if behavior differs from your expected route.

## What this integration does

- Registers an action with the CaveBot action scheduler.
- Reuses the native `goto` callback, including its native pathfinding and movement handling.
- Avoids a parallel macro calling `CaveBot.walkTo` repeatedly, which can compete with the stateful walking controller.
- Leaves route coordinates to the user; no map positions are fabricated.

## Compatibility / limitations

- Verified by source inspection against upstream OTCv8 `otcv8-dev`, vBot 4.8-style `actions.lua` and `walking.lua`; **not runtime-tested in your specific client/fork**.
- Forks may rename or alter the registration API and callback.
- This is a waypoint adapter only. It does not create hunting logic, floor transitions, teleport handling, monster targeting, loot, or automatic route discovery.
- Existing built-in `goto` remains unchanged.
