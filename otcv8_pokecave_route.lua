-- PokeCave CaveBot-native action adapter (vBot 4.8-style)
-- Load this Lua script AFTER CaveBot actions.lua has registered the built-in "goto".
-- Then add "pokegoto" actions to the CaveBot list with value: x,y,z
-- This delegates to the native goto callback and scheduler; no macro competes for walking.

if not CaveBot or not CaveBot.registerAction or not CaveBot.Actions then
  warn("[PokeCave] CaveBot API not available. Load this after the CaveBot module.")
else
  local nativeGoto = CaveBot.Actions["goto"]
  if not nativeGoto or type(nativeGoto.callback) ~= "function" then
    warn("[PokeCave] Native CaveBot goto action not found; adapter not registered.")
  elseif CaveBot.Actions["pokegoto"] then
    warn("[PokeCave] Action 'pokegoto' already exists; leaving existing registration intact.")
  else
    CaveBot.registerAction("pokegoto", "#55CCAA", function(value, retries, prev)
      -- Reuse upstream pathfinding, floor/range validation, retry policy,
      -- obstacle handling and walking state machine without duplicating it.
      return nativeGoto.callback(value, retries, prev)
    end)
    print("[PokeCave] Registered CaveBot action: pokegoto (native goto adapter).")
  end
end
