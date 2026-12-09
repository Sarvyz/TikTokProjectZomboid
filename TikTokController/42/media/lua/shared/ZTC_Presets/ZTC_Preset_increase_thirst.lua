-- Preset: increase_thirst (servidor)
-- Sincronizacion con SyncPlayerStatsPacket.getBitMaskForStat(CharacterStat.THIRST).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "increase_thirst",
    where = "server",
    description = "Aumenta la sed del personaje.",
    example = "increase_thirst amount=10",
    args = {
        { name = "amount", type = "int", default = 10, min = 1, max = 100, description = "Porcentaje del maximo a sumar." },
    },
    run = function(ctx, args)
        local stat = CharacterStat.THIRST
        local flag, ferr = ZTC.statMask(stat)
        return ZTC.raiseStat(ctx.player, stat, args.amount, flag, 1, "thirst", ferr)
    end,
}
