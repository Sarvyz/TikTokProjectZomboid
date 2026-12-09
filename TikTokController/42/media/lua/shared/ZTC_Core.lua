-- ZTC_Core.lua  (shared: se carga en cliente y en servidor)
-- Utilidades, registro de presets y validacion de argumentos.
--
-- Cada preset vive en su propio archivo (shared/ZTC_Presets/) y solo ANADE su
-- definicion a ZTC_PRESET_DEFS. El registro se construye de forma perezosa en
-- el primer uso, asi no importa el orden en que el juego cargue los archivos.

ZTC = ZTC or {}
ZTC.VERSION = "0.4.2-etapa4c"
ZTC.MODULE = "ZTC"
ZTC.registry = nil

ZTC_PRESET_DEFS = ZTC_PRESET_DEFS or {}

function ZTC.log(msg)
    print("[ZTC] " .. tostring(msg))
end

-- ---------------------------------------------------------------------------
-- Texto
-- ---------------------------------------------------------------------------
function ZTC.split(s, sep)
    local out, pos = {}, 1
    while true do
        local i = string.find(s, sep, pos, true)
        if not i then
            out[#out + 1] = string.sub(s, pos)
            break
        end
        out[#out + 1] = string.sub(s, pos, i - 1)
        pos = i + string.len(sep)
    end
    return out
end

-- Escapa %, tab, salto y retorno (el protocolo usa tabuladores y lineas).
function ZTC.escape(s)
    s = tostring(s)
    s = string.gsub(s, "%%", "%%25")
    s = string.gsub(s, "\t", "%%09")
    s = string.gsub(s, "\n", "%%0A")
    s = string.gsub(s, "\r", "%%0D")
    return s
end

function ZTC.unescape(s)
    s = string.gsub(s, "%%09", "\t")
    s = string.gsub(s, "%%0A", "\n")
    s = string.gsub(s, "%%0D", "\r")
    s = string.gsub(s, "%%25", "%%")
    return s
end

function ZTC.readLines(filename)
    local reader = getFileReader(filename, false)
    if not reader then
        return nil
    end
    local lines = {}
    local line = reader:readLine()
    while line do
        lines[#lines + 1] = line
        line = reader:readLine()
    end
    reader:close()
    return lines
end

-- ---------------------------------------------------------------------------
-- Registro de presets
-- ---------------------------------------------------------------------------
local VALID_TYPES = { int = true, float = true, bool = true, string = true }

function ZTC.checkDef(def)
    if type(def) ~= "table" then
        return "not_a_table"
    end
    if type(def.name) ~= "string" or not string.find(def.name, "^[%w_]+$") then
        return "bad_name"
    end
    if def.where ~= "server" and def.where ~= "client" and def.where ~= "both" then
        return "bad_where"
    end
    if type(def.run) ~= "function" then
        return "no_run"
    end
    -- "both": run se ejecuta en el SERVIDOR (autoridad) y despues runClient en el CLIENTE.
    if def.where == "both" and type(def.runClient) ~= "function" then
        return "no_runClient"
    end
    for _, a in ipairs(def.args or {}) do
        if type(a.name) ~= "string" or not string.find(a.name, "^[%w_]+$") then
            return "bad_arg_name"
        end
        if not VALID_TYPES[a.type] then
            return "bad_arg_type:" .. tostring(a.name)
        end
    end
    return nil
end

function ZTC.getPresets()
    if ZTC.registry then
        return ZTC.registry
    end
    local reg = {}
    for _, def in ipairs(ZTC_PRESET_DEFS) do
        local err = ZTC.checkDef(def)
        if err then
            ZTC.log("preset descartado (" .. err .. "): " .. tostring(type(def) == "table" and def.name or "?"))
        else
            reg[def.name] = def
        end
    end
    ZTC.registry = reg
    return reg
end

-- Convierte y valida los argumentos crudos de una orden segun el esquema del preset.
-- Devuelve: args, notas   |   nil, "codigo_de_error"
-- Los valores fuera de rango se ajustan (clamp) y se anota en 'notas'.
function ZTC.parseArgs(def, raw)
    raw = raw or {}
    local args, notes, known = {}, {}, {}

    for _, spec in ipairs(def.args or {}) do
        known[spec.name] = true
        local v = raw[spec.name]
        if v == nil or v == "" then
            if spec.default == nil then
                return nil, "missing_arg:" .. spec.name
            end
            v = spec.default
        end

        if spec.type == "int" or spec.type == "float" then
            local n = tonumber(v)
            if n == nil or n ~= n then
                return nil, "bad_number:" .. spec.name
            end
            if spec.type == "int" then
                n = math.floor(n + 0.5)
            end
            if spec.min ~= nil and n < spec.min then
                n = spec.min
                notes[#notes + 1] = "clamped_" .. spec.name
            end
            if spec.max ~= nil and n > spec.max then
                n = spec.max
                notes[#notes + 1] = "clamped_" .. spec.name
            end
            v = n
        elseif spec.type == "bool" then
            if v == true or v == "true" or v == "1" or v == 1 then
                v = true
            elseif v == false or v == "false" or v == "0" or v == 0 then
                v = false
            else
                return nil, "bad_bool:" .. spec.name
            end
        else -- string
            v = tostring(v)
            if spec.max ~= nil and string.len(v) > spec.max then
                v = string.sub(v, 1, spec.max)
                notes[#notes + 1] = "truncated_" .. spec.name
            end
        end
        args[spec.name] = v
    end

    for k, _ in pairs(raw) do
        if not known[k] then
            return nil, "unknown_arg:" .. tostring(k)
        end
    end
    return args, notes
end
