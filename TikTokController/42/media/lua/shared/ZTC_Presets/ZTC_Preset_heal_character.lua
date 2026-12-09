-- Preset: heal_character (SERVIDOR + CLIENTE) - v3
-- En 42.19 multijugador el servidor manda sobre el cuerpo y las estadisticas: un cambio hecho solo en
-- el cliente se sobrescribe (la infeccion siguio subiendo tras la v2). Ahora se cura en el servidor,
-- se sincroniza (syncPlayerStats / sendDamage / sendPlayerStatsChange) y luego se repite en el cliente
-- para que la pantalla lo refleje al instante.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "heal_character",
    where = "both",
    description = "Cura heridas, mordidas, infeccion, fiebre, veneno y dolor (vitals=true tambien resetea hambre, sed, etc.).",
    example = "heal_character vitals=false",
    args = {
        { name = "vitals", type = "bool", default = false, description = "true = tambien resetea hambre, sed, cansancio, panico, estres..." },
    },
    run = function(ctx, args)
        local player = ctx.player
        local parts, syncedParts = ZTC.healBody(player, true)
        local reset, masks = ZTC.resetStats(player, args.vitals)
        local synced = 0
        for _, m in ipairs(masks) do
            if pcall(syncPlayerStats, player, m) then synced = synced + 1 end
        end
        local dmg = pcall(sendDamage, player) and "ok" or "na"
        pcall(sendPlayerStatsChange, player)
        return "ok", "parts_" .. tostring(parts) .. ";psync_" .. tostring(syncedParts) .. ";stats_" .. tostring(reset) .. ";sync_" .. tostring(synced) .. ";dmg_" .. dmg
    end,
    runClient = function(ctx, args)
        local parts = ZTC.healBody(ctx.player, false)
        local reset = ZTC.resetStats(ctx.player, args.vitals)
        return "ok", "parts_" .. tostring(parts) .. ";stats_" .. tostring(reset)
    end,
}
