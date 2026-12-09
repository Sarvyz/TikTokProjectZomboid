-- Preset: spawn_runner (servidor)
-- Crea zombis con addZombiesInOutfit (devuelve la lista) y les aplica IsoZombie:doSprinter().
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "spawn_runner",
    where = "server",
    description = "Genera zombis corredores (sprinters) alrededor del jugador.",
    example = "spawn_runner quantity=3 radius=25",
    args = {
        { name = "quantity",   type = "int", default = 3,  min = 1, max = 30, description = "Cantidad de corredores." },
        { name = "radius",     type = "int", default = 25, min = 5, max = 50, description = "Distancia maxima en casillas." },
        { name = "min_radius", type = "int", default = 10, min = 0, max = 30, description = "Distancia minima en casillas." },
    },
    run = function(ctx, args)
        local st = { converted = 0, failed = 0, walk = nil, err = nil }
        local function makeRunners(list)
            if not list or list:size() == 0 then
                return
            end
            for i = 0, list:size() - 1 do
                local zed = list:get(i)
                local ok, err = pcall(function() zed:doSprinter() end)
                if ok then
                    st.converted = st.converted + 1
                    if not st.walk then
                        local okW, w = pcall(function() return zed:getWalkType() end)
                        st.walk = okW and tostring(w) or "?"
                    end
                else
                    st.failed = st.failed + 1
                    st.err = tostring(err)
                end
            end
        end
        local n, err = ZTC.spawnZombiesAround(ctx.player, args.quantity, args.radius, args.min_radius, makeRunners)
        local status, detail = ZTC.spawnResult(n, args.quantity, err)
        if status ~= "ok" then
            return status, detail
        end
        if st.converted == 0 then
            return "error", "spawned_" .. tostring(n) .. ";not_sprinters;" .. string.sub(st.err or "no_zombie_list", 1, 50)
        end
        return "ok", detail .. ";sprinters_" .. tostring(st.converted) .. (st.walk and (";walk=" .. st.walk) or "")
    end,
}
