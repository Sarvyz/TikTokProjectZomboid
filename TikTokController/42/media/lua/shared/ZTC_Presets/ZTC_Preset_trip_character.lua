-- Preset: trip_character (CLIENTE, experimental)
-- Secuencia copiada de DebugContextMenu.onTick (tropiezo/caida del jugador).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "trip_character",
    where = "client",
    description = "Hace tropezar y caer al personaje.",
    example = "trip_character",
    args = {},
    run = function(ctx, args)
        local p = ctx.player
        local ok, err = pcall(function()
            p:setBumpType("stagger")
            p:setVariable("BumpDone", false)
            p:setVariable("BumpFall", true)
            p:setVariable("BumpFallType", "pushedFront")
        end)
        if not ok then
            return "error", string.sub(tostring(err), 1, 80)
        end
        return "ok", "tripped"
    end,
}
