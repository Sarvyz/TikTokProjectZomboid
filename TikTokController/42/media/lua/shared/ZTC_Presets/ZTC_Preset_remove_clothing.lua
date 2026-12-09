-- Preset: remove_clothing (CLIENTE)
-- delete=true (por defecto): la ropa puesta desaparece al instante. Secuencia copiada de
--   ISRemoveItemTool.removeItem (herramienta de administracion): DoRemoveItem + sendRemoveItemFromContainer,
--   removeAttachedItem, removeFromHands, removeWornItem(item,false) y triggerEvent("OnClothingUpdated").
-- delete=false: acciones cronometradas ISUnequipAction (la ropa queda en el inventario; el movimiento las cancela).
-- IMPORTANTE (42.19): borrar objetos desde el cliente envia el paquete SyncItemDelete, que el
-- anticheat solo permite a administradores (si no, el servidor expulsa al jugador:
-- "anti-cheat=Capability reason=Packet/SyncItemDelete"). Por eso delete=true solo se aplica si
-- el jugador es admin; en otro caso se usa la version animada.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local function isAdmin(player)
    local ok, lvl = pcall(function() return player:getAccessLevel() end)
    return ok and type(lvl) == "string" and string.lower(lvl) == "admin"
end

local function deleteWornItem(player, item)
    local src = item:getContainer()
    if src then
        src:DoRemoveItem(item)
        sendRemoveItemFromContainer(src, item)
    end
    player:removeAttachedItem(item)
    if not player:isEquipped(item) then
        return
    end
    player:removeFromHands(item)
    player:removeWornItem(item, false)
    triggerEvent("OnClothingUpdated", player)
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "remove_clothing",
    where = "client",
    description = "Quita la ropa: desaparece al instante (delete=true, solo admin) o se la quita poco a poco.",
    example = "remove_clothing quantity=30 delete=true",
    args = {
        { name = "quantity", type = "int",  default = 30,   min = 1, max = 30, description = "Maximo de prendas a quitar." },
        { name = "delete",   type = "bool", default = true, description = "true = eliminar al instante; false = quitar con animacion." },
    },
    run = function(ctx, args)
        local player = ctx.player
        local worn = player:getWornItems()
        local items = {}
        for i = 0, worn:size() - 1 do
            if #items >= args.quantity then
                break
            end
            local entry = worn:get(i)
            local item = entry and entry:getItem()
            if item then
                items[#items + 1] = item
            end
        end
        if #items == 0 then
            return "error", "nothing_worn"
        end

        local note = ""
        if args.delete and not isAdmin(player) then
            note = "not_admin;"
        elseif args.delete then
            local removed, lastErr = 0, nil
            for _, item in ipairs(items) do
                local ok, err = pcall(deleteWornItem, player, item)
                if ok then
                    removed = removed + 1
                else
                    lastErr = tostring(err)
                end
            end
            if removed > 0 then
                return "ok", "deleted_" .. tostring(removed) .. "_of_" .. tostring(#items)
            end
            note = "delete_failed;" .. string.sub(lastErr or "", 1, 50) .. ";"
        end

        for _, item in ipairs(items) do
            ISTimedActionQueue.add(ISUnequipAction:new(player, item, 50))
        end
        return "ok", note .. "unequipping_" .. tostring(#items)
    end,
}
