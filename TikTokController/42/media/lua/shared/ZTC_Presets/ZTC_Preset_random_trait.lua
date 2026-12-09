-- Presets: add_positive_trait / add_negative_trait (SERVIDOR + CLIENTE) - v2
-- CharacterTraitDefinition.getTraits() lista las definiciones; getCost() > 0 = positivo, < 0 = negativo.
-- Se descartan los desactivados en multijugador, los que ya se tienen y los mutuamente excluyentes.
-- El servidor anade el rasgo y sincroniza (SyncXp, sendPlayerExtraInfo); el cliente lo repite (por su id)
-- para que la lista del personaje y los efectos locales coincidan. Sigue siendo experimental.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local function definitions()
    local ok, defs = pcall(function() return CharacterTraitDefinition.getTraits() end)
    if ok and defs then
        return defs
    end
    return nil
end

local function applyTrait(player, tp)
    local okA, errA = pcall(function() player:getCharacterTraits():add(tp) end)
    if not okA then
        return false, tostring(errA)
    end
    pcall(function() player:modifyTraitXPBoost(tp, true) end)
    pcall(function() player:applyCharacterTraitsRecipes() end)
    return true
end

local function pick(player, positive)
    local defs = definitions()
    if not defs then
        return nil, "trait_definitions_unavailable"
    end
    local cands = {}
    for i = 0, defs:size() - 1 do
        local d = defs:get(i)
        local okC, cost = pcall(function() return d:getCost() end)
        local okT, tp = pcall(function() return d:getType() end)
        if okC and okT and tp and ((positive and cost > 0) or (not positive and cost < 0)) then
            local usable = true
            local okM, disabled = pcall(function() return d:isDisabledInMultiplayer() end)
            if okM and disabled == true then
                usable = false
            end
            local okH, has = pcall(function() return player:hasTrait(tp) end)
            if okH and has then
                usable = false
            end
            if usable then
                local okE, ex = pcall(function() return d:getMutuallyExclusiveTraits() end)
                if okE and ex then
                    for j = 0, ex:size() - 1 do
                        local okO, owned = pcall(function() return player:hasTrait(ex:get(j)) end)
                        if okO and owned then
                            usable = false
                            break
                        end
                    end
                end
            end
            if usable then
                cands[#cands + 1] = tp
            end
        end
    end
    if #cands == 0 then
        return nil, "no_candidate_traits"
    end
    return cands[ZombRand(#cands) + 1], #cands
end

local function serverPart(ctx, positive)
    local tp, info = pick(ctx.player, positive)
    if not tp then
        return "error", info
    end
    local ok, err = applyTrait(ctx.player, tp)
    if not ok then
        return "error", "add_failed;" .. string.sub(err, 1, 60)
    end
    pcall(SyncXp, ctx.player)
    pcall(sendPlayerExtraInfo, ctx.player)
    local okN, id = pcall(function() return tp:toString() end)
    id = okN and tostring(id) or "?"
    return "ok", "added_" .. id .. ";candidates_" .. tostring(info), { trait = id }
end

local function clientPart(ctx)
    local id = tostring(ctx.extra.trait or "")
    local defs = definitions()
    if id == "" or not defs then
        return "error", "no_trait_to_mirror"
    end
    for i = 0, defs:size() - 1 do
        local okT, tp = pcall(function() return defs:get(i):getType() end)
        if okT and tp then
            local okN, name = pcall(function() return tp:toString() end)
            if okN and tostring(name) == id then
                if pcall(function() return ctx.player:hasTrait(tp) end) and ctx.player:hasTrait(tp) then
                    return "ok", "already_present"
                end
                local ok, err = applyTrait(ctx.player, tp)
                return ok and "ok" or "error", ok and "mirrored" or string.sub(err, 1, 60)
            end
        end
    end
    return "error", "trait_not_found_on_client"
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "add_positive_trait", where = "both",
    description = "Le anade un rasgo positivo al azar (experimental).",
    example = "add_positive_trait", args = {},
    run = function(ctx, args) return serverPart(ctx, true) end,
    runClient = function(ctx, args) return clientPart(ctx) end,
}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "add_negative_trait", where = "both",
    description = "Le anade un rasgo negativo al azar (experimental).",
    example = "add_negative_trait", args = {},
    run = function(ctx, args) return serverPart(ctx, false) end,
    runClient = function(ctx, args) return clientPart(ctx) end,
}
