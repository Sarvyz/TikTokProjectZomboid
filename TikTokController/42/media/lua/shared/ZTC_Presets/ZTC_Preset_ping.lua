-- Preset: ping (diagnostico)
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "ping",
    where = "server",
    description = "Prueba de conexion: el mod responde 'pong'.",
    example = "ping",
    args = {},
    run = function(ctx, args)
        return "ok", "pong"
    end,
}
