-- Preset: shout (CLIENTE). Callout(boolean) es el que usa el menu de emotes del juego.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "shout",
    where = "client",
    description = "El personaje grita (el ruido atrae a los zombis cercanos).",
    example = "shout loud=true",
    args = {
        { name = "loud", type = "bool", default = true, description = "true = grito fuerte; false = llamada normal." },
    },
    run = function(ctx, args)
        local ok, err = pcall(function() ctx.player:Callout(args.loud) end)
        if not ok then
            return "error", string.sub(tostring(err), 1, 80)
        end
        return "ok", args.loud and "shout_loud" or "shout"
    end,
}
