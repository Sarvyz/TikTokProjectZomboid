-- Preset: increase_fatigue (CLIENTE)
-- En las pruebas de 42.19 el servidor no conserva el valor de la fatiga (la copia del servidor
-- vuelve a 0 entre ordenes), asi que se modifica en el cliente, que es quien la maneja.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "increase_fatigue",
    where = "client",
    description = "Aumenta el cansancio (sueno) del personaje.",
    example = "increase_fatigue amount=20",
    args = {
        { name = "amount", type = "int", default = 20, min = 1, max = 100, description = "Porcentaje del maximo a sumar." },
    },
    run = function(ctx, args)
        return ZTC.raiseStatLocal(ctx.player, CharacterStat.FATIGUE, args.amount, 1, "fatigue")
    end,
}
