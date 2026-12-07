-- PokeCave OTCv8 position bridge (read-only)
-- Run this as a user script in a compatible OTCv8 client.
-- Exports local player's X/Y/Z to JSON for the external EXE.
-- No memory writes, injection, packet manipulation, or movement commands.

PokeCaveBridge = PokeCaveBridge or {}
PokeCaveBridge.interval = 250
PokeCaveBridge.fileName = "pokecave_position.json"
PokeCaveBridge.enabled = true

local function getOutputPath()
  if g_resources and g_resources.getWriteDir then
    local dir = g_resources.getWriteDir()
    if dir and dir ~= "" then return dir .. PokeCaveBridge.fileName end
  end
  return PokeCaveBridge.fileName
end

local function writePosition()
  if not PokeCaveBridge.enabled then return end
  local player = g_game and g_game.getLocalPlayer and g_game.getLocalPlayer()
  if player then
    local pos = player:getPosition()
    if pos and pos.x and pos.y and pos.z and io and io.open then
      local path = getOutputPath()
      local file = io.open(path, "w")
      if file then
        file:write(string.format('{"x":%d,"y":%d,"z":%d,"timestamp":%d}\n',
          pos.x, pos.y, pos.z, os.time()))
        file:close()
        PokeCaveBridge.lastError = nil
      else
        PokeCaveBridge.lastError = "write denied: " .. path
      end
    end
  end
  PokeCaveBridge.event = scheduleEvent(writePosition, PokeCaveBridge.interval)
end

function PokeCaveBridge.stop()
  PokeCaveBridge.enabled = false
  if PokeCaveBridge.event then
    removeEvent(PokeCaveBridge.event)
    PokeCaveBridge.event = nil
  end
end

function PokeCaveBridge.start()
  PokeCaveBridge.stop()
  PokeCaveBridge.enabled = true
  writePosition()
end

PokeCaveBridge.start()
