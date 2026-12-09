-- Preset: house_alarm (SERVIDOR + CLIENTE)
-- Verificado en projectzomboid.jar (42.19):
--   * En el servidor dedicado AmbientStreamManager usa DummyAmbientStreamManager (doAlarm vacio).
--   * En el cliente AmbientStreamManager.getInstance():doAlarm(RoomDef) solo suena si
--     def:getBuilding():isAlarmed() == true (y el edificio tiene electricidad).
-- Por eso el servidor arma el edificio y genera el ruido (addSound) que atrae zombis, y el cliente
-- arma el edificio localmente y dispara doAlarm(def) para el audio real de alarma de casa.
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

local function armAndRing(def)
    local b = def:getBuilding()
    if b then
        pcall(function() b:setAlarmed(true) end)
    end
    local mgr = nil
    if AmbientStreamManager then
        local okG, inst = pcall(function() return AmbientStreamManager.getInstance() end)
        if okG and inst then
            mgr = inst
        elseif AmbientStreamManager.instance then
            mgr = AmbientStreamManager.instance
        end
    end
    if not mgr then
        error("AmbientStreamManager unavailable")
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
        local b = def:getBuilding()
        local armed = b and pcall(function() b:setAlarmed(true) end)
        local x, y, z = def:getX(), def:getY(), def:getZ()
        local detail = "room_dist_" .. tostring(dist) .. (armed and ";armed" or ";not_armed")
        if args.noise then
            local okN = pcall(addSound, ctx.player, x, y, z, 80, 80)
            detail = detail .. (okN and ";noise" or ";noise_err")
        end
        return "ok", detail, { x = x, y = y, z = z }
    end,
    runClient = function(ctx, args)
        local x, y, z = tonumber(ctx.extra.x) or 0, tonumber(ctx.extra.y) or 0, tonumber(ctx.extra.z) or 0
        local def = roomDefAt(x, y, z)
        if not def then
            return "error", "room_not_loaded_on_client"
        end
        local ok, err = pcall(armAndRing, def)
        if not ok then
            return "error", string.sub(tostring(err), 1, 70)
        end
        -- Verificar si la casilla tiene electricidad (sin luz, doAlarm no reproduce sonido)
        local power = "ok"
        pcall(function()
            local sq = getCell():getGridSquare(x, y, z)
            if sq and not sq:haveElectricity() then
                power = "no_grid_power"
            end
        end)
        return "ok", "alarm_" .. power
    end,
}
