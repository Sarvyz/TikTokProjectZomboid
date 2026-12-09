-- Preset: give_loadout (SERVIDOR + CLIENTE)
-- Servidor: anade al inventario el arma, cargadores, municion y armadura (AddItem + sendAddItemToContainer)
-- e intenta precargar el arma. Cliente: espera a que los objetos lleguen y los equipa con las acciones
-- cronometradas del juego (ISWearClothing / ISEquipWeaponAction); el movimiento puede cancelarlas.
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

local function addItems(inv, fullType, count)
    local first, added = nil, 0
    for i = 1, count do
        local ok, item = pcall(function() return inv:AddItem(fullType) end)
        if ok and item then
            sendAddItemToContainer(inv, item)
            added = added + 1
            first = first or item
        end
    end
    return added, first
end

local function findByType(player, fullType)
    local items = player:getInventory():getItems()
    for i = 0, items:size() - 1 do
        local it = items:get(i)
        if it:getFullType() == fullType then
            return it
        end
    end
    return nil
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "give_loadout",
    where = "both",
    async = true,
    description = "Da un arma con municion y armadura y los equipa automaticamente.",
    example = "give_loadout weapon=Base.AssaultRifle ammo_count=60",
    args = {
        { name = "weapon",     type = "string", default = "Base.AssaultRifle",  max = 60,  description = "Arma ('none' = ninguna)." },
        { name = "magazine",   type = "string", default = "Base.556Clip",       max = 60,  description = "Cargador del arma ('none' = ninguno)." },
        { name = "magazines",  type = "int",    default = 3, min = 0, max = 10,            description = "Cantidad de cargadores." },
        { name = "ammo",       type = "string", default = "Base.556Bullets",    max = 60,  description = "Municion suelta ('none' = ninguna)." },
        { name = "ammo_count", type = "int",    default = 60, min = 0, max = 300,          description = "Cantidad de balas sueltas." },
        { name = "armor",      type = "string", default = "Base.Vest_BulletSWAT,Base.Hat_RiotHelmet", max = 200, description = "Prendas separadas por coma ('none' = ninguna)." },
        { name = "equip",      type = "bool",   default = true,                            description = "true = equipar automaticamente." },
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
        local inv = ctx.player:getInventory()
        local report, missing = {}, {}

        local weaponType = split(args.weapon)[1]
        local weaponItem
        if weaponType then
            local n, it = addItems(inv, weaponType, 1)
            weaponItem = it
            report[#report + 1] = "weapon_" .. tostring(n)
            if n == 0 then missing[#missing + 1] = weaponType end
        end
        if args.magazine ~= "none" and args.magazines > 0 then
            local n = addItems(inv, args.magazine, args.magazines)
            report[#report + 1] = "mags_" .. tostring(n)
            if n == 0 then missing[#missing + 1] = args.magazine end
        end
        if args.ammo ~= "none" and args.ammo_count > 0 then
            local n = addItems(inv, args.ammo, args.ammo_count)
            report[#report + 1] = "ammo_" .. tostring(n)
            if n == 0 then missing[#missing + 1] = args.ammo end
        end
        local armorTypes = {}
        for _, a in ipairs(split(args.armor)) do
            local n = addItems(inv, a, 1)
            if n == 0 then missing[#missing + 1] = a else armorTypes[#armorTypes + 1] = a end
        end
        report[#report + 1] = "armor_" .. tostring(#armorTypes)

        -- intento (sin verificar en 42.19) de dejar el arma cargada; se informa de lo que funciona
        if weaponItem then
            local pre = {}
            if pcall(function() weaponItem:setContainsClip(true) end) then pre[#pre + 1] = "clip" end
            if pcall(function() weaponItem:setCurrentAmmoCount(30) end) then pre[#pre + 1] = "ammo" end
            if pcall(function() weaponItem:setRoundChambered(true) end) then pre[#pre + 1] = "chamber" end
            report[#report + 1] = "preload_" .. (#pre > 0 and table.concat(pre, "+") or "none")
        end
        if #missing == #ids and #ids > 0 then
            return "error", "unknown_items:" .. table.concat(missing, ",")
        end
        if #missing > 0 then
            report[#report + 1] = "unknown:" .. table.concat(missing, ",")
        end
        return "ok", table.concat(report, ";"), { weapon = weaponType or "", armor = table.concat(armorTypes, ",") }
    end,
    runClient = function(ctx, args)
        if not args.equip then
            ctx.reply("ok", "equip_skipped")
            return
        end
        local wanted = {}
        for token in string.gmatch(tostring(ctx.extra.armor or ""), "[^,]+") do wanted[#wanted + 1] = { type = token, armor = true } end
        local w = tostring(ctx.extra.weapon or "")
        if w ~= "" then wanted[#wanted + 1] = { type = w, armor = false } end
        if #wanted == 0 then
            ctx.reply("ok", "nothing_to_equip")
            return
        end
        local waited, handler = 0, nil
        handler = function()
            waited = waited + 1
            if waited % 10 ~= 0 then
                return
            end
            local queued, found = 0, {}
            for _, w2 in ipairs(wanted) do
                found[#found + 1] = findByType(ctx.player, w2.type)
            end
            local all = true
            for i = 1, #wanted do
                if not found[i] then all = false end
            end
            if all or waited >= 600 then
                Events.OnTick.Remove(handler)
                for i, w2 in ipairs(wanted) do
                    local item = found[i]
                    if item then
                        local ok = pcall(function()
                            if w2.armor then
                                ISTimedActionQueue.add(ISWearClothing:new(ctx.player, item, 50))
                            else
                                ISTimedActionQueue.add(ISEquipWeaponAction:new(ctx.player, item, 50, true, item:isTwoHandWeapon()))
                            end
                        end)
                        if ok then queued = queued + 1 end
                    end
                end
                if queued == 0 then
                    ctx.reply("error", "items_not_found_on_client")
                else
                    ctx.reply("ok", "equipping_" .. tostring(queued) .. "_of_" .. tostring(#wanted))
                end
            end
        end
        Events.OnTick.Add(handler)
    end,
}
