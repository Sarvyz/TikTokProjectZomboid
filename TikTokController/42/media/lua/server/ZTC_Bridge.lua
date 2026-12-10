-- ZTC_Bridge.lua  (server)
-- Lee ZTC_commands.txt (escrito por Python), valida cada orden contra el catalogo de
-- presets, la ejecuta (en el servidor o delegandola al cliente) y escribe ZTC_ack.txt.
-- Tambien publica el catalogo de presets en ZTC_manifest.txt.

if not isServer() then
    return
end

local COMMANDS_FILE = "ZTC_commands.txt"
local ACK_FILE = "ZTC_ack.txt"
local MANIFEST_FILE = "ZTC_manifest.txt"
local POLL_TICKS = 20           -- cada cuantos ticks se consulta el archivo
local ACK_EVERY_POLLS = 3       -- el latido se escribe cada N consultas
local MAX_RESULTS = 50
local CLIENT_TIMEOUT_TICKS = 900

local Bridge = {
    tick = 0,
    polls = 0,
    heartbeat = 0,
    boot = tostring(ZombRand(100000, 999999)),
    session = "",
    lastSeq = 0,
    results = {},
    pending = {},          -- seq -> { tick = ... } ordenes esperando respuesta del cliente
    manifestDone = false,
    lastError = nil,
    dirty = false,
}
ZTC.Bridge = Bridge

-- ---------------------------------------------------------------------------
-- Resultados
-- ---------------------------------------------------------------------------
function Bridge.addResult(seq, status, detail)
    detail = string.gsub(tostring(detail), "[\t\r\n]", " ")
    Bridge.results[#Bridge.results + 1] = { seq = seq, status = tostring(status), detail = detail }
    while #Bridge.results > MAX_RESULTS do
        table.remove(Bridge.results, 1)
    end
    Bridge.dirty = true
end

-- ---------------------------------------------------------------------------
-- Lectura de ordenes
-- ---------------------------------------------------------------------------
function Bridge.readCommands()
    local lines = ZTC.readLines(COMMANDS_FILE)
    if not lines or #lines == 0 or lines[1] ~= "ZTC1" then
        return nil, nil
    end
    local session = nil
    local cmds = {}
    for i = 2, #lines do
        local f = ZTC.split(lines[i], "\t")
        if f[1] == "session" then
            session = f[2]
        elseif f[1] == "cmd" and f[2] and f[3] then
            local args = {}
            for j = 4, #f do
                local k, v = string.match(f[j], "^([%w_]+)=(.*)$")
                if k then
                    args[k] = ZTC.unescape(v)
                end
            end
            cmds[#cmds + 1] = { seq = tonumber(f[2]), preset = f[3], args = args }
        end
    end
    return session, cmds
end

function Bridge.getTarget()
    local players = getOnlinePlayers()
    if not players or players:size() == 0 then
        return nil, "no_players_online"
    end
    local p = players:get(0)   -- partida de un solo jugador: el primero conectado
    if not p then
        return nil, "no_players_online"
    end
    local okD, dead = pcall(function() return p:isDead() end)
    if okD and dead then
        return nil, "player_dead_or_respawning"
    end
    local okSq, sq = pcall(function() return p:getCurrentSquare() end)
    if okSq and not sq then
        return nil, "player_not_in_world"
    end
    return p, nil
end

-- Devuelve status, detail   (o nil si el resultado llegara despues, desde el cliente)
function Bridge.execute(cmd)
    local def = ZTC.getPresets()[cmd.preset]
    if not def then
        return "error", "unknown_preset"
    end
    local args, notes = ZTC.parseArgs(def, cmd.args)
    if not args then
        return "error", notes
    end
    local target, targetErr = Bridge.getTarget()
    if not target then
        return "error", targetErr or "no_players_online"
    end

    if def.where == "both" then
        -- 1) parte de servidor (autoridad sobre cuerpo, estadisticas, rasgos...)
        local okS, status, detail, extra = pcall(def.run, { player = target, seq = cmd.seq }, args)
        if not okS then
            ZTC.log("error ejecutando '" .. cmd.preset .. "' (servidor): " .. tostring(status))
            return "error", "exception"
        end
        status = status or "ok"
        if status ~= "ok" then
            return status, detail or ""
        end
        -- 2) parte de cliente; 'extra' (tabla simple) viaja con prefijo x_
        local payload = { preset = def.name, seq = cmd.seq, session = Bridge.session, srv = tostring(detail or "") }
        for k, v in pairs(args) do
            payload["a_" .. k] = v
        end
        if type(extra) == "table" then
            for k, v in pairs(extra) do
                payload["x_" .. k] = v
            end
        end
        sendServerCommand(target, ZTC.MODULE, "run", payload)
        Bridge.pending[cmd.seq] = { tick = Bridge.tick, srv = tostring(detail or "") }
        return nil
    end

    if def.where == "client" then
        local payload = { preset = def.name, seq = cmd.seq, session = Bridge.session }
        for k, v in pairs(args) do
            payload["a_" .. k] = v
        end
        sendServerCommand(target, ZTC.MODULE, "run", payload)
        Bridge.pending[cmd.seq] = { tick = Bridge.tick }
        return nil
    end

    local ok, status, detail = pcall(def.run, { player = target, seq = cmd.seq }, args)
    if not ok then
        ZTC.log("error ejecutando '" .. cmd.preset .. "': " .. tostring(status))
        return "error", "exception"
    end
    status = status or "ok"
    detail = detail or ""
    if #notes > 0 then
        detail = detail .. " [" .. table.concat(notes, ",") .. "]"
    end
    return status, detail
end

-- Resultado enviado por el cliente tras ejecutar un preset "client".
function Bridge.onClientCommand(module, command, player, args)
    if module ~= ZTC.MODULE or command ~= "result" or not args then
        return
    end
    local seq = tonumber(args.seq)
    if not seq or not Bridge.pending[seq] or tostring(args.session) ~= Bridge.session then
        return
    end
    local detail = tostring(args.detail or "")
    local pend = Bridge.pending[seq]
    if pend.srv and pend.srv ~= "" then
        detail = "srv:" .. pend.srv .. " | cli:" .. detail
    end
    Bridge.pending[seq] = nil
    Bridge.addResult(seq, args.status or "error", detail)
    ZTC.log("orden #" .. tostring(seq) .. " (cliente) -> " .. tostring(args.status) .. " (" .. detail .. ")")
end

-- ---------------------------------------------------------------------------
-- Archivos de salida
-- ---------------------------------------------------------------------------
function Bridge.writeAck()
    local writer = getFileWriter(ACK_FILE, true, false)
    if not writer then
        ZTC.log("no se pudo abrir " .. ACK_FILE .. " para escribir")
        return
    end
    writer:write("ZTC1\n")
    writer:write("boot\t" .. Bridge.boot .. "\n")
    writer:write("session\t" .. Bridge.session .. "\n")
    writer:write("hb\t" .. tostring(Bridge.heartbeat) .. "\n")
    writer:write("last\t" .. tostring(Bridge.lastSeq) .. "\n")
    for _, r in ipairs(Bridge.results) do
        writer:write("res\t" .. tostring(r.seq) .. "\t" .. r.status .. "\t" .. r.detail .. "\n")
    end
    writer:close()
    Bridge.dirty = false
end

function Bridge.writeManifest()
    local reg = ZTC.getPresets()
    local names = {}
    for name, _ in pairs(reg) do
        names[#names + 1] = name
    end
    table.sort(names)

    local writer = getFileWriter(MANIFEST_FILE, true, false)
    if not writer then
        ZTC.log("no se pudo abrir " .. MANIFEST_FILE .. " para escribir")
        return
    end
    writer:write("ZTC1\n")
    writer:write("boot\t" .. Bridge.boot .. "\n")
    writer:write("version\t" .. ZTC.VERSION .. "\n")
    for _, name in ipairs(names) do
        local def = reg[name]
        writer:write("preset\t" .. name .. "\t" .. def.where .. "\t"
            .. ZTC.escape(def.description or "") .. "\t" .. ZTC.escape(def.example or "") .. "\n")
        for _, a in ipairs(def.args or {}) do
            writer:write("arg\t" .. name .. "\t" .. a.name .. "\t" .. a.type .. "\t"
                .. ZTC.escape(a.default == nil and "" or a.default) .. "\t"
                .. (a.min ~= nil and tostring(a.min) or "") .. "\t"
                .. (a.max ~= nil and tostring(a.max) or "") .. "\t"
                .. ZTC.escape(a.description or "") .. "\n")
        end
    end
    writer:close()
    ZTC.log("manifiesto escrito: " .. tostring(#names) .. " presets")
end

-- ---------------------------------------------------------------------------
-- Ciclo principal
-- ---------------------------------------------------------------------------
function Bridge.poll()
    Bridge.polls = Bridge.polls + 1
    Bridge.heartbeat = Bridge.heartbeat + 1

    if not Bridge.manifestDone then
        Bridge.manifestDone = true
        local ok, err = pcall(Bridge.writeManifest)
        if not ok then
            ZTC.log("error escribiendo manifiesto: " .. tostring(err))
        end
    end

    local session, cmds = Bridge.readCommands()
    if session and session ~= Bridge.session then
        ZTC.log("nueva sesion de Python: " .. session)
        Bridge.session = session
        Bridge.lastSeq = 0
        Bridge.results = {}
        Bridge.pending = {}
        Bridge.dirty = true
    end

    if cmds then
        table.sort(cmds, function(a, b) return (a.seq or 0) < (b.seq or 0) end)
        for _, cmd in ipairs(cmds) do
            if cmd.seq and cmd.seq > Bridge.lastSeq then
                Bridge.lastSeq = cmd.seq
                local status, detail = Bridge.execute(cmd)
                if status then
                    Bridge.addResult(cmd.seq, status, detail)
                    ZTC.log("orden #" .. tostring(cmd.seq) .. " '" .. tostring(cmd.preset) .. "' -> " .. status .. " (" .. tostring(detail) .. ")")
                else
                    ZTC.log("orden #" .. tostring(cmd.seq) .. " '" .. tostring(cmd.preset) .. "' enviada al cliente")
                end
                Bridge.dirty = true
            end
        end
    end

    for seq, p in pairs(Bridge.pending) do
        if Bridge.tick - p.tick > CLIENT_TIMEOUT_TICKS then
            Bridge.pending[seq] = nil
            Bridge.addResult(seq, "error", "client_timeout")
            ZTC.log("orden #" .. tostring(seq) .. " sin respuesta del cliente")
        end
    end

    if Bridge.dirty or (Bridge.polls % ACK_EVERY_POLLS == 0) then
        Bridge.writeAck()
    end
end

function Bridge.onTick()
    Bridge.tick = Bridge.tick + 1
    if Bridge.tick % POLL_TICKS ~= 0 then
        return
    end
    local ok, err = pcall(Bridge.poll)
    if not ok then
        local msg = tostring(err)
        if msg ~= Bridge.lastError then
            Bridge.lastError = msg
            ZTC.log("error en poll: " .. msg)
        end
    end
end

function Bridge.onServerStarted()
    ZTC.log("Bridge activo v" .. ZTC.VERSION .. " boot=" .. Bridge.boot)
    local count = 0
    for _ in pairs(ZTC.getPresets()) do
        count = count + 1
    end
    ZTC.log("presets registrados: " .. tostring(count))
    pcall(ZTC.diagExposure, "servidor")
    local okd, errd = pcall(function()
        for _, name in ipairs({ "PANIC", "HUNGER", "THIRST", "FATIGUE", "STRESS" }) do
            local stat = CharacterStat[name]
            local mask, err = ZTC.statMask(stat)
            ZTC.log("diag mascara " .. name .. " = " .. tostring(mask) .. (err and (" (" .. tostring(err) .. ")") or ""))
        end
    end)
    if not okd then
        ZTC.log("diag sync fallo: " .. tostring(errd))
    end
    -- Publicar manifiesto y ack al arrancar para que los presets esten listos incluso con PauseEmpty=true
    Bridge.manifestDone = true
    local okm, errm = pcall(Bridge.writeManifest)
    if not okm then
        Bridge.manifestDone = false
        ZTC.log("error escribiendo manifiesto en onServerStarted: " .. tostring(errm))
    end
    pcall(Bridge.writeAck)
end

Events.OnTick.Add(Bridge.onTick)
Events.OnClientCommand.Add(Bridge.onClientCommand)
Events.OnServerStarted.Add(Bridge.onServerStarted)
ZTC.log("ZTC_Bridge.lua cargado (servidor)")
