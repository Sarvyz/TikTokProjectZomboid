-- Preset: increase_fatigue (SERVIDOR + CLIENTE)
-- Verificado en projectzomboid.jar (IsoGameCharacter.calculateStats):
-- si SleepAllowed=false o SleepNeeded=false en ztc.ini, el juego resetea CharacterStat.FATIGUE a 0
-- en cada tick. Se comprueba antes de aplicarlo para avisar claramente si falta activarlo.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local function isSleepEnabled()
    if type(getServerOptions) ~= "function" then
        return true, "unknown"
    end
    local ok, allowed, needed = pcall(function()
        local opts = getServerOptions()
        return opts:getBoolean("SleepAllowed"), opts:getBoolean("SleepNeeded")
    end)
    if not ok then
        return true, "check_err"
    end
    if not allowed or not needed then
        return false, "SleepAllowed=" .. tostring(allowed) .. ";SleepNeeded=" .. tostring(needed)
    end
    return true, "ok"
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "increase_fatigue",
    where = "both",
    description = "Aumenta el cansancio (sueno) del personaje. Requiere SleepAllowed=true y SleepNeeded=true en ztc.ini.",
    example = "increase_fatigue amount=20",
    args = {
        { name = "amount", type = "int", default = 20, min = 1, max = 100, description = "Porcentaje del maximo a sumar." },
    },
    run = function(ctx, args)
        local enabled, info = isSleepEnabled()
        if not enabled then
            return "error", "sleep_disabled_in_server_ini:" .. info
        end
        local mask, err = ZTC.statMask(CharacterStat.FATIGUE)
        return ZTC.raiseStat(ctx.player, CharacterStat.FATIGUE, args.amount, mask, 1, "fatigue", err)
    end,
    runClient = function(ctx, args)
        return ZTC.raiseStatLocal(ctx.player, CharacterStat.FATIGUE, args.amount, 1, "fatigue")
    end,
}
