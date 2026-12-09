-- Preset: message (se ejecuta en el CLIENTE)
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "message",
    where = "client",
    description = "Muestra un texto sobre el personaje.",
    example = "message text=Gracias por el regalo",
    args = {
        { name = "text", type = "string", max = 120, description = "Texto a mostrar (solo ASCII por ahora)." },
    },
    run = function(ctx, args)
        local player = ctx.player
        if not player then
            return "error", "no_player"
        end
        local used = {}
        -- setHaloNote(texto, r, g, b, duracion): firma tomada de ISMoveableSpriteProps.lua
        if pcall(function() player:setHaloNote(args.text, 255, 255, 255, 300) end) then
            used[#used + 1] = "halo"
        end
        if pcall(function() player:Say(args.text) end) then
            used[#used + 1] = "say"
        end
        if #used == 0 then
            return "error", "no_display_method"
        end
        return "ok", table.concat(used, "+")
    end,
}
