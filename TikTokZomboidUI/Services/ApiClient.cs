using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using TikTokZomboidUI.Models;

namespace TikTokZomboidUI.Services;

public sealed class ApiClient : IDisposable
{
    private readonly HttpClient _http;
    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        PropertyNameCaseInsensitive = true,
        DefaultIgnoreCondition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull,
    };

    public string BaseUrl { get; private set; }

    public ApiClient(string baseUrl = "http://127.0.0.1:8765")
    {
        BaseUrl = baseUrl.TrimEnd('/');
        _http = new HttpClient { Timeout = TimeSpan.FromSeconds(20) };
    }

    public void SetBaseUrl(string url)
    {
        BaseUrl = url.Trim().TrimEnd('/');
    }

    public async Task<bool> CheckHealthAsync()
    {
        try
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(2));
            var resp = await _http.GetAsync($"{BaseUrl}/api/health", cts.Token);
            return resp.IsSuccessStatusCode;
        }
        catch
        {
            return false;
        }
    }

    public async Task<StatusResponse?> GetStatusAsync()
        => await _http.GetFromJsonAsync<StatusResponse>($"{BaseUrl}/api/status", JsonOpts);

    public async Task<PresetsResponse?> GetPresetsAsync()
        => await _http.GetFromJsonAsync<PresetsResponse>($"{BaseUrl}/api/presets", JsonOpts);

    public async Task<RulesResponse?> GetRulesAsync()
        => await _http.GetFromJsonAsync<RulesResponse>($"{BaseUrl}/api/rules", JsonOpts);

    public async Task<GiftsResponse?> GetGiftsAsync()
        => await _http.GetFromJsonAsync<GiftsResponse>($"{BaseUrl}/api/gifts", JsonOpts);

    public async Task<JsonObject?> GetSettingsAsync()
    {
        var text = await _http.GetStringAsync($"{BaseUrl}/api/settings");
        return JsonNode.Parse(text)?.AsObject();
    }

    public async Task<ServerLogsResponse?> GetServerLogsAsync(int limit = 120)
        => await _http.GetFromJsonAsync<ServerLogsResponse>($"{BaseUrl}/api/server/logs?limit={limit}", JsonOpts);

    public async Task<ApiMessageResponse> PostAsync(string path, object? payload = null)
    {
        var json = JsonSerializer.Serialize(payload ?? new { }, JsonOpts);
        using var content = new StringContent(json, Encoding.UTF8, "application/json");
        using var resp = await _http.PostAsync($"{BaseUrl}{path}", content);
        var text = await resp.Content.ReadAsStringAsync();
        return JsonSerializer.Deserialize<ApiMessageResponse>(text, JsonOpts)
               ?? new ApiMessageResponse { Ok = resp.IsSuccessStatusCode, Message = text };
    }

    public async Task<PresetTestResult> TestPresetAsync(string preset, Dictionary<string, object?> args)
    {
        var json = JsonSerializer.Serialize(new { preset, args }, JsonOpts);
        using var content = new StringContent(json, Encoding.UTF8, "application/json");
        using var resp = await _http.PostAsync($"{BaseUrl}/api/presets/test", content);
        var text = await resp.Content.ReadAsStringAsync();
        return JsonSerializer.Deserialize<PresetTestResult>(text, JsonOpts)
               ?? new PresetTestResult { Ok = false, Status = "error", Detail = text };
    }

    public async Task<ApiMessageResponse> PutJsonAsync(string path, object payload)
    {
        var json = JsonSerializer.Serialize(payload, JsonOpts);
        using var content = new StringContent(json, Encoding.UTF8, "application/json");
        using var resp = await _http.PutAsync($"{BaseUrl}{path}", content);
        var text = await resp.Content.ReadAsStringAsync();
        return JsonSerializer.Deserialize<ApiMessageResponse>(text, JsonOpts)
               ?? new ApiMessageResponse { Ok = resp.IsSuccessStatusCode, Message = text };
    }

    public void Dispose() => _http.Dispose();
}

/// <summary>
/// Arranca automaticamente TikTokZomboid\run_api.py en segundo plano cuando la app se abre
/// apuntando a 127.0.0.1 y el backend aun no esta corriendo. Lo cierra al salir.
/// </summary>
public sealed class BackendProcessHost : IDisposable
{
    private Process? _proc;

    public bool OwnsProcess => _proc is { HasExited: false };

    public static string? FindBackendScript()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        for (int i = 0; i < 8 && dir is not null; i++)
        {
            var candidate = Path.Combine(dir.FullName, "TikTokZomboid", "run_api.py");
            if (File.Exists(candidate))
                return candidate;
            dir = dir.Parent;
        }
        return null;
    }

    public bool TryStartLocalBackend(out string info)
    {
        if (OwnsProcess)
        {
            info = "Backend local ya iniciado por la app";
            return true;
        }
        var script = FindBackendScript();
        if (script is null)
        {
            info = "No se encontro TikTokZomboid\\run_api.py cerca del ejecutable (inicia el backend manualmente).";
            return false;
        }
        var workDir = Path.GetDirectoryName(script)!;
        var psi = new ProcessStartInfo
        {
            FileName = "py",
            Arguments = $"-3.11 \"{script}\"",
            WorkingDirectory = workDir,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        try
        {
            _proc = Process.Start(psi);
            info = $"Backend Python iniciado (PID {_proc?.Id})";
            return _proc is not null;
        }
        catch (Exception ex)
        {
            info = $"No se pudo iniciar Python automaticamente: {ex.Message}";
            return false;
        }
    }

    public void Dispose()
    {
        if (_proc is null) return;
        try
        {
            if (!_proc.HasExited)
            {
                _proc.Kill(entireProcessTree: true);
                _proc.WaitForExit(3000);
            }
        }
        catch
        {
            // Ignorar si ya cerro
        }
        finally
        {
            _proc.Dispose();
            _proc = null;
        }
    }
}
