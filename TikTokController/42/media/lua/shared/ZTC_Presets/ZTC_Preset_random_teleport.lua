-- Preset: random_teleport (SERVIDOR + CLIENTE)
-- Teletransporta al jugador a una casilla segura cercana (mode=nearby) o a una de las 11 ciudades
-- reales de Knox Country en Build 42.19 (mode=city), usando coordenadas extraidas directamente de
-- media/maps/*/spawnpoints.lua de 42.19.
-- En MP usa el patron oficial verificado en DebugContextMenu.lua:1175:
--   SendCommandToServer("/teleportto x,y,z") (requiere que el jugador sea admin).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

-- Puntos reales de Build 42.19 (posZ=0) extraidos de media/maps/*/spawnpoints.lua
local CITY_SPOTS = {
    { name = "Muldraugh",      x = 10606, y = 9474,  z = 0 },
    { name = "Muldraugh",      x = 10624, y = 10533, z = 0 },
    { name = "Muldraugh",      x = 10629, y = 9658,  z = 0 },
    { name = "Rosewood",       x = 8085,  y = 11512, z = 0 },
    { name = "Rosewood",       x = 8074,  y = 11731, z = 0 },
    { name = "Rosewood",       x = 8208,  y = 11600, z = 0 },
    { name = "Riverside",      x = 6527,  y = 5431,  z = 0 },
    { name = "Riverside",      x = 6715,  y = 5331,  z = 0 },
    { name = "Riverside",      x = 6805,  y = 5370,  z = 0 },
    { name = "West Point",     x = 12077, y = 7080,  z = 0 },
    { name = "West Point",     x = 11655, y = 7084,  z = 0 },
    { name = "West Point",     x = 11982, y = 6806,  z = 0 },
    { name = "March Ridge",    x = 9883,  y = 12812, z = 0 },
    { name = "Echo Creek",     x = 3573,  y = 10899, z = 0 },
    { name = "Ekron",          x = 411,   y = 9761,  z = 0 },
    { name = "Fallas Lake",    x = 7213,  y = 8288,  z = 0 },
    { name = "Brandenburg",    x = 2152,  y = 6089,  z = 0 },
    { name = "Irvington",      x = 1912,  y = 14381, z = 0 },
    { name = "Valley Station", x = 12595, y = 5330,  z = 0 },
}

local function isSafeTile(cell, x, y, z)
    if not cell then
        return false
    end
    local ok, safe = pcall(function()
        local sq = cell:getGridSquare(x, y, z)
        if not sq then return false end
        if sq:isSolid() or sq:isSolidTrans() then return false end
        if sq.isFree and not sq:isFree(false) then return false end
        -- Evitar agua (IsoFlagType.water)
        if IsoFlagType and IsoFlagType.water and sq:Is(IsoFlagType.water) then
            return false
        end
        return true
    end)
    return ok and safe
end

local function pickNearby(player, radius, minRadius)
    local x0 = math.floor(player:getX())
    local y0 = math.floor(player:getY())
    local z0 = math.floor(player:getZ())
    if minRadius >= radius then
        minRadius = math.max(3, radius - 5)
    end
    local minSq = minRadius * minRadius
    local okC, cell = pcall(getCell)
    if not okC or not cell then
        return nil
    end
    for attempt = 1, 60 do
        local cx = ZombRand(x0 - radius, x0 + radius + 1)
        local cy = ZombRand(y0 - radius, y0 + radius + 1)
        local dx, dy = cx - x0, cy - y0
        if dx * dx + dy * dy >= minSq then
            if isSafeTile(cell, cx, cy, z0) then
                return { name = "Nearby", x = cx, y = cy, z = z0 }
            elseif z0 > 0 and isSafeTile(cell, cx, cy, 0) then
                return { name = "Nearby", x = cx, y = cy, z = 0 }
            end
        end
    end
    return nil
end

local function pickCity(player)
    local x0, y0 = player:getX(), player:getY()
    local cands = {}
    for _, spot in ipairs(CITY_SPOTS) do
        local dx, dy = spot.x - x0, spot.y - y0
        if dx * dx + dy * dy > 200 * 200 then
            cands[#cands + 1] = spot
        end
    end
    if #cands == 0 then
        cands = CITY_SPOTS
    end
    return cands[ZombRand(#cands) + 1]
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "random_teleport",
    where = "both",
    description = "Teletransporta al jugador a una casilla segura cercana (nearby) o a otra ciudad de Knox Country (city).",
    example = "random_teleport mode=nearby radius=45",
    args = {
        { name = "mode",       type = "string", default = "nearby", max = 10, description = "nearby (cerca), city (ciudad aleatoria) o any (50/50)." },
        { name = "radius",     type = "int",    default = 45, min = 10, max = 120, description = "Radio maximo en casillas (solo para nearby)." },
        { name = "min_radius", type = "int",    default = 15, min = 5,  max = 80,  description = "Radio minimo en casillas (solo para nearby)." },
        { name = "announce",   type = "bool",   default = true,                    description = "true = muestra el destino sobre la cabeza del personaje." },
    },
    run = function(ctx, args)
        local m = string.lower(args.mode)
        if m ~= "nearby" and m ~= "city" and m ~= "any" then
            return "error", "bad_mode"
        end
        if m == "any" then
            m = (ZombRand(2) == 0) and "nearby" or "city"
        end
        local spot
        if m == "nearby" then
            spot = pickNearby(ctx.player, args.radius, args.min_radius)
            if not spot then
                return "error", "no_safe_nearby_tile"
            end
        else
            spot = pickCity(ctx.player)
        end
        local detail = m .. ":" .. spot.name .. "@" .. tostring(spot.x) .. "," .. tostring(spot.y) .. "," .. tostring(spot.z)
        return "ok", detail, { x = spot.x, y = spot.y, z = spot.z, label = spot.name }
    end,
    runClient = function(ctx, args)
        local x = tonumber(ctx.extra.x)
        local y = tonumber(ctx.extra.y)
        local z = tonumber(ctx.extra.z) or 0
        local label = tostring(ctx.extra.label or "?")
        if not x or not y then
            return "error", "missing_coords"
        end
        local ok, err = pcall(function()
            if isClient() then
                SendCommandToServer("/teleportto " .. tostring(x) .. "," .. tostring(y) .. "," .. tostring(z))
            else
                ctx.player:teleportTo(x, y, z)
            end
        end)
        if not ok then
            return "error", string.sub(tostring(err), 1, 80)
        end
        if args.announce then
            pcall(function() ctx.player:setHaloNote("Teleport: " .. label, 120, 210, 255, 220) end)
        end
        return "ok", "sent_" .. tostring(x) .. "," .. tostring(y) .. "," .. tostring(z)
    end,
}
