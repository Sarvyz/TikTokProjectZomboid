-- Preset: clear_inventory (servidor)
-- Elimina todo el inventario principal salvo lo equipado (manos, ropa puesta, mochila puesta) y la hotbar.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "clear_inventory",
    where = "server",
    description = "Vacia el inventario (lo equipado y la hotbar se conservan).",
    example = "clear_inventory",
    args = {},
    run = function(ctx, args)
        local cands, inv = ZTC.removableItems(ctx.player)
        if #cands == 0 then
            return "error", "no_removable_items"
        end
        local removed, lastErr = 0, nil
        for _, item in ipairs(cands) do
            local ok, err = pcall(ZTC.removeItem, inv, item)
            if ok then
                removed = removed + 1
            else
                lastErr = tostring(err)
            end
        end
        if removed == 0 then
            return "error", "remove_failed;" .. string.sub(lastErr or "", 1, 60)
        end
        return "ok", "removed_" .. tostring(removed) .. "_of_" .. tostring(#cands)
    end,
}
