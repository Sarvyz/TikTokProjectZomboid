-- Preset: spawn_item (servidor)
-- inv:AddItem("Modulo.Item") + sendAddItemToContainer(inv, item), patron de server/ClientCommands.lua.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "spawn_item",
    where = "server",
    description = "Anade un objeto al inventario (por ejemplo Base.Axe).",
    example = "spawn_item item=Base.Axe quantity=1",
    args = {
        { name = "item",     type = "string", max = 60, description = "Identificador completo, p. ej. Base.Axe." },
        { name = "quantity", type = "int", default = 1, min = 1, max = 20, description = "Cantidad de unidades." },
    },
    run = function(ctx, args)
        if not string.find(args.item, "^[%w_]+%.[%w_]+$") then
            return "error", "bad_item_id"
        end
        local inv = ctx.player:getInventory()
        local added = 0
        for i = 1, args.quantity do
            local ok, item = pcall(function() return inv:AddItem(args.item) end)
            if ok and item then
                sendAddItemToContainer(inv, item)
                added = added + 1
            end
        end
        if added == 0 then
            return "error", "unknown_item"
        end
        return "ok", "added_" .. tostring(added) .. ":" .. args.item
    end,
}
