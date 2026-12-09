-- Preset: gunshot (servidor)
-- addSound(fuente, x, y, z, radio, volumen) atrae a los zombis cercanos.
-- playServerSound(nombre, casilla) reproduce un sonido (verificado en STrapGlobalObject.lua);
-- Nombres de sonido de arma tomados de SwingSound en media/scripts/weapon.txt: M9Shoot, M1911Shoot,
-- DesertEagleShoot, MagnumShoot, M16Shoot, M14Shoot, DoubleBarrelShotgunShoot, JS2000ShotgunShoot...
ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}
ZTC_PRESET_DEFS[#ZTC_PRESET_DEFS + 1] = {
    name = "gunshot",
    where = "server",
    description = "Genera un ruido que atrae a los zombis cercanos (y opcionalmente un sonido).",
    example = "gunshot sound=M16Shoot",
    args = {
        { name = "radius", type = "int", default = 100, min = 10, max = 300, description = "Alcance del ruido." },
        { name = "volume", type = "int", default = 100, min = 10, max = 300, description = "Volumen del ruido." },
        { name = "sound",  type = "string", default = "M9Shoot", max = 40, description = "Sonido a reproducir (p. ej. M9Shoot, M16Shoot; 'none' = silencio)." },
    },
    run = function(ctx, args)
        local p = ctx.player
        local ok, err = pcall(addSound, p, p:getX(), p:getY(), p:getZ(), args.radius, args.volume)
        if not ok then
            return "error", string.sub(tostring(err), 1, 80)
        end
        local detail = "noise_r" .. tostring(args.radius)
        if args.sound ~= "none" and args.sound ~= "" then
            local ok2, err2 = pcall(playServerSound, args.sound, p:getCurrentSquare())
            detail = detail .. (ok2 and ";sound_ok" or (";sound_err:" .. string.sub(tostring(err2), 1, 40)))
        end
        return "ok", detail
    end,
}
