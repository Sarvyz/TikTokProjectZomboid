using System.Text.Json;
using System.Text.Json.Serialization;

namespace TikTokZomboidUI.Models;

public sealed class StatusResponse
{
    [JsonPropertyName("system")] public SystemInfo System { get; set; } = new();
    [JsonPropertyName("server")] public ServerInfo Server { get; set; } = new();
    [JsonPropertyName("mod")] public ModInfo Mod { get; set; } = new();
    [JsonPropertyName("tiktok")] public TikTokInfo TikTok { get; set; } = new();
    [JsonPropertyName("manager")] public ManagerInfo Manager { get; set; } = new();
    [JsonPropertyName("pending")] public List<PendingJobInfo> Pending { get; set; } = new();
    [JsonPropertyName("history")] public List<HistoryRecord> History { get; set; } = new();
    [JsonPropertyName("catalog_info")] public CatalogSummary CatalogInfo { get; set; } = new();
}

public sealed class SystemInfo
{
    [JsonPropertyName("busy")] public bool Busy { get; set; }
    [JsonPropertyName("message")] public string Message { get; set; } = "";
}

public sealed class ServerInfo
{
    [JsonPropertyName("state")] public string State { get; set; } = "stopped";
    [JsonPropertyName("detail")] public string Detail { get; set; } = "";
    [JsonPropertyName("last_error")] public string LastError { get; set; } = "";
    [JsonPropertyName("pid")] public int? Pid { get; set; }
    [JsonPropertyName("server_name")] public string ServerName { get; set; } = "ztc";
}

public sealed class ModInfo
{
    [JsonPropertyName("alive")] public bool Alive { get; set; }
    [JsonPropertyName("state")] public string State { get; set; } = "";
    [JsonPropertyName("boot")] public string Boot { get; set; } = "";
    [JsonPropertyName("heartbeat")] public int Heartbeat { get; set; } = -1;
    [JsonPropertyName("age_s")] public double? AgeSeconds { get; set; }
}

public sealed class TikTokInfo
{
    [JsonPropertyName("state")] public string State { get; set; } = "disconnected";
    [JsonPropertyName("username")] public string Username { get; set; } = "";
    [JsonPropertyName("room_id")] public JsonElement? RoomId { get; set; }
    [JsonPropertyName("detail")] public string Detail { get; set; } = "";
    [JsonPropertyName("room_likes_total")] public int RoomLikesTotal { get; set; }
    [JsonPropertyName("events_received")] public int EventsReceived { get; set; }
    [JsonPropertyName("running")] public bool Running { get; set; }
}

public sealed class ManagerInfo
{
    [JsonPropertyName("paused")] public bool Paused { get; set; }
    [JsonPropertyName("queue")] public int Queue { get; set; }
    [JsonPropertyName("stats")] public Dictionary<string, int> Stats { get; set; } = new();
    [JsonPropertyName("likes_progress")] public Dictionary<string, List<int>> LikesProgress { get; set; } = new();
    [JsonPropertyName("issues")] public List<string> Issues { get; set; } = new();
    [JsonPropertyName("gift_alert_seq")] public int GiftAlertSeq { get; set; }
}

public sealed class PendingJobInfo
{
    [JsonPropertyName("rule")] public string Rule { get; set; } = "";
    [JsonPropertyName("preset")] public string Preset { get; set; } = "";
    [JsonPropertyName("args")] public Dictionary<string, JsonElement> Args { get; set; } = new();
    [JsonPropertyName("in_s")] public double InSeconds { get; set; }
}

public sealed class HistoryRecord
{
    [JsonPropertyName("t")] public double Timestamp { get; set; }
    [JsonPropertyName("type")] public string Type { get; set; } = "";
    [JsonPropertyName("event")] public string? EventText { get; set; }
    [JsonPropertyName("rule")] public string? Rule { get; set; }
    [JsonPropertyName("preset")] public string? Preset { get; set; }
    [JsonPropertyName("status")] public string? Status { get; set; }
    [JsonPropertyName("detail")] public string? Detail { get; set; }
    [JsonPropertyName("reason")] public string? Reason { get; set; }
    [JsonPropertyName("latency_s")] public double? LatencySeconds { get; set; }

    public string FormatLine()
    {
        var time = Timestamp > 0
            ? DateTimeOffset.FromUnixTimeSeconds((long)Timestamp).ToLocalTime().ToString("HH:mm:ss")
            : "--:--:--";
        return Type switch
        {
            "event" => $"[{time}] EVENTO  {EventText}",
            "queued" => $"[{time}]   cola  {Preset} (regla {Rule})",
            "result" => $"[{time}]   JUEGO {Preset} -> {Status} ({Detail})",
            "duplicate" => $"[{time}]   dupl. {EventText}",
            "skipped" => $"[{time}]   omit. {Rule}: {Reason}",
            "deferred" => $"[{time}]   esp.  {Preset}: {Reason}",
            "dropped" => $"[{time}]   desc. {Preset}: {Reason}",
            "rejected" => $"[{time}]   rech. {Rule}/{Preset}: {Reason}",
            _ => $"[{time}] {Type}: {EventText ?? Detail ?? Reason ?? Preset}"
        };
    }
}

public sealed class CatalogSummary
{
    [JsonPropertyName("count")] public int Count { get; set; }
    [JsonPropertyName("source")] public string Source { get; set; } = "";
    [JsonPropertyName("version")] public string Version { get; set; } = "";
}

// ------------------------------------------------------------------ Presets
public sealed class PresetsResponse
{
    [JsonPropertyName("source")] public string Source { get; set; } = "";
    [JsonPropertyName("version")] public string Version { get; set; } = "";
    [JsonPropertyName("boot")] public string Boot { get; set; } = "";
    [JsonPropertyName("presets")] public List<PresetInfo> Presets { get; set; } = new();
}

public sealed class PresetInfo
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("where")] public string Where { get; set; } = "";
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    [JsonPropertyName("example")] public string Example { get; set; } = "";
    [JsonPropertyName("args")] public List<PresetArgInfo> Args { get; set; } = new();

    public string DisplayTitle => $"{Name}   [{Where}]";
}

public sealed class PresetArgInfo
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("type")] public string Type { get; set; } = "string";
    [JsonPropertyName("default")] public string? Default { get; set; }
    [JsonPropertyName("required")] public bool Required { get; set; }
    [JsonPropertyName("min")] public double? Min { get; set; }
    [JsonPropertyName("max")] public double? Max { get; set; }
    [JsonPropertyName("description")] public string Description { get; set; } = "";
}

public sealed class PresetTestResult
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("status")] public string Status { get; set; } = "";
    [JsonPropertyName("detail")] public string Detail { get; set; } = "";
    [JsonPropertyName("latency_s")] public double LatencySeconds { get; set; }
}

// ------------------------------------------------------------------ Reglas y regalos
public sealed class RulesResponse
{
    [JsonPropertyName("version")] public int Version { get; set; } = 1;
    [JsonPropertyName("rules")] public List<RuleDto> Rules { get; set; } = new();
    [JsonPropertyName("notes")] public List<string> Notes { get; set; } = new();
}

public sealed class RuleDto
{
    [JsonPropertyName("id")] public string Id { get; set; } = "";
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("enabled")] public bool Enabled { get; set; } = true;
    [JsonPropertyName("trigger")] public Dictionary<string, JsonElement> Trigger { get; set; } = new();
    [JsonPropertyName("actions")] public List<ActionDto> Actions { get; set; } = new();
    [JsonPropertyName("count_mode")] public string? CountMode { get; set; }
    [JsonPropertyName("count_arg")] public string? CountArg { get; set; }
    [JsonPropertyName("count_max")] public int? CountMax { get; set; }
    [JsonPropertyName("cooldown_s")] public double? CooldownSeconds { get; set; }
    [JsonPropertyName("priority")] public int? Priority { get; set; }
    [JsonPropertyName("stop")] public bool? Stop { get; set; }
    [JsonPropertyName("note")] public string? Note { get; set; }

    // Campos informativos devueltos por GET /api/rules (no se envian al guardar)
    [JsonPropertyName("active")] public bool Active { get; set; }
    [JsonPropertyName("problems")] public List<string>? Problems { get; set; }

    [JsonIgnore]
    public string DisplayLabel
    {
        get
        {
            var tag = (Problems is { Count: > 0 }) ? "[ERR]" : (Enabled ? "[ON] " : "[OFF]");
            var title = string.IsNullOrWhiteSpace(Name) ? Id : Name;
            return $"{tag} {title}";
        }
    }
}

public sealed class ActionDto
{
    [JsonPropertyName("preset")] public string Preset { get; set; } = "";
    [JsonPropertyName("args")] public Dictionary<string, object?> Args { get; set; } = new();
    [JsonPropertyName("delay_s")] public double DelaySeconds { get; set; }
}

public sealed class GiftsResponse
{
    [JsonPropertyName("version")] public int Version { get; set; } = 1;
    [JsonPropertyName("gifts")] public List<GiftDto> Gifts { get; set; } = new();
    [JsonPropertyName("issues")] public List<string> Issues { get; set; } = new();
}

public sealed class GiftDto
{
    [JsonPropertyName("name")] public string Name { get; set; } = "";
    [JsonPropertyName("id")] public int? Id { get; set; }
    [JsonPropertyName("coins")] public int Coins { get; set; }
    [JsonPropertyName("aliases")] public List<string> Aliases { get; set; } = new();

    [JsonIgnore]
    public string AliasesText
    {
        get => string.Join(", ", Aliases);
        set => Aliases = value.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).ToList();
    }
}

public sealed class ApiMessageResponse
{
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("message")] public string? Message { get; set; }
    [JsonPropertyName("error")] public string? Error { get; set; }
    [JsonPropertyName("issues")] public List<string>? Issues { get; set; }
}

public sealed class ServerLogsResponse
{
    [JsonPropertyName("lines")] public List<string> Lines { get; set; } = new();
}
