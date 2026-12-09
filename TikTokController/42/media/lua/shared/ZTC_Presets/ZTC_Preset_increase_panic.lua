-- Preset: increase_panic (servidor). 0x00000100 = panico (ISApplyBandage.lua); se prefiere la
-- mascara que devuelve getBitMaskForStat y 0x100 queda como respaldo.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "increase_panic",
    where = "server",
    description = "Sube el panico del personaje.",
    example = "increase_panic amount=30",
    args = {
        { name = "amount", type = "int", default = 30, min = 1, max = 100, description = "Porcentaje del maximo a sumar." },
    },
    run = function(ctx, args)
        local flag, ferr = ZTC.statMask(CharacterStat.PANIC, 0x00000100)
        return ZTC.raiseStat(ctx.player, CharacterStat.PANIC, args.amount, flag, 100, "panic", ferr)
    end,
}
