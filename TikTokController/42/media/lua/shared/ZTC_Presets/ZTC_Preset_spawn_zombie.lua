-- Preset: spawn_zombie (servidor)
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "spawn_zombie",
    where = "server",
    description = "Genera zombis alrededor del jugador.",
    example = "spawn_zombie quantity=5 radius=20",
    args = {
        { name = "quantity",   type = "int", default = 1,  min = 1, max = 50, description = "Cantidad de zombis." },
        { name = "radius",     type = "int", default = 20, min = 5, max = 50, description = "Distancia maxima en casillas." },
        { name = "min_radius", type = "int", default = 8,  min = 0, max = 30, description = "Distancia minima en casillas." },
    },
    run = function(ctx, args)
        local n, err = ZTC.spawnZombiesAround(ctx.player, args.quantity, args.radius, args.min_radius)
        return ZTC.spawnResult(n, args.quantity, err)
    end,
}
