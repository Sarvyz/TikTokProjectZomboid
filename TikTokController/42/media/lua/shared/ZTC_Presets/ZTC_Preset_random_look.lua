-- Preset: random_look (SERVIDOR + CLIENTE)
-- Cambia el aspecto del personaje al azar: genero (opcional), peinado, barba, color de pelo y tono de piel.
-- Patron verificado en 42.19 (CharacterCreationMain.lua, FenrisScenario.lua, ISCutHair.lua, ISTrimBeard.lua):
--   * Genero: player:setFemale(bool) + player:getDescriptor():setFemale(bool)
--   * Pelo/barba: getAllHairStyles / getHairStylesInstance, getAllBeardStyles / BeardStyles,
--     visual:setHairModel, setBeardModel, setHairColor, setBeardColor, setNaturalHairColor, setNaturalBeardColor
--   * Piel: visual:setSkinTextureIndex(0..4)
--   * Sincronizacion: sendHumanVisual(player) + syncVisuals(player) + resetModel / resetModelNextFrame
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

local FALLBACK_MALE_HAIR = { "Bald", "Short", "Messy", "Metal", "Mohawk", "Afro", "CrewCut", "Mullet", "Long", "Ponytail" }
local FALLBACK_FEMALE_HAIR = { "Bald", "Short", "Messy", "Long", "Ponytail", "Bob", "Bun", "Braids", "Afro", "Mohawk" }
local FALLBACK_BEARDS = { "", "", "Goatee", "Full", "Long", "Moustache", "Chops", "BeardOnly" }

local FALLBACK_COLORS = {
    { 0.12, 0.10, 0.08 }, -- negro
    { 0.30, 0.20, 0.12 }, -- castano oscuro
    { 0.55, 0.38, 0.20 }, -- castano claro
    { 0.80, 0.68, 0.35 }, -- rubio
    { 0.65, 0.25, 0.12 }, -- pelirrojo
    { 0.72, 0.72, 0.72 }, -- canoso
}

local function listFromStyles(stylesObj)
    local out = {}
    if not stylesObj then return out end
    local okS, n = pcall(function() return stylesObj:size() end)
    if not okS or type(n) ~= "number" then return out end
    for i = 0, n - 1 do
        local entry = stylesObj:get(i)
        if type(entry) == "string" then
            out[#out + 1] = entry
        elseif entry ~= nil then
            local okN, name = pcall(function() return entry:getName() end)
            if okN and type(name) == "string" then
                out[#out + 1] = name
            end
        end
    end
    return out
end

local function pickHair(female)
    local list = {}
    if type(getAllHairStyles) == "function" then
        local ok, res = pcall(getAllHairStyles, female)
        if ok and res then list = listFromStyles(res) end
    end
    if #list == 0 and type(getHairStylesInstance) == "function" then
        local ok, inst = pcall(getHairStylesInstance)
        if ok and inst then
            local okL, res = pcall(function()
                return female and inst:getAllFemaleStyles() or inst:getAllMaleStyles()
            end)
            if okL and res then list = listFromStyles(res) end
        end
    end
    if #list == 0 then
        list = female and FALLBACK_FEMALE_HAIR or FALLBACK_MALE_HAIR
    end
    return list[ZombRand(#list) + 1]
end

local function pickBeard(female)
    if female then
        return ""
    end
    -- 25% probabilidad de ir afeitado
    if ZombRand(4) == 0 then
        return ""
    end
    local list = {}
    if type(getAllBeardStyles) == "function" then
        local ok, res = pcall(getAllBeardStyles)
        if ok and res then list = listFromStyles(res) end
    end
    if #list == 0 and BeardStyles then
        local ok, inst = pcall(function() return BeardStyles.getInstance() end)
        if ok and inst then
            local okL, res = pcall(function() return inst:getAllStyles() end)
            if okL and res then list = listFromStyles(res) end
        end
    end
    if #list == 0 then
        list = FALLBACK_BEARDS
    end
    return list[ZombRand(#list) + 1]
end

local function pickHairColor(player, wild)
    if wild then
        return ZombRand(10, 100) / 100, ZombRand(10, 100) / 100, ZombRand(10, 100) / 100
    end
    local ok, colors = pcall(function() return player:getDescriptor():getCommonHairColor() end)
    if ok and colors and colors:size() > 0 then
        local c = colors:get(ZombRand(colors:size()))
        local okRGB, r, g, b = pcall(function() return c:getR(), c:getG(), c:getB() end)
        if okRGB and type(r) == "number" then
            return r, g, b
        end
    end
    local fb = FALLBACK_COLORS[ZombRand(#FALLBACK_COLORS) + 1]
    return fb[1], fb[2], fb[3]
end

local function applyLook(player, female, hair, beard, r, g, b, skin)
    local desc = player:getDescriptor()
    local visual = player:getHumanVisual()
    if not visual then
        return false, "human_visual_unavailable"
    end
    pcall(function() player:setFemale(female) end)
    if desc then
        pcall(function() desc:setFemale(female) end)
        pcall(function() desc:setVoicePrefix(female and "VoiceFemale" or "VoiceMale") end)
    end
    pcall(function() visual:setNonAttachedHair(nil) end)
    pcall(function() visual:setHairModel(hair) end)
    pcall(function() visual:setBeardModel(beard) end)
    if ImmutableColor then
        local okC, col = pcall(function() return ImmutableColor.new(r, g, b, 1) end)
        if okC and col then
            pcall(function() visual:setHairColor(col) end)
            pcall(function() visual:setBeardColor(col) end)
            pcall(function() visual:setNaturalHairColor(col) end)
            pcall(function() visual:setNaturalBeardColor(col) end)
        end
    end
    if skin >= 0 then
        pcall(function() visual:setSkinTextureIndex(skin) end)
    end
    pcall(function() player:resetModel() end)
    pcall(function() player:resetModelNextFrame() end)
    return true, nil
end

ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "random_look",
    where = "both",
    description = "Cambia el aspecto del personaje al azar (genero, peinado, barba, color de pelo y tono de piel).",
    example = "random_look gender=random wild_colors=false",
    args = {
        { name = "gender",      type = "string", default = "random", max = 10, description = "random, toggle (opuesto), keep (mantener), male o female." },
        { name = "change_skin", type = "bool",   default = true,               description = "true = tambien cambia el tono de piel." },
        { name = "wild_colors", type = "bool",   default = false,              description = "true = permite colores de pelo fantasiosos (azul, verde, rosa...)." },
    },
    run = function(ctx, args)
        local player = ctx.player
        local curFemale = false
        pcall(function() curFemale = player:isFemale() end)
        local g = string.lower(args.gender)
        local female
        if g == "random" then
            female = (ZombRand(2) == 1)
        elseif g == "toggle" then
            female = not curFemale
        elseif g == "keep" then
            female = curFemale
        elseif g == "female" then
            female = true
        elseif g == "male" then
            female = false
        else
            return "error", "bad_gender"
        end

        local hair = pickHair(female)
        local beard = pickBeard(female)
        local r, gcol, b = pickHairColor(player, args.wild_colors)
        local skin = args.change_skin and ZombRand(5) or -1

        local ok, err = applyLook(player, female, hair, beard, r, gcol, b, skin)
        if not ok then
            return "error", err
        end
        pcall(sendHumanVisual, player)
        pcall(syncVisuals, player)

        local detail = (female and "female" or "male")
            .. ";hair=" .. tostring(hair)
            .. ";beard=" .. (beard == "" and "none" or tostring(beard))
            .. ";skin=" .. tostring(skin)
        return "ok", detail, {
            female = female and 1 or 0,
            hair = hair,
            beard = beard,
            r = math.floor(r * 1000) / 1000,
            g = math.floor(gcol * 1000) / 1000,
            b = math.floor(b * 1000) / 1000,
            skin = skin,
        }
    end,
    runClient = function(ctx, args)
        local x = ctx.extra
        local female = tonumber(x.female) == 1
        local hair = tostring(x.hair or "")
        local beard = tostring(x.beard or "")
        local r = tonumber(x.r) or 0.2
        local gcol = tonumber(x.g) or 0.15
        local b = tonumber(x.b) or 0.1
        local skin = tonumber(x.skin) or -1
        local ok, err = applyLook(ctx.player, female, hair, beard, r, gcol, b, skin)
        if not ok then
            return "error", err
        end
        pcall(triggerEvent, "OnClothingUpdated", ctx.player)
        return "ok", "applied"
    end,
}
