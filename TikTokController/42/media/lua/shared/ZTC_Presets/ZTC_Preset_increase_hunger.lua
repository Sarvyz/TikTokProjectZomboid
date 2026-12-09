-- Preset: increase_hunger (servidor)
-- Sincronizacion con SyncPlayerStatsPacket.getBitMaskForStat(CharacterStat.HUNGER).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "increase_hunger",
    where = "server",
    description = "Aumenta el hambre del personaje.",
    example = "increase_hunger amount=10",
    args = {
        { name = "amount", type = "int", default = 10, min = 1, max = 100, description = "Porcentaje del maximo a sumar." },
    },
    run = function(ctx, args)
        local stat = CharacterStat.HUNGER
        local flag, ferr = ZTC.statMask(stat)
        return ZTC.raiseStat(ctx.player, stat, args.amount, flag, 1, "hunger", ferr)
    end,
}
