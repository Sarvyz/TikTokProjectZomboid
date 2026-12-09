-- Preset: house_alarm (SERVIDOR + CLIENTE, experimental)
-- Busca la habitacion (RoomDef) del jugador o la mas cercana en un radio y dispara
-- AmbientStreamManager.instance:doAlarm(RoomDef) (firma comprobada en 42.19). El servidor ademas genera
-- el ruido (addSound) que atrae zombis; el cliente repite doAlarm para el audio local.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local function roomDefAt(x, y, z)
    local ok, def = pcall(function()
        local sq = getCell():getGridSquare(x, y, z)
        if not sq then return nil end
        local room = sq:getRoom()
        if not room then return nil end
        return room:getRoomDef()
    end)
    if ok then
        return def
    end
    return nil
end

-- Busca desde el centro hacia fuera (anillos de casillas). Devuelve RoomDef, distancia
local function findRoom(player, radius)
    local px, py = math.floor(player:getX()), math.floor(player:getY())
    local pz = math.floor(player:getZ())
    local def = roomDefAt(px, py, pz)
    if def then
        return def, 0
    end
    for r = 1, radius do
        for dx = -r, r do
            for dy = -r, r do
                if math.max(math.abs(dx), math.abs(dy)) == r then
                    local d = roomDefAt(px + dx, py + dy, pz)
                    if d then
                        return d, r
                    end
                end
            end
        end
    end
    return nil, nil
end

local function ring(def)
    local mgr = AmbientStreamManager.instance
    if not mgr then
        error("AmbientStreamManager.instance es nil")
    end
    mgr:doAlarm(def)
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "house_alarm",
    where = "both",
    description = "Dispara la alarma del edificio en el que esta el jugador o del mas cercano.",
    example = "house_alarm radius=20",
    args = {
        { name = "radius", type = "int", default = 20, min = 3, max = 40, description = "Radio de busqueda en casillas." },
        { name = "noise",  type = "bool", default = true, description = "true = ademas genera ruido que atrae zombis." },
    },
    run = function(ctx, args)
        local def, dist = findRoom(ctx.player, args.radius)
        if not def then
            return "error", "no_room_found"
        end
        local okR, err = pcall(ring, def)
        local x, y, z = def:getX(), def:getY(), def:getZ()
        local detail = "room_dist_" .. tostring(dist) .. (okR and ";srv_alarm_ok" or (";srv_alarm_err:" .. string.sub(tostring(err), 1, 50)))
        if args.noise then
            local okN = pcall(addSound, ctx.player, x, y, z, 80, 80)
            detail = detail .. (okN and ";noise" or ";noise_err")
        end
        return "ok", detail, { x = x, y = y, z = z }
    end,
    runClient = function(ctx, args)
        local def = roomDefAt(tonumber(ctx.extra.x) or 0, tonumber(ctx.extra.y) or 0, tonumber(ctx.extra.z) or 0)
        if not def then
            return "error", "room_not_loaded_on_client"
        end
        local ok, err = pcall(ring, def)
        if not ok then
            return "error", string.sub(tostring(err), 1, 70)
        end
        return "ok", "alarm"
    end,
}
