-- Preset: remove_random_item (servidor)
-- Solo elimina objetos del inventario principal que no estan equipados ni en la hotbar.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "remove_random_item",
    where = "server",
    description = "Elimina objetos al azar del inventario (no toca lo equipado).",
    example = "remove_random_item quantity=3",
    args = {
        { name = "quantity", type = "int", default = 1, min = 1, max = 20, description = "Cantidad de objetos a eliminar." },
    },
    run = function(ctx, args)
        local cands, inv = ZTC.removableItems(ctx.player)
        if #cands == 0 then
            return "error", "no_removable_items"
        end
        local removed, names, lastErr = 0, {}, nil
        for i = 1, args.quantity do
            if #cands == 0 then
                break
            end
            local item = table.remove(cands, ZombRand(#cands) + 1)
            local ok, err = pcall(ZTC.removeItem, inv, item)
            if ok then
                removed = removed + 1
                names[#names + 1] = item:getFullType()
            else
                lastErr = tostring(err)
            end
        end
        if removed == 0 then
            return "error", "remove_failed;" .. string.sub(lastErr or "", 1, 60)
        end
        return "ok", string.sub("removed_" .. removed .. ":" .. table.concat(names, ","), 1, 110)
    end,
}
