-- Preset: give_loadout (SERVIDOR + CLIENTE)
-- Servidor: crea el arma (precargada antes de enviarla), cargadores llenos, municion y armadura,
-- y los equipa de forma INSTANTANEA siguiendo el patron de ISClothingExtraAction / ISEquipWeaponAction
-- (setWornItem + sendClothing + syncVisuals y setPrimaryHandItem/setSecondaryHandItem + sendEquip).
-- Cliente: refresca el modelo visual y el inventario.
-- Identificadores tomados de media/scripts de 42.19: Base.AssaultRifle (+ Base.556Clip, municion 556),
-- Base.AssaultRifle2 (M14, Base.M14Clip, 308), Base.HuntingRifle (308), Base.Pistol (Base.9mmClip, 9mm)...
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local ID_PATTERN = "^[%w_]+%.[%w_]+$"
local MAX_TOTAL_ITEMS = 400

local function split(list)
    local out = {}
    for token in string.gmatch(list, "[^,]+") do
        local t = string.gsub(token, "^%s+", "")
        t = string.gsub(t, "%s+$", "")
        if t ~= "" and t ~= "none" then
            out[#out + 1] = t
        end
    end
    return out
end

-- Crea 'count' objetos, ejecuta optional setupFn(item) ANTES de sendAddItemToContainer
-- para que los cambios (balas, cargador, recamara) viajen en el paquete inicial al cliente.
local function addItems(inv, fullType, count, setupFn)
    local list = {}
    for i = 1, count do
        local ok, item = pcall(function() return inv:AddItem(fullType) end)
        if ok and item then
            if setupFn then
                pcall(setupFn, item)
            end
            sendAddItemToContainer(inv, item)
            list[#list + 1] = item
        end
    end
    return list
end

local function preloadWeapon(item)
    local pre = {}
    local okExt, usesExt = pcall(function() return item:usesExternalMagazine() end)
    if (not okExt or usesExt) and pcall(function() item:setContainsClip(true) end) then
        pre[#pre + 1] = "clip"
    end
    local okM, maxAmmo = pcall(function() return item:getMaxAmmo() end)
    local ammoToLoad = (okM and type(maxAmmo) == "number" and maxAmmo > 0) and maxAmmo or 30
    if pcall(function() item:setCurrentAmmoCount(ammoToLoad) end) then
        pre[#pre + 1] = "ammo" .. tostring(ammoToLoad)
    end
    local okCh, hasCh = pcall(function() return item:haveChamber() end)
    if (not okCh or hasCh) and pcall(function() item:setRoundChambered(true) end) then
        pre[#pre + 1] = "chamber"
    end
    return pre
end

local function preloadMagazine(item)
    local okM, maxAmmo = pcall(function() return item:getMaxAmmo() end)
    if okM and type(maxAmmo) == "number" and maxAmmo > 0 then
        pcall(function() item:setCurrentAmmoCount(maxAmmo) end)
    end
end

local function equipArmorInstant(player, item)
    local loc = nil
    local okC, isCont = pcall(function() return item:IsInventoryContainer() end)
    if okC and isCont then
        local okE, eq = pcall(function() return item:canBeEquipped() end)
        if okE and eq and eq ~= "" then
            loc = eq
        end
    end
    if not loc then
        local okL, bl = pcall(function() return item:getBodyLocation() end)
        if okL and bl and bl ~= "" then
            loc = bl
        end
    end
    if not loc then
        return false
    end
    local okW = pcall(function()
        player:setWornItem(loc, item)
        sendClothing(player, loc, item)
    end)
    return okW
end

local function equipWeaponInstant(player, weapon)
    local ok = pcall(function()
        local twoHands = false
        local okT, th = pcall(function() return weapon:isTwoHandWeapon() end)
        if okT and th then twoHands = true end
        player:setPrimaryHandItem(nil)
        if twoHands then
            player:setSecondaryHandItem(nil)
            player:setPrimaryHandItem(weapon)
            player:setSecondaryHandItem(weapon)
        else
            local sec = player:getSecondaryHandItem()
            if sec and (sec == weapon or (sec.isRequiresEquippedBothHands and sec:isRequiresEquippedBothHands())) then
                player:setSecondaryHandItem(nil)
            end
            player:setPrimaryHandItem(weapon)
        end
        sendEquip(player)
    end)
    return ok
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "give_loadout",
    where = "both",
    description = "Da un arma cargada con cargadores llenos, municion y armadura y los equipa al instante.",
    example = "give_loadout weapon=Base.AssaultRifle ammo_count=60",
    args = {
        { name = "weapon",     type = "string", default = "Base.AssaultRifle",  max = 60,  description = "Arma ('none' = ninguna)." },
        { name = "magazine",   type = "string", default = "Base.556Clip",       max = 60,  description = "Cargador del arma ('none' = ninguno)." },
        { name = "magazines",  type = "int",    default = 3, min = 0, max = 10,            description = "Cantidad de cargadores llenos." },
        { name = "ammo",       type = "string", default = "Base.556Bullets",    max = 60,  description = "Municion suelta ('none' = ninguna)." },
        { name = "ammo_count", type = "int",    default = 60, min = 0, max = 300,          description = "Cantidad de balas sueltas." },
        { name = "armor",      type = "string", default = "Base.Vest_BulletSWAT,Base.Hat_RiotHelmet", max = 200, description = "Prendas separadas por coma ('none' = ninguna)." },
        { name = "equip",      type = "bool",   default = true,                            description = "true = equipar al instante." },
    },
    run = function(ctx, args)
        local ids = split(args.weapon)
        for _, a in ipairs(split(args.armor)) do ids[#ids + 1] = a end
        for _, a in ipairs({ args.magazine, args.ammo }) do
            if a ~= "none" then ids[#ids + 1] = a end
        end
        for _, id in ipairs(ids) do
            if not string.find(id, ID_PATTERN) then
                return "error", "bad_item_id:" .. string.sub(id, 1, 30)
            end
        end
        if args.magazines + args.ammo_count + #ids > MAX_TOTAL_ITEMS then
            return "error", "too_many_items"
        end
        local player = ctx.player
        local inv = player:getInventory()
        local report, missing = {}, {}

        local weaponType = split(args.weapon)[1]
        local weaponItem, preInfo = nil, nil
        if weaponType then
            local created = addItems(inv, weaponType, 1, function(it)
                preInfo = preloadWeapon(it)
            end)
            weaponItem = created[1]
            report[#report + 1] = "weapon_" .. tostring(#created)
            if #created == 0 then missing[#missing + 1] = weaponType end
        end
        if args.magazine ~= "none" and args.magazines > 0 then
            local created = addItems(inv, args.magazine, args.magazines, preloadMagazine)
            report[#report + 1] = "mags_" .. tostring(#created)
            if #created == 0 then missing[#missing + 1] = args.magazine end
        end
        if args.ammo ~= "none" and args.ammo_count > 0 then
            local created = addItems(inv, args.ammo, args.ammo_count, nil)
            report[#report + 1] = "ammo_" .. tostring(#created)
            if #created == 0 then missing[#missing + 1] = args.ammo end
        end
        local armorItems = {}
        for _, a in ipairs(split(args.armor)) do
            local created = addItems(inv, a, 1, nil)
            if #created == 0 then
                missing[#missing + 1] = a
            else
                armorItems[#armorItems + 1] = created[1]
            end
        end
        report[#report + 1] = "armor_" .. tostring(#armorItems)

        if preInfo then
            report[#report + 1] = "preload_" .. (#preInfo > 0 and table.concat(preInfo, "+") or "none")
        end

        local equipped = 0
        if args.equip then
            for _, item in ipairs(armorItems) do
                if equipArmorInstant(player, item) then
                    equipped = equipped + 1
                end
            end
            if #armorItems > 0 then
                pcall(syncVisuals, player)
            end
            if weaponItem and equipWeaponInstant(player, weaponItem) then
                equipped = equipped + 1
            end
            report[#report + 1] = "equipped_" .. tostring(equipped)
        end

        if #missing == #ids and #ids > 0 then
            return "error", "unknown_items:" .. table.concat(missing, ",")
        end
        if #missing > 0 then
            report[#report + 1] = "unknown:" .. table.concat(missing, ",")
        end
        return "ok", table.concat(report, ";")
    end,
    runClient = function(ctx, args)
        pcall(function() ctx.player:resetModelNextFrame() end)
        pcall(triggerEvent, "OnClothingUpdated", ctx.player)
        return "ok", args.equip and "refreshed" or "equip_skipped"
    end,
}
