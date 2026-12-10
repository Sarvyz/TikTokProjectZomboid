-- ZTC_Client.lua  (client)
-- Ejecuta en el jugador local la parte de cliente de los presets ("client" y "both") y devuelve el
-- resultado al servidor. Un preset con async = true responde cuando quiera con ctx.reply(estado, detalle)
-- (por ejemplo, tras esperar a que lleguen objetos desde el servidor).

local Client = {}
ZTC.Client = Client

local function reply(player, seq, session, status, detail)
    if not player then
        ZTC.log("cliente: no hay jugador para responder")
        return
    end
    sendClientCommand(player, ZTC.MODULE, "result", {
        seq = seq, session = session, status = status, detail = detail,
    })
end

function Client.run(payload)
    local player = getPlayer()
    local seq, session = payload.seq, payload.session
    local status, detail = "error", "unknown"
    local deferred = false

    local def = ZTC.getPresets()[tostring(payload.preset)]
    if not def then
        detail = "client_unknown_preset"
    elseif def.where ~= "client" and def.where ~= "both" then
        detail = "not_a_client_preset"
    elseif not player then
        detail = "no_player"
    elseif pcall(function() return player:isDead() end) and player:isDead() then
        detail = "player_dead"
    else
        local raw, extra = {}, {}
        for k, v in pairs(payload) do
            if string.sub(k, 1, 2) == "a_" then
                raw[string.sub(k, 3)] = v
            elseif string.sub(k, 1, 2) == "x_" then
                extra[string.sub(k, 3)] = v
            end
        end
        local args, notes = ZTC.parseArgs(def, raw)
        if not args then
            detail = notes
        else
            local fn = def.where == "both" and def.runClient or def.run
            local ctx = {
                player = player, seq = seq, srv = payload.srv, extra = extra,
                reply = function(s, d) reply(player, seq, session, s, d) end,
            }
            local ok, s, d = pcall(fn, ctx, args)
            if ok and def.async then
                deferred = true
            elseif ok then
                status, detail = s or "ok", d or ""
            else
                ZTC.log("cliente: error en preset '" .. def.name .. "': " .. tostring(s))
                detail = "exception"
            end
        end
    end

    if deferred then
        ZTC.log("cliente: preset '" .. tostring(payload.preset) .. "' en curso (respuesta diferida)")
        return
    end
    ZTC.log("cliente: preset '" .. tostring(payload.preset) .. "' -> " .. tostring(status) .. " (" .. tostring(detail) .. ")")
    reply(player, seq, session, status, detail)
end

function Client.onServerCommand(module, command, args)
    if module ~= ZTC.MODULE then
        return
    end
    if command == "run" and args then
        Client.run(args)
    end
end

Events.OnServerCommand.Add(Client.onServerCommand)
ZTC.log("ZTC_Client.lua cargado (cliente) v" .. ZTC.VERSION)
pcall(ZTC.diagExposure, "cliente")
