-- PokeCave OTCv8 waypoint runner (prototype)
-- Intended for OTCv8/vBot 4.8 Lua scripting environment.
-- Edit ROUTE coordinates before enabling. Uses native getPath/CaveBot.walkTo.
local ROUTE = {
  -- {x = 1234, y = 567, z = 7},
}
local ARRIVE_DISTANCE = 1
local PATH_SEARCH_DISTANCE = 40
local RETRY_LIMIT = 6
local CHECK_INTERVAL_MS = 250
local STUCK_TIMEOUT_MS = 12000

local routeIndex, retries, lastPos, lastProgressAt, active = 1, 0, nil, now, false
local function sameFloor(a,b) return a and b and a.z == b.z end
local function resetProgress() lastPos=player:getPosition(); lastProgressAt=now end
local function stopRoute(reason)
  active=false
  print("[PokeCave route] stopped: "..reason)
end
local function tick()
  if not active then return end
  if #ROUTE==0 then stopRoute("ROUTE vazia; configure coordenadas."); return end
  if not g_game or not g_game.isOnline() or not player then return end
  local target=ROUTE[routeIndex]
  if not target then routeIndex=1; target=ROUTE[routeIndex] end
  local pos=player:getPosition()
  if sameFloor(pos,target) and getDistanceBetween(pos,target)<=ARRIVE_DISTANCE then
    routeIndex=routeIndex+1; retries=0; resetProgress(); return
  end
  if not lastPos or pos.x~=lastPos.x or pos.y~=lastPos.y or pos.z~=lastPos.z then
    lastPos=pos; lastProgressAt=now; retries=0
  elseif now-lastProgressAt>=STUCK_TIMEOUT_MS then
    retries=retries+1; lastProgressAt=now
    if retries>RETRY_LIMIT then stopRoute("sem progresso; confira obstáculo/mapa."); return end
  end
  local ok=false
  if CaveBot and CaveBot.walkTo then
    ok=CaveBot.walkTo(target,PATH_SEARCH_DISTANCE,{ignoreNonPathable=false}) or false
  else
    local path=getPath(pos,target,PATH_SEARCH_DISTANCE,{ignoreNonPathable=false})
    if path and path[1] then ok=autoWalk(path) or false end
  end
  if not ok then
    retries=retries+1
    if retries>RETRY_LIMIT then stopRoute("pathfinder sem rota após tentativas."); end
  end
end
macro(CHECK_INTERVAL_MS,"PokeCave waypoint runner",function() if active then tick() end end)
PokeCaveRoute={
  start=function()
    if #ROUTE==0 then print("[PokeCave route] configure ROUTE first."); return false end
    routeIndex=1; retries=0; active=true; resetProgress()
    print("[PokeCave route] started ("..#ROUTE.." waypoints)."); return true
  end,
  stop=function() active=false; print("[PokeCave route] stopped.") end,
  status=function() print("[PokeCave route] active="..tostring(active).." waypoint="..routeIndex.."/"..#ROUTE.." retries="..retries) end
}
