-- Preset: kill_zombies (servidor)
-- Recorre getCell():getZombieList() (ArrayList) y mata o retira del mundo a los zombis dentro del radio.
-- En 42.19 Kill(jugador) solo producia el efecto de sangre (el zombi seguia vivo en las pruebas), asi que
-- "kill" usa IsoZombie:becomeCorpseSilently() (convierte al zombi en cadaver) y, si falla, die() / Kill(). Lista de destinos y luego accion, para no modificar la lista al recorrerla.
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "kill_zombies",
    where = "server",
    description = "Elimina a los zombis cercanos al jugador (mueren o desaparecen).",
    example = "kill_zombies radius=25 mode=kill",
    args = {
        { name = "radius",    type = "int",    default = 25,     min = 5, max = 80,  description = "Radio en casillas." },
        { name = "mode",      type = "string", default = "kill", max = 10,           description = "kill = se vuelven cadaver; remove = desaparecen." },
        { name = "max_count", type = "int",    default = 200,    min = 1, max = 500, description = "Maximo de zombis a eliminar." },
    },
    run = function(ctx, args)
        if args.mode ~= "kill" and args.mode ~= "remove" then
            return "error", "bad_mode"
        end
        local okC, cell = pcall(getCell)
        local okL, list = pcall(function() return cell:getZombieList() end)
        if not okC or not okL or not list then
            return "error", "zombie_list_unavailable"
        end
        local px, py = ctx.player:getX(), ctx.player:getY()
        local rsq = args.radius * args.radius
        local targets = {}
        for i = 0, list:size() - 1 do
            local z = list:get(i)
            local dx, dy = z:getX() - px, z:getY() - py
            if dx * dx + dy * dy <= rsq then
                targets[#targets + 1] = z
                if #targets >= args.max_count then
                    break
                end
            end
        end
        if #targets == 0 then
            return "ok", "no_zombies_in_radius"
        end
        local done, lastErr = 0, nil
        for _, z in ipairs(targets) do
            local ok, err
            if args.mode == "kill" then
                ok, err = pcall(function() return z:becomeCorpseSilently() end)
                if not ok then
                    ok, err = pcall(function() return z:die() end)
                end
                if not ok then
                    ok, err = pcall(function() z:Kill(ctx.player) end)
                end
            else
                ok, err = pcall(function() z:removeFromWorld() end)
            end
            if ok then
                done = done + 1
            else
                lastErr = tostring(err)
            end
        end
        if done == 0 then
            return "error", "failed;" .. string.sub(lastErr or "", 1, 60)
        end
        return "ok", args.mode .. "_" .. tostring(done) .. "_of_" .. tostring(#targets)
    end,
}
