-- Preset: drain_endurance (SERVIDOR + CLIENTE)
-- Reduce la resistencia fisica (CharacterStat.ENDURANCE: 1 = descansado, 0 = exhausto).
-- Provoca agotamiento general (icono de pulmones, no poder correr, golpes debiles) sin necesitar
-- que el sueno (SleepNeeded) este activado en el servidor.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "drain_endurance",
    where = "both",
    description = "Agota la resistencia fisica del personaje (cansancio general, no puede correr).",
    example = "drain_endurance amount=70",
    args = {
        { name = "amount", type = "int", default = 50, min = 1, max = 100, description = "Porcentaje de resistencia a quitar." },
    },
    run = function(ctx, args)
        local mask, err = ZTC.statMask(CharacterStat.ENDURANCE)
        return ZTC.lowerStat(ctx.player, CharacterStat.ENDURANCE, args.amount, mask, 1, "endurance", err)
    end,
    runClient = function(ctx, args)
        return ZTC.lowerStatLocal(ctx.player, CharacterStat.ENDURANCE, args.amount, 1, "endurance")
    end,
}
