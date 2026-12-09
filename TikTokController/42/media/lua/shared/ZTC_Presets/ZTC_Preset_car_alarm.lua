-- Preset: car_alarm (servidor)
-- Busca el coche mas cercano entre los cargados (getCell():getVehicles()) y dispara su alarma.
-- Si la lista no se puede leer se usa player:getNearVehicle() (coche junto al jugador).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

-- IsoCell.getVehicles() devuelve un java.util.Set (comprobado en IsoCell.class de 42.19):
-- no tiene get(i); se recorre con iterator(). Se prueba tambien get(i) por si cambia en otra version.
local function vehiclesToArray(list, n)
    local arr = {}
    local okI = pcall(function()
        local it = list:iterator()
        while it:hasNext() do
            arr[#arr + 1] = it:next()
        end
    end)
    if okI and #arr > 0 then
        return arr, "iter"
    end
    arr = {}
    local okG = pcall(function()
        for i = 0, n - 1 do
            arr[#arr + 1] = list:get(i)
        end
    end)
    if okG and #arr > 0 then
        return arr, "get"
    end
    return nil, "list_unreadable"
end

-- Devuelve: vehiculo, distanciaAlCuadrado, metodo   |   nil, motivo
local function findNearest(player, radius)
    local okC, cell = pcall(getCell)
    if not okC or not cell then
        return nil, "no_cell"
    end
    local okL, list = pcall(function() return cell:getVehicles() end)
    if not okL or not list then
        return nil, "getVehicles_failed"
    end
    local okN, n = pcall(function() return list:size() end)
    if not okN or type(n) ~= "number" then
        return nil, "list_size_failed"
    end
    if n == 0 then
        return nil, "no_vehicles_loaded"
    end
    local arr, how = vehiclesToArray(list, n)
    if not arr then
        return nil, how
    end
    local px, py = player:getX(), player:getY()
    local best, bestSq = nil, radius * radius
    for _, v in ipairs(arr) do
        local dx, dy = v:getX() - px, v:getY() - py
        local sq = dx * dx + dy * dy
        if sq <= bestSq then
            best, bestSq = v, sq
        end
    end
    if not best then
        return nil, "no_vehicle_nearby"
    end
    return best, bestSq, how
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "car_alarm",
    where = "server",
    description = "Dispara la alarma del coche mas cercano al jugador.",
    example = "car_alarm radius=30",
    args = {
        { name = "radius", type = "int", default = 30, min = 5, max = 80, description = "Distancia maxima al coche, en casillas." },
    },
    run = function(ctx, args)
        local best, info, how = findNearest(ctx.player, args.radius)
        local detail = nil
        if best then
            detail = "alarm_dist_" .. tostring(math.floor(math.sqrt(info))) .. ";" .. tostring(how)
        elseif info == "list_unreadable" or info == "getVehicles_failed" or info == "list_size_failed" then
            local okN, near = pcall(function() return ctx.player:getNearVehicle() end)
            if okN and near then
                best, detail = near, "alarm_near_vehicle"
            else
                return "error", info .. ";no_near_vehicle"
            end
        else
            return "error", info
        end
        local ok, err = pcall(function()
            if not best:isAlarmed() then
                best:setAlarmed(true)
                best:transmitAlarmed()
            end
            best:triggerAlarm()
        end)
        if not ok then
            return "error", string.sub(tostring(err), 1, 80)
        end
        return "ok", detail
    end,
}
