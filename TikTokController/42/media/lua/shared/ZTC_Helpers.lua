-- ZTC_Helpers.lua  (shared)
-- Funciones reutilizables por varios presets.

ZTC = ZTC or {}

local function isWalkableSquare(cell, x, y, z)
    if not cell then
        return true
    end
    local ok, good = pcall(function()
        local sq = cell:getGridSquare(x, y, z)
        if not sq then return false end
        if sq:isSolid() or sq:isSolidTrans() then return false end
        if sq.isFree then
            return sq:isFree(false)
        end
        return true
    end)
    return ok and good
end

-- onSpawn(lista) es opcional: se llama con la lista de zombis recien creados.
-- Genera 'quantity' zombis en casillas transitables alrededor del jugador, a una distancia
-- entre minRadius y radius, verificando el conteo REAL devuelto por addZombiesInOutfit
-- y alertando a cada zombi hacia el jugador (pathToCharacter + spotted).
-- Devuelve: generadosReales, ultimoError
function ZTC.spawnZombiesAround(player, quantity, radius, minRadius, onSpawn)
    if type(addZombiesInOutfit) ~= "function" then
        return 0, "addZombiesInOutfit_unavailable"
    end
    local x0 = math.floor(player:getX())
    local y0 = math.floor(player:getY())
    local z0 = math.floor(player:getZ())
    if minRadius >= radius then
        minRadius = math.max(1, radius - 1)
    end
    local minSq = minRadius * minRadius
    local okC, cell = pcall(getCell)
    if not okC then cell = nil end

    local spawned, lastErr = 0, nil
    for i = 1, quantity do
        local createdHere = 0
        for trySpawn = 1, 6 do
            local x, y, z = x0, y0, z0
            local foundWalkable = false
            for attempt = 1, 20 do
                local cx = ZombRand(x0 - radius, x0 + radius + 1)
                local cy = ZombRand(y0 - radius, y0 + radius + 1)
                local dx, dy = cx - x0, cy - y0
                if dx * dx + dy * dy >= minSq then
                    if isWalkableSquare(cell, cx, cy, z0) then
                        x, y, z = cx, cy, z0
                        foundWalkable = true
                        break
                    elseif z0 > 0 and isWalkableSquare(cell, cx, cy, 0) then
                        x, y, z = cx, cy, 0
                        foundWalkable = true
                        break
                    end
                end
            end
            if not foundWalkable then
                -- fallback: cualquier casilla en el anillo
                x = ZombRand(x0 - radius, x0 + radius + 1)
                y = ZombRand(y0 - radius, y0 + radius + 1)
                z = z0
            end

            -- addZombiesInOutfit devuelve la ArrayList de zombis creados realmente
            local ok, res = pcall(addZombiesInOutfit, x, y, z, 1, nil, 50)
            if ok then
                local realN = 0
                if res ~= nil then
                    local okS, sz = pcall(function() return res:size() end)
                    if okS and type(sz) == "number" then
                        realN = sz
                    else
                        realN = 1
                    end
                end
                if realN > 0 then
                    createdHere = realN
                    spawned = spawned + realN
                    -- Atraer a los zombis recien creados hacia el jugador
                    if res ~= nil then
                        pcall(function()
                            for k = 0, res:size() - 1 do
                                local zed = res:get(k)
                                pcall(function() zed:pathToCharacter(player) end)
                                pcall(function() zed:spotted(player, true) end)
                            end
                        end)
                    end
                    if onSpawn then
                        pcall(onSpawn, res)
                    end
                    break
                else
                    lastErr = "empty_spawn_list"
                end
            else
                lastErr = tostring(res)
            end
        end
        if createdHere == 0 and not lastErr then
            lastErr = "no_valid_tile"
        end
    end
    return spawned, lastErr
end

-- Estado final de un preset de spawn.
function ZTC.spawnResult(spawned, requested, err)
    if spawned == 0 then
        return "error", "spawned_0" .. (err and (";" .. string.sub(err, 1, 80)) or "")
    end
    return "ok", "spawned_" .. tostring(spawned) .. "_of_" .. tostring(requested)
end

-- ---------------------------------------------------------------------------
-- Inventario (patron del servidor tomado de server/ClientCommands.lua:
-- inv:Remove(item) + sendRemoveItemFromContainer(inv, item))
-- ---------------------------------------------------------------------------

-- Objetos del inventario principal que NO estan equipados ni en la hotbar.
function ZTC.removableItems(player)
    local inv = player:getInventory()
    local items = inv:getItems()
    local out = {}
    for i = 0, items:size() - 1 do
        local item = items:get(i)
        if not item:isEquipped() and not player:isEquipped(item) and item:getAttachedSlot() == -1 then
            out[#out + 1] = item
        end
    end
    return out, inv
end

function ZTC.removeItem(inv, item)
    inv:Remove(item)
    sendRemoveItemFromContainer(inv, item)
end

-- ---------------------------------------------------------------------------
-- Estadisticas (patron de ISApplyBandage / ISDrinkFromBottle:
-- stats:add(CharacterStat.X, n) + syncPlayerStats(jugador, bandera))
-- ---------------------------------------------------------------------------

function ZTC.statMax(stat, fallback)
    local ok, m = pcall(function() return stat:getMaximumValue() end)
    if ok and type(m) == "number" and m > 0 then
        return m
    end
    return fallback
end

local function fmt(x)
    return tostring(math.floor(x * 100 + 0.5) / 100)
end

-- Sube una estadistica un porcentaje de su maximo (sin pasarse) y la sincroniza (ejecucion en SERVIDOR).
-- syncFlag: mascara de sincronizacion (nil si no esta disponible); flagErr: motivo si es nil.
-- El detalle devuelve el valor antes y despues, util para detectar si el valor del servidor se reinicia.
function ZTC.raiseStat(player, stat, percent, syncFlag, fallbackMax, label, flagErr)
    if not syncFlag then
        return "error", label .. "_sync_flag_unavailable;" .. string.sub(tostring(flagErr or "nil"), 1, 110)
    end
    local stats = player:getStats()
    local max = ZTC.statMax(stat, fallbackMax)
    local cur = stats:get(stat)
    local delta = math.min(max * percent / 100, max - cur)
    if delta <= 0 then
        return "ok", label .. "_already_max"
    end
    stats:add(stat, delta)
    syncPlayerStats(player, syncFlag)
    return "ok", label .. "_" .. fmt(cur) .. "_to_" .. fmt(cur + delta)
end

-- Igual que raiseStat pero para estadisticas que maneja el CLIENTE (p. ej. la fatiga): se modifica
-- el valor real del jugador local, sin paquete de sincronizacion. Ejecucion en CLIENTE.
function ZTC.raiseStatLocal(player, stat, percent, fallbackMax, label)
    if stat == nil then
        return "error", label .. "_stat_unavailable"
    end
    local stats = player:getStats()
    local max = ZTC.statMax(stat, fallbackMax)
    local cur = stats:get(stat)
    local delta = math.min(max * percent / 100, max - cur)
    if delta <= 0 then
        return "ok", label .. "_already_max"
    end
    stats:add(stat, delta)
    return "ok", label .. "_" .. fmt(cur) .. "_to_" .. fmt(stats:get(stat))
end

-- Baja una estadistica un porcentaje de su maximo (sin bajar de 0) y la sincroniza (SERVIDOR).
-- Util para estadisticas invertidas como ENDURANCE (1 = descansado, 0 = exhausto).
function ZTC.lowerStat(player, stat, percent, syncFlag, fallbackMax, label, flagErr)
    if not syncFlag then
        return "error", label .. "_sync_flag_unavailable;" .. string.sub(tostring(flagErr or "nil"), 1, 110)
    end
    local stats = player:getStats()
    local max = ZTC.statMax(stat, fallbackMax)
    local cur = stats:get(stat)
    local delta = math.min(max * percent / 100, cur)
    if delta <= 0 then
        return "ok", label .. "_already_min"
    end
    local nextVal = math.max(0, cur - delta)
    stats:set(stat, nextVal)
    syncPlayerStats(player, syncFlag)
    return "ok", label .. "_" .. fmt(cur) .. "_to_" .. fmt(nextVal)
end

-- Igual que lowerStat pero local (CLIENTE).
function ZTC.lowerStatLocal(player, stat, percent, fallbackMax, label)
    if stat == nil then
        return "error", label .. "_stat_unavailable"
    end
    local stats = player:getStats()
    local max = ZTC.statMax(stat, fallbackMax)
    local cur = stats:get(stat)
    local delta = math.min(max * percent / 100, cur)
    if delta <= 0 then
        return "ok", label .. "_already_min"
    end
    local nextVal = math.max(0, cur - delta)
    stats:set(stat, nextVal)
    return "ok", label .. "_" .. fmt(cur) .. "_to_" .. fmt(stats:get(stat))
end

-- Lee una constante de SyncPlayerStatsPacket mediante una funcion getter, para capturar
-- el motivo del fallo. Devuelve: valor | nil, mensajeDeError
function ZTC.syncFlag(getter)
    local ok, v = pcall(getter)
    if not ok then
        return nil, tostring(v)
    end
    if v == nil then
        return nil, "field_is_nil"
    end
    return v, nil
end

-- Mascara de sincronizacion de una estadistica. En 42.19 la clase SyncPlayerStatsPacket no tiene
-- constantes Stat_*; ofrece el metodo estatico getBitMaskForStat(CharacterStat).
-- Devuelve: mascara | nil, motivo
function ZTC.statMask(stat, fallback)
    if stat == nil then
        return nil, "stat_unavailable"
    end
    local ok, v = pcall(function() return SyncPlayerStatsPacket.getBitMaskForStat(stat) end)
    if ok and type(v) == "number" and v > 0 then
        return v, nil
    end
    if fallback then
        return fallback, nil
    end
    return nil, ok and ("mask_" .. tostring(v)) or tostring(v)
end

-- ---------------------------------------------------------------------------
-- Estadisticas: volcado de diagnostico y lista de nombres (CharacterStat de 42.19)
-- ---------------------------------------------------------------------------
ZTC.STAT_NAMES = { "ANGER", "BOREDOM", "DISCOMFORT", "ENDURANCE", "FATIGUE", "FITNESS", "FOOD_SICKNESS",
    "HUNGER", "IDLENESS", "INTOXICATION", "MORALE", "NICOTINE_WITHDRAWAL", "PAIN", "PANIC", "POISON",
    "SANITY", "SICKNESS", "STRESS", "TEMPERATURE", "THIRST", "UNHAPPINESS", "WETNESS", "ZOMBIE_FEVER",
    "ZOMBIE_INFECTION" }

function ZTC.dumpStats(player)
    local stats = player:getStats()
    local parts = {}
    for _, name in ipairs(ZTC.STAT_NAMES) do
        local ok, v = pcall(function() return stats:get(CharacterStat[name]) end)
        if ok and type(v) == "number" then
            parts[#parts + 1] = name .. "=" .. tostring(math.floor(v * 100 + 0.5) / 100)
        end
    end
    local extra = {}
    local function probe(label, fn)
        local ok, v = pcall(fn)
        if ok and v ~= nil then
            extra[#extra + 1] = label .. "=" .. (type(v) == "number" and tostring(math.floor(v * 100 + 0.5) / 100) or tostring(v))
        end
    end
    probe("effFatigue", function() return player:getEffectiveFatigue() end)
    probe("fatigueMod", function() return player:getFatigueMod() end)
    probe("pills", function() return player:getSleepingTabletEffect() end)
    probe("asleep", function() return player:isAsleep() end)
    return table.concat(parts, " ") .. " | " .. table.concat(extra, " ")
end

-- Que clases de Java estan accesibles desde Lua (se registra al arrancar, para planificar presets).
function ZTC.diagExposure(context)
    ZTC.log("diag exposicion [" .. context .. "]: AmbientStreamManager=" .. type(AmbientStreamManager)
        .. " CharacterTraitDefinition=" .. type(CharacterTraitDefinition)
        .. " SurvivorDesc=" .. type(SurvivorDesc) .. " HumanVisual=" .. type(HumanVisual)
        .. " BuildingDef=" .. type(BuildingDef) .. " RoomDef=" .. type(RoomDef)
        .. " HairStyles=" .. type(HairStyles) .. " getHairStylesInstance=" .. type(getHairStylesInstance)
        .. " ISWearClothing=" .. type(ISWearClothing) .. " ISEquipWeaponAction=" .. type(ISEquipWeaponAction))
end

-- ---------------------------------------------------------------------------
-- Curacion (comun a servidor y cliente)
-- La infeccion por mordida es la estadistica ZOMBIE_INFECTION (y ZOMBIE_FEVER la fiebre): no esta
-- en las partes del cuerpo, por eso RestoreToFullHealth() no la cura.
-- ---------------------------------------------------------------------------
ZTC.ILLNESS = { "ZOMBIE_INFECTION", "ZOMBIE_FEVER", "SICKNESS", "POISON", "FOOD_SICKNESS", "PAIN",
    "INTOXICATION", "NICOTINE_WITHDRAWAL" }
ZTC.VITALS = { "HUNGER", "THIRST", "FATIGUE", "ENDURANCE", "PANIC", "STRESS", "BOREDOM", "UNHAPPINESS",
    "ANGER", "DISCOMFORT" }

local PART_FIXES = {
    function(bp) bp:RestoreToFullHealth() end,
    function(bp) bp:SetBitten(false) end,
    function(bp) bp:SetInfected(false) end,
    function(bp) bp:SetFakeInfected(false) end,
    function(bp) bp:setScratched(false, true) end,
    function(bp) bp:setCut(false) end,
    function(bp) bp:setBleeding(false) end,
    function(bp) bp:setDeepWounded(false) end,
    function(bp) bp:setFractureTime(0) end,
    function(bp) bp:setHaveBullet(false, 0) end,
    function(bp) bp:setHaveGlass(false) end,
    function(bp) bp:setInfectedWound(false) end,
    function(bp) bp:setWoundInfectionLevel(0) end,
    function(bp) bp:setBurnTime(0) end,
    function(bp) bp:setAdditionalPain(0) end,
    function(bp) bp:setBleedingTime(0) end,
    function(bp) bp:setBiteTime(0) end,
    function(bp) bp:setScratchTime(0) end,
    function(bp) bp:setCutTime(0) end,
    function(bp) bp:setStiffness(0) end,
}

-- Limpia todas las heridas. Si syncParts=true (servidor), sincroniza cada parte con
-- syncBodyPart(bp, 0xFFFFFFFFFFF) (patron verificado en server/ClientCommands.lua:602).
-- Devuelve: partes procesadas, partes sincronizadas.
function ZTC.healBody(player, syncParts)
    local body = player:getBodyDamage()
    pcall(function() body:RestoreToFullHealth() end)
    pcall(function() body:setInfected(false) end)
    pcall(function() body:setInfectionTime(-1) end)
    pcall(function() body:setInfectionMortalityDuration(-1) end)
    pcall(function() body:setIsFakeInfected(false) end)
    local done, synced = 0, 0
    local okP, parts = pcall(function() return body:getBodyParts() end)
    if okP and parts then
        for i = 0, parts:size() - 1 do
            local bp = parts:get(i)
            for _, fix in ipairs(PART_FIXES) do
                pcall(fix, bp)
            end
            if syncParts and type(syncBodyPart) == "function" then
                if pcall(syncBodyPart, bp, 0xFFFFFFFFFFF) then
                    synced = synced + 1
                end
            end
            done = done + 1
        end
    end
    return done, synced
end

-- Resetea las estadisticas de enfermedad (y opcionalmente las vitales).
-- Devuelve: cuantas se resetearon, lista de mascaras de sincronizacion.
function ZTC.resetStats(player, includeVitals)
    local stats = player:getStats()
    local names = {}
    for _, n in ipairs(ZTC.ILLNESS) do names[#names + 1] = n end
    if includeVitals then
        for _, n in ipairs(ZTC.VITALS) do names[#names + 1] = n end
    end
    local reset, masks = 0, {}
    for _, name in ipairs(names) do
        local stat = CharacterStat[name]
        if stat ~= nil and pcall(function() stats:reset(stat) end) then
            reset = reset + 1
            local mask = ZTC.statMask(stat)
            if mask then masks[#masks + 1] = mask end
        end
    end
    return reset, masks
end
