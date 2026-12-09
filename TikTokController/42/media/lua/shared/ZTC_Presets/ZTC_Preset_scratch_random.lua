-- Preset: scratch_random (SERVIDOR + CLIENTE) - v2
-- El servidor elige las partes y aplica setScratched(true, true); el cliente repite sobre las mismas
-- partes (indices enviados en 'extra') para verlo al instante. protect=true venda y pone la infeccion
-- de la herida a 0 (setScratched no marca el rasguno como de zombi: la infeccion zombi solo viene de mordidas).
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local function scratch(bp, protect)
    if not pcall(function() bp:setScratched(true, true) end) then
        return false
    end
    if protect then
        pcall(function() bp:setBandaged(true, 10) end)
        pcall(function() bp:setWoundInfectionLevel(0) end)
        pcall(function() bp:setInfectedWound(false) end)
    end
    return true
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "scratch_random",
    where = "both",
    description = "Le hace un rasguno a una parte del cuerpo al azar (sin riesgo de infeccion con protect=true).",
    example = "scratch_random count=1 protect=true",
    args = {
        { name = "count",   type = "int",  default = 1,    min = 1, max = 5, description = "Cantidad de rasgunos." },
        { name = "protect", type = "bool", default = true, description = "true = vendar y descartar infeccion de la herida." },
    },
    run = function(ctx, args)
        local parts = ctx.player:getBodyDamage():getBodyParts()
        local n = parts:size()
        if n == 0 then
            return "error", "no_body_parts"
        end
        local idx, names = {}, {}
        for k = 1, args.count do
            for attempt = 1, 8 do
                local i = ZombRand(n)
                local bp = parts:get(i)
                if not bp:scratched() and scratch(bp, args.protect) then
                    if type(syncBodyPart) == "function" then
                        pcall(syncBodyPart, bp, 0xFFFFFFFFFFF)
                    end
                    idx[#idx + 1] = tostring(i)
                    local okN, nm = pcall(function() return BodyPartType.ToString(bp:getType()) end)
                    names[#names + 1] = okN and tostring(nm) or "?"
                    break
                end
            end
        end
        if #idx == 0 then
            return "error", "no_scratch_applied"
        end
        pcall(sendDamage, ctx.player)
        return "ok", "scratched_" .. tostring(#idx) .. ":" .. table.concat(names, ","), { parts = table.concat(idx, ",") }
    end,
    runClient = function(ctx, args)
        local parts = ctx.player:getBodyDamage():getBodyParts()
        local done = 0
        for token in string.gmatch(tostring(ctx.extra.parts or ""), "%d+") do
            local bp = parts:get(tonumber(token))
            if bp and scratch(bp, args.protect) then
                done = done + 1
            end
        end
        return "ok", "mirrored_" .. tostring(done)
    end,
}
