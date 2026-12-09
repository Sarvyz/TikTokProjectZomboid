-- Preset: kill_player (CLIENTE) - DESTRUCTIVO
-- Mata al personaje. Por seguridad exige confirm=true: una regla mal escrita no puede dispararlo.
-- Prueba, por orden, tres metodos de Java (salud global del cuerpo, salud del personaje y Kill).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "kill_player",
    where = "client",
    description = "MATA al personaje (requiere confirm=true).",
    example = "kill_player confirm=true",
    args = {
        { name = "confirm", type = "bool", default = false, description = "Debe ser true para ejecutarse." },
    },
    run = function(ctx, args)
        if not args.confirm then
            return "error", "confirm_required"
        end
        local p = ctx.player
        local used = {}
        if pcall(function() p:getBodyDamage():setOverallBodyHealth(0) end) then used[#used + 1] = "body" end
        if pcall(function() p:setHealth(0) end) then used[#used + 1] = "health" end
        local dead = false
        pcall(function() dead = p:isDead() end)
        if not dead and pcall(function() p:Kill(p) end) then used[#used + 1] = "kill" end
        if #used == 0 then
            return "error", "no_method_worked"
        end
        return "ok", "methods_" .. table.concat(used, "+")
    end,
}
