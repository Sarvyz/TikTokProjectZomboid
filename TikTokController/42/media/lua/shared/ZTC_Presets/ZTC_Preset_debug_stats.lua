-- Presets de diagnostico: valores de todas las estadisticas (CharacterStat) del jugador.
-- debug_stats lee la copia del CLIENTE; debug_stats_server la del SERVIDOR. Comparar ambas
-- (y estando cansado/descansado) ayuda a entender que estadistica gobierna cada sintoma.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "debug_stats", where = "client",
    description = "Diagnostico: valores de las estadisticas segun el cliente.",
    example = "debug_stats", args = {},
    run = function(ctx, args) return "ok", "CLIENT " .. ZTC.dumpStats(ctx.player) end,
}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "debug_stats_server", where = "server",
    description = "Diagnostico: valores de las estadisticas segun el servidor.",
    example = "debug_stats_server", args = {},
    run = function(ctx, args) return "ok", "SERVER " .. ZTC.dumpStats(ctx.player) end,
}
