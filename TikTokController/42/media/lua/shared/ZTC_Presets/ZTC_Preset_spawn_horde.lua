-- Preset: spawn_horde (servidor). Misma logica que spawn_zombie con limites y valores de horda.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "spawn_horde",
    where = "server",
    description = "Genera una horda numerosa alrededor del jugador.",
    example = "spawn_horde quantity=30 radius=40",
    args = {
        { name = "quantity",   type = "int", default = 30, min = 1,  max = 200, description = "Cantidad de zombis de la horda." },
        { name = "radius",     type = "int", default = 40, min = 10, max = 60,  description = "Distancia maxima en casillas." },
        { name = "min_radius", type = "int", default = 15, min = 0,  max = 40,  description = "Distancia minima en casillas." },
    },
    run = function(ctx, args)
        local n, err = ZTC.spawnZombiesAround(ctx.player, args.quantity, args.radius, args.min_radius)
        return ZTC.spawnResult(n, args.quantity, err)
    end,
}
