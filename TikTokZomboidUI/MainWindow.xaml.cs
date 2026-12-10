using System.Collections.ObjectModel;
using System.Globalization;
using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;
using TikTokZomboidUI.Models;
using TikTokZomboidUI.Services;

namespace TikTokZomboidUI;

public partial class MainWindow : Window
{
    private readonly ApiClient _api = new();
    private readonly BackendProcessHost _backendHost = new();
    private readonly DispatcherTimer _pollTimer;
    private readonly MediaPlayer _soundPlayer = new();

    private List<PresetInfo> _allPresets = new();
    private List<RuleDto> _rules = new();
    private ObservableCollection<GiftDto> _gifts = new();
    private JsonObject? _settingsDoc;

    private bool _backendConnected;
    private bool _queuePaused;
    private bool _serverRunning;
    private bool _suppressRuleEvents;
    private bool _userEditedTikTokBox;
    private int _pollCounter;
    private int _lastGiftAlertSeq = -1;
    private bool _alertSoundEnabled = true;
    private string _alertSoundFile = "";
    private double _alertSoundVolume = 0.85;

    // Controles dinamicos para la pestana Presets (nombre arg -> getter de valor)
    private readonly Dictionary<string, Func<object?>> _presetTestArgGetters = new();

    public MainWindow()
    {
        InitializeComponent();
        _pollTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1200) };
        _pollTimer.Tick += async (_, _) => await PollStatusAsync();
        TxtTikTokUser.TextChanged += (_, _) => _userEditedTikTokBox = true;
    }

    // =========================================================================
    // Ciclo de vida y conexion con el backend Python
    // =========================================================================
    private async void MainWindow_Loaded(object sender, RoutedEventArgs e)
    {
        await ConnectToBackendAsync(autoStartIfLocal: true);
        _pollTimer.Start();
    }

    private async void MainWindow_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        _pollTimer.Stop();
        if (_backendHost.OwnsProcess && _serverRunning)
        {
            var answer = MessageBox.Show(
                "El servidor de Project Zomboid esta activo. Quieres guardar el mundo y apagarlo limpiamente antes de salir?",
                "Cerrar TikTok Zomboid Controller",
                MessageBoxButton.YesNoCancel,
                MessageBoxImage.Question);
            if (answer == MessageBoxResult.Cancel)
            {
                e.Cancel = true;
                _pollTimer.Start();
                return;
            }
            if (answer == MessageBoxResult.Yes)
            {
                try
                {
                    await _api.PostAsync("/api/server/stop");
                }
                catch { }
            }
        }
        _backendHost.Dispose();
        _api.Dispose();
    }

    private async void BtnConnectApi_Click(object sender, RoutedEventArgs e)
    {
        _api.SetBaseUrl(TxtBackendUrl.Text);
        await ConnectToBackendAsync(autoStartIfLocal: IsLocalUrl(_api.BaseUrl));
    }

    private static bool IsLocalUrl(string url)
        => url.Contains("127.0.0.1", StringComparison.OrdinalIgnoreCase)
           || url.Contains("localhost", StringComparison.OrdinalIgnoreCase);

    private async Task ConnectToBackendAsync(bool autoStartIfLocal)
    {
        SetFooter("Comprobando conexion con el backend Python...");
        if (await _api.CheckHealthAsync())
        {
            await OnBackendConnectedAsync();
            return;
        }

        if (autoStartIfLocal && IsLocalUrl(_api.BaseUrl))
        {
            if (_backendHost.TryStartLocalBackend(out var info))
            {
                SetFooter($"{info}. Esperando a que responda...");
                for (int i = 0; i < 12; i++)
                {
                    await Task.Delay(350);
                    if (await _api.CheckHealthAsync())
                    {
                        await OnBackendConnectedAsync();
                        return;
                    }
                }
            }
            else
            {
                SetFooter(info);
            }
        }

        _backendConnected = false;
        TxtBackendBadge.Text = "  |  Backend sin conexion (ejecuta: py -3.11 run_api.py)";
        TxtBackendBadge.Foreground = BrushFromHex("#EF4444");
    }

    private async Task OnBackendConnectedAsync()
    {
        _backendConnected = true;
        TxtBackendBadge.Text = $"  |  Conectado ({_api.BaseUrl})";
        TxtBackendBadge.Foreground = BrushFromHex("#22C55E");
        await LoadCatalogAsync();
        await LoadRulesAsync();
        await LoadGiftsAndSettingsAsync();
        await PollStatusAsync();
        SetFooter("Conectado al backend Python.");
    }

    // =========================================================================
    // Pestana 1: Principal (polling ligero de estado)
    // =========================================================================
    private async Task PollStatusAsync()
    {
        if (!_backendConnected)
        {
            if (await _api.CheckHealthAsync())
                await OnBackendConnectedAsync();
            return;
        }

        try
        {
            var st = await _api.GetStatusAsync();
            if (st is null) return;
            UpdateMainDashboard(st);

            _pollCounter++;
            if (_pollCounter % 3 == 0 && (_serverRunning || ListServerLogs.Items.Count == 0))
            {
                await RefreshServerLogsAsync();
            }
        }
        catch
        {
            _backendConnected = false;
            TxtBackendBadge.Text = "  |  Conexion perdida con el backend";
            TxtBackendBadge.Foreground = BrushFromHex("#F59E0B");
        }
    }

    private void UpdateMainDashboard(StatusResponse st)
    {
        // TikTok
        var tkState = st.TikTok.State.ToLowerInvariant();
        TxtTikTokState.Text = tkState.ToUpperInvariant();
        TxtTikTokDetail.Text = string.IsNullOrWhiteSpace(st.TikTok.Detail) ? "-" : st.TikTok.Detail;
        DotTikTok.Fill = StateBrush(tkState);
        if (!_userEditedTikTokBox && !string.IsNullOrWhiteSpace(st.TikTok.Username) && string.IsNullOrWhiteSpace(TxtTikTokUser.Text))
        {
            TxtTikTokUser.Text = st.TikTok.Username;
            _userEditedTikTokBox = false;
        }

        // Servidor PZ
        var srvState = st.Server.State.ToLowerInvariant();
        _serverRunning = srvState is "running" or "starting" or "stopping";
        TxtServerState.Text = srvState.ToUpperInvariant();
        TxtServerDetail.Text = string.IsNullOrWhiteSpace(st.Server.Detail) ? "-" : st.Server.Detail;
        DotServer.Fill = StateBrush(srvState);

        // Mod Lua
        var modAlive = st.Mod.Alive;
        TxtModState.Text = modAlive ? "RESPONDE" : st.Mod.State.ToUpperInvariant();
        DotMod.Fill = modAlive ? BrushFromHex("#22C55E") : (st.Mod.State == "checking" ? BrushFromHex("#F59E0B") : BrushFromHex("#64748B"));
        TxtModDetail.Text = st.Mod.Heartbeat >= 0
            ? $"boot={st.Mod.Boot}  hb={st.Mod.Heartbeat}" + (st.Mod.AgeSeconds.HasValue ? $"  (hace {st.Mod.AgeSeconds:0.0}s)" : "")
            : "Sin ZTC_ack.txt todavia";
        TxtCatalogDetail.Text = $"Presets: {st.CatalogInfo.Count} (fuente: {st.CatalogInfo.Source})";

        // Sistema y cola
        TxtSystemMessage.Text = st.System.Message;
        BtnStartAll.IsEnabled = !st.System.Busy;
        BtnStopAll.IsEnabled = !st.System.Busy;

        _queuePaused = st.Manager.Paused;
        BtnPauseQueue.Content = _queuePaused ? "Reanudar cola" : "Pausar cola";

        // Contadores
        int GetStat(string key) => st.Manager.Stats.TryGetValue(key, out var v) ? v : 0;
        StatLikes.Text = GetStat("likes").ToString();
        StatGifts.Text = GetStat("gifts").ToString();
        StatCoins.Text = GetStat("coins").ToString();
        StatFollows.Text = GetStat("follows").ToString();
        StatShares.Text = GetStat("shares").ToString();
        StatExecuted.Text = GetStat("executed").ToString();
        StatFailed.Text = $"{GetStat("failed")} / {GetStat("dropped")}";

        if (st.Manager.LikesProgress.Count > 0)
        {
            var first = st.Manager.LikesProgress.First();
            if (first.Value.Count >= 2)
                StatLikesProgress.Text = $"Sig.: {first.Value[0]}/{first.Value[1]}";
        }
        else
        {
            StatLikesProgress.Text = "";
        }

        // Cola pendiente
        TxtQueueHeader.Text = $"Cola de efectos pendientes ({st.Pending.Count})";
        ListPending.Items.Clear();
        foreach (var job in st.Pending)
        {
            var argsStr = string.Join(" ", job.Args.Select(kv => $"{kv.Key}={kv.Value}"));
            ListPending.Items.Add($"en {job.InSeconds:0.0}s | {job.Preset} {argsStr}  ({job.Rule})");
        }

        // Historial (mas reciente arriba)
        ListHistory.Items.Clear();
        for (int i = st.History.Count - 1; i >= 0; i--)
        {
            ListHistory.Items.Add(st.History[i].FormatLine());
        }

        // Sonido de donacion (solo cuando aumenta el contador respecto al estado inicial)
        if (_lastGiftAlertSeq < 0)
        {
            _lastGiftAlertSeq = st.Manager.GiftAlertSeq;
        }
        else if (st.Manager.GiftAlertSeq > _lastGiftAlertSeq)
        {
            _lastGiftAlertSeq = st.Manager.GiftAlertSeq;
            if (_alertSoundEnabled)
                PlayDonationSound();
        }
    }

    private void PlayDonationSound(string? overridePath = null)
    {
        try
        {
            var custom = (overridePath ?? _alertSoundFile).Trim();
            var path = !string.IsNullOrEmpty(custom) && File.Exists(custom)
                ? custom
                : Path.Combine(AppContext.BaseDirectory, "Assets", "donation_pling.wav");
            if (!File.Exists(path)) return;
            _soundPlayer.Stop();
            _soundPlayer.Open(new Uri(path, UriKind.Absolute));
            _soundPlayer.Volume = Math.Clamp(_alertSoundVolume, 0.0, 1.0);
            _soundPlayer.Position = TimeSpan.Zero;
            _soundPlayer.Play();
        }
        catch { }
    }

    private async Task RefreshServerLogsAsync()
    {
        try
        {
            var resp = await _api.GetServerLogsAsync(100);
            if (resp is null) return;
            ListServerLogs.Items.Clear();
            foreach (var ln in resp.Lines)
                ListServerLogs.Items.Add(ln);
            if (ListServerLogs.Items.Count > 0)
                ListServerLogs.ScrollIntoView(ListServerLogs.Items[^1]);
        }
        catch { }
    }

    private async void BtnRefreshLogs_Click(object sender, RoutedEventArgs e) => await RefreshServerLogsAsync();

    private async void BtnStartAll_Click(object sender, RoutedEventArgs e)
    {
        var user = TxtTikTokUser.Text.Trim().TrimStart('@');
        await RunApiActionAsync("/api/system/start", new { start_server = true, start_tiktok = !string.IsNullOrWhiteSpace(user), username = user });
    }

    private async void BtnStopAll_Click(object sender, RoutedEventArgs e)
        => await RunApiActionAsync("/api/system/stop", new { stop_server = true });

    private async void BtnServerStart_Click(object sender, RoutedEventArgs e)
        => await RunApiActionAsync("/api/server/start");

    private async void BtnServerStop_Click(object sender, RoutedEventArgs e)
        => await RunApiActionAsync("/api/server/stop");

    private async void BtnTikTokStart_Click(object sender, RoutedEventArgs e)
    {
        var user = TxtTikTokUser.Text.Trim().TrimStart('@');
        if (string.IsNullOrWhiteSpace(user))
        {
            MessageBox.Show("Escribe tu usuario de TikTok (sin @) antes de conectar.", "Falta usuario", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        await RunApiActionAsync("/api/tiktok/start", new { username = user });
    }

    private async void BtnTikTokStop_Click(object sender, RoutedEventArgs e)
        => await RunApiActionAsync("/api/tiktok/stop");

    private async void BtnTogglePause_Click(object sender, RoutedEventArgs e)
        => await RunApiActionAsync(_queuePaused ? "/api/queue/resume" : "/api/queue/pause");

    private async void BtnClearQueue_Click(object sender, RoutedEventArgs e)
        => await RunApiActionAsync("/api/queue/clear");

    private async Task RunApiActionAsync(string path, object? payload = null)
    {
        if (!_backendConnected)
        {
            MessageBox.Show("No hay conexion con el backend Python.", "Sin conexion", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }
        try
        {
            var resp = await _api.PostAsync(path, payload);
            SetFooter(resp.Message ?? resp.Error ?? (resp.Ok ? "OK" : "Error"));
            await PollStatusAsync();
        }
        catch (Exception ex)
        {
            SetFooter($"Error: {ex.Message}");
        }
    }

    private async void MainTabs_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_backendConnected || e.Source is not TabControl tc) return;
        if (tc.SelectedIndex == 2 && _allPresets.Count == 0)
            await LoadCatalogAsync();
    }

    // =========================================================================
    // Pestana 3: Catalogo de Presets + Formulario dinamico de prueba
    // =========================================================================
    private async Task LoadCatalogAsync()
    {
        try
        {
            var resp = await _api.GetPresetsAsync();
            if (resp is null) return;
            _allPresets = resp.Presets;
            TxtPresetsCount.Text = $"Presets ({_allPresets.Count}) [{resp.Source}]";
            ApplyPresetFilter();
        }
        catch (Exception ex)
        {
            SetFooter($"No se pudo cargar el catalogo de presets: {ex.Message}");
        }
    }

    private void ApplyPresetFilter()
    {
        var query = (TxtPresetSearch.Text ?? "").Trim();
        var filtered = string.IsNullOrEmpty(query)
            ? _allPresets
            : _allPresets.Where(p =>
                p.Name.Contains(query, StringComparison.OrdinalIgnoreCase) ||
                p.Description.Contains(query, StringComparison.OrdinalIgnoreCase)).ToList();
        ListPresets.ItemsSource = filtered;
    }

    private async void BtnReloadPresets_Click(object sender, RoutedEventArgs e) => await LoadCatalogAsync();
    private void TxtPresetSearch_TextChanged(object sender, TextChangedEventArgs e) => ApplyPresetFilter();

    private void ListPresets_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        _presetTestArgGetters.Clear();
        PanelPresetTestArgs.Children.Clear();
        if (ListPresets.SelectedItem is not PresetInfo preset)
        {
            BtnTestPreset.IsEnabled = false;
            return;
        }

        TxtPresetTitle.Text = preset.Name;
        TxtPresetWhere.Text = $"[{preset.Where}]";
        TxtPresetDesc.Text = preset.Description;
        TxtPresetExample.Text = string.IsNullOrWhiteSpace(preset.Example) ? "" : $"Ejemplo: {preset.Example}";
        BtnTestPreset.IsEnabled = true;

        if (preset.Args.Count == 0)
        {
            PanelPresetTestArgs.Children.Add(new TextBlock
            {
                Text = "Este preset no requiere argumentos.",
                Foreground = BrushFromHex("#9AA5B8"),
            });
            return;
        }

        foreach (var arg in preset.Args)
        {
            var (row, getter) = BuildDynamicArgRow(arg, arg.Default, onChange: null);
            _presetTestArgGetters[arg.Name] = getter;
            PanelPresetTestArgs.Children.Add(row);
        }
    }

    private async void BtnTestPreset_Click(object sender, RoutedEventArgs e)
    {
        if (ListPresets.SelectedItem is not PresetInfo preset) return;
        BtnTestPreset.IsEnabled = false;
        TxtPresetTestOutput.Text = $"Enviando '{preset.Name}' al juego...";
        try
        {
            var args = new Dictionary<string, object?>();
            foreach (var kv in _presetTestArgGetters)
            {
                var val = kv.Value();
                if (val is not null && val.ToString() != "")
                    args[kv.Key] = val;
            }
            var res = await _api.TestPresetAsync(preset.Name, args);
            TxtPresetTestOutput.Text = $"RESULTADO ({res.LatencySeconds:0.00}s): {res.Status} -> {res.Detail}";
            TxtPresetTestOutput.Foreground = res.Ok ? BrushFromHex("#22C55E") : BrushFromHex("#EF4444");
        }
        catch (Exception ex)
        {
            TxtPresetTestOutput.Text = $"Error al probar preset: {ex.Message}";
            TxtPresetTestOutput.Foreground = BrushFromHex("#EF4444");
        }
        finally
        {
            BtnTestPreset.IsEnabled = true;
        }
    }

    // =========================================================================
    // Pestana 2A: Editor visual de Reglas
    // =========================================================================
    private async Task LoadRulesAsync()
    {
        try
        {
            var resp = await _api.GetRulesAsync();
            if (resp is null) return;
            _rules = resp.Rules;
            RefreshRulesList(selectIndex: _rules.Count > 0 ? 0 : -1);
        }
        catch (Exception ex)
        {
            SetFooter($"Error cargando reglas: {ex.Message}");
        }
    }

    private void RefreshRulesList(int selectIndex = -1)
    {
        var prev = selectIndex >= 0 ? selectIndex : ListRules.SelectedIndex;
        ListRules.ItemsSource = null;
        ListRules.ItemsSource = _rules;
        if (_rules.Count > 0)
            ListRules.SelectedIndex = Math.Clamp(prev < 0 ? 0 : prev, 0, _rules.Count - 1);
        else
            PanelRuleEditor.IsEnabled = false;
    }

    private RuleDto? CurrentRule => ListRules.SelectedItem as RuleDto;

    private void ListRules_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        LoadRuleIntoEditor(CurrentRule);
    }

    private void LoadRuleIntoEditor(RuleDto? rule)
    {
        _suppressRuleEvents = true;
        try
        {
            if (rule is null)
            {
                PanelRuleEditor.IsEnabled = false;
                return;
            }
            PanelRuleEditor.IsEnabled = true;

            if (rule.Problems is { Count: > 0 })
            {
                TxtRuleIssues.Text = "Problemas: " + string.Join(" | ", rule.Problems);
                TxtRuleIssues.Visibility = Visibility.Visible;
            }
            else
            {
                TxtRuleIssues.Visibility = Visibility.Collapsed;
            }

            TxtRuleName.Text = rule.Name;
            TxtRuleId.Text = rule.Id;
            ChkRuleEnabled.IsChecked = rule.Enabled;
            TxtRuleCooldown.Text = (rule.CooldownSeconds ?? 0).ToString(CultureInfo.InvariantCulture);
            TxtRulePriority.Text = (rule.Priority ?? 0).ToString(CultureInfo.InvariantCulture);
            ChkRuleStop.IsChecked = rule.Stop ?? false;

            var tType = GetTriggerString(rule.Trigger, "type", "gift");
            SelectComboText(CmbTriggerType, tType);
            UpdateTriggerPanelsVisibility(tType);

            TxtGiftNames.Text = GetTriggerListText(rule.Trigger, "gift");
            TxtMinCoins.Text = GetTriggerNumberText(rule.Trigger, "min_coins");
            TxtMaxCoins.Text = GetTriggerNumberText(rule.Trigger, "max_coins");
            SelectComboText(CmbCountMode, rule.CountMode ?? "once");
            TxtCountMax.Text = (rule.CountMax ?? 10).ToString(CultureInfo.InvariantCulture);
            TxtCountArg.Text = rule.CountArg ?? "";

            TxtLikesEvery.Text = GetTriggerNumberText(rule.Trigger, "every", "100");
            TxtChatContains.Text = GetTriggerListText(rule.Trigger, "contains");

            RebuildRuleActionsUI(rule);
        }
        finally
        {
            _suppressRuleEvents = false;
        }
    }

    private void UpdateTriggerPanelsVisibility(string triggerType)
    {
        PanelTriggerGift.Visibility = triggerType == "gift" ? Visibility.Visible : Visibility.Collapsed;
        PanelTriggerLikes.Visibility = triggerType == "likes" ? Visibility.Visible : Visibility.Collapsed;
        PanelTriggerChat.Visibility = triggerType == "chat" ? Visibility.Visible : Visibility.Collapsed;
    }

    private void CmbTriggerType_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_suppressRuleEvents) return;
        var tType = GetComboText(CmbTriggerType, "gift");
        UpdateTriggerPanelsVisibility(tType);
        SyncEditorToCurrentRule();
    }

    private void RuleField_Changed(object sender, RoutedEventArgs e)
    {
        if (_suppressRuleEvents) return;
        SyncEditorToCurrentRule();
    }

    private void SyncEditorToCurrentRule()
    {
        var rule = CurrentRule;
        if (rule is null) return;

        rule.Name = TxtRuleName.Text.Trim();
        rule.Id = TxtRuleId.Text.Trim();
        rule.Enabled = ChkRuleEnabled.IsChecked == true;
        rule.CooldownSeconds = double.TryParse(TxtRuleCooldown.Text, NumberStyles.Any, CultureInfo.InvariantCulture, out var cd) ? Math.Max(0, cd) : 0;
        rule.Priority = int.TryParse(TxtRulePriority.Text, out var pr) ? pr : 0;
        rule.Stop = ChkRuleStop.IsChecked == true;

        var tType = GetComboText(CmbTriggerType, "gift");
        var trig = new Dictionary<string, object?> { ["type"] = tType };
        if (tType == "gift")
        {
            var names = SplitCsv(TxtGiftNames.Text);
            if (names.Count > 0) trig["gift"] = names;
            if (int.TryParse(TxtMinCoins.Text.Trim(), out var minC)) trig["min_coins"] = minC;
            if (int.TryParse(TxtMaxCoins.Text.Trim(), out var maxC)) trig["max_coins"] = maxC;
            rule.CountMode = GetComboText(CmbCountMode, "once");
            rule.CountMax = int.TryParse(TxtCountMax.Text.Trim(), out var cm) ? Math.Max(1, cm) : 10;
            rule.CountArg = string.IsNullOrWhiteSpace(TxtCountArg.Text) ? null : TxtCountArg.Text.Trim();
        }
        else
        {
            rule.CountMode = "once";
            rule.CountArg = null;
            if (tType == "likes")
            {
                trig["every"] = int.TryParse(TxtLikesEvery.Text.Trim(), out var ev) ? Math.Max(1, ev) : 100;
            }
            else if (tType == "chat")
            {
                var terms = SplitCsv(TxtChatContains.Text);
                if (terms.Count > 0) trig["contains"] = terms;
            }
        }

        // Convertir trigger dict a JsonElement dict para mantener el modelo consistente
        var json = JsonSerializer.Serialize(trig);
        rule.Trigger = JsonSerializer.Deserialize<Dictionary<string, JsonElement>>(json) ?? new();

        ListRules.Items.Refresh();
    }

    private void RebuildRuleActionsUI(RuleDto rule)
    {
        PanelRuleActions.Children.Clear();
        var presetNames = _allPresets.Select(p => p.Name).ToList();

        for (int idx = 0; idx < rule.Actions.Count; idx++)
        {
            var action = rule.Actions[idx];
            int actionIndex = idx;

            var card = new Border
            {
                Background = BrushFromHex("#1A1F29"),
                BorderBrush = BrushFromHex("#2E3748"),
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(6),
                Padding = new Thickness(10),
                Margin = new Thickness(0, 0, 0, 8),
            };
            var stack = new StackPanel();

            // Cabecera de accion: ComboBox Preset + delay_s + Quitar
            var header = new Grid { Margin = new Thickness(0, 0, 0, 8) };
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(110) });
            header.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

            var cmbPreset = new ComboBox { Margin = new Thickness(0, 0, 8, 0), IsEditable = true };
            foreach (var name in presetNames) cmbPreset.Items.Add(name);
            cmbPreset.Text = action.Preset;

            var txtDelay = new TextBox
            {
                Text = action.DelaySeconds.ToString(CultureInfo.InvariantCulture),
                Margin = new Thickness(0, 0, 8, 0),
                ToolTip = "Retraso en segundos respecto a la accion anterior (delay_s)",
            };
            txtDelay.TextChanged += (_, _) =>
            {
                if (double.TryParse(txtDelay.Text, NumberStyles.Any, CultureInfo.InvariantCulture, out var d))
                    action.DelaySeconds = Math.Max(0, d);
            };

            var btnRemove = new Button { Content = "Quitar", Padding = new Thickness(8, 3, 8, 3) };
            btnRemove.IsEnabled = rule.Actions.Count > 1;
            btnRemove.Click += (_, _) =>
            {
                rule.Actions.RemoveAt(actionIndex);
                RebuildRuleActionsUI(rule);
            };

            var presetWrap = new StackPanel();
            presetWrap.Children.Add(new TextBlock { Text = $"Accion #{idx + 1}: Preset", FontSize = 11, Foreground = BrushFromHex("#9AA5B8") });
            presetWrap.Children.Add(cmbPreset);
            Grid.SetColumn(presetWrap, 0);

            var delayWrap = new StackPanel();
            delayWrap.Children.Add(new TextBlock { Text = "Retraso (seg)", FontSize = 11, Foreground = BrushFromHex("#9AA5B8") });
            delayWrap.Children.Add(txtDelay);
            Grid.SetColumn(delayWrap, 1);

            Grid.SetColumn(btnRemove, 2);
            btnRemove.VerticalAlignment = VerticalAlignment.Bottom;

            header.Children.Add(presetWrap);
            header.Children.Add(delayWrap);
            header.Children.Add(btnRemove);
            stack.Children.Add(header);

            // Panel de argumentos dinamicos de esta accion
            var argsPanel = new StackPanel();
            void PopulateArgs(string presetName)
            {
                argsPanel.Children.Clear();
                var spec = _allPresets.FirstOrDefault(p => p.Name == presetName);
                if (spec is null)
                {
                    argsPanel.Children.Add(new TextBlock { Text = "Preset no encontrado en el catalogo.", Foreground = BrushFromHex("#F59E0B"), FontSize = 12 });
                    return;
                }
                if (spec.Args.Count == 0)
                {
                    argsPanel.Children.Add(new TextBlock { Text = "Sin argumentos.", Foreground = BrushFromHex("#9AA5B8"), FontSize = 12 });
                    return;
                }
                foreach (var argSpec in spec.Args)
                {
                    string? currentVal = action.Args.TryGetValue(argSpec.Name, out var existing) && existing is not null
                        ? JsonObjToString(existing)
                        : argSpec.Default;
                    var (row, getter) = BuildDynamicArgRow(argSpec, currentVal, onChange: val =>
                    {
                        if (val is null || val.ToString() == "")
                            action.Args.Remove(argSpec.Name);
                        else
                            action.Args[argSpec.Name] = val;
                    });
                    argsPanel.Children.Add(row);
                }
            }

            PopulateArgs(action.Preset);
            cmbPreset.SelectionChanged += (_, _) =>
            {
                if (cmbPreset.SelectedItem is string chosen && chosen != action.Preset)
                {
                    action.Preset = chosen;
                    action.Args.Clear();
                    PopulateArgs(chosen);
                }
            };

            stack.Children.Add(argsPanel);
            card.Child = stack;
            PanelRuleActions.Children.Add(card);
        }
    }

    private void RefreshGiftPicker()
    {
        CmbGiftPicker.Items.Clear();
        foreach (var g in _gifts.Where(x => !string.IsNullOrWhiteSpace(x.Name)).OrderBy(x => x.Coins).ThenBy(x => x.Name))
        {
            CmbGiftPicker.Items.Add(new ComboBoxItem
            {
                Content = $"{g.Name} ({g.Coins} mon.)",
                Tag = g.Name,
            });
        }
        if (CmbGiftPicker.Items.Count > 0)
            CmbGiftPicker.SelectedIndex = 0;
    }

    private void BtnInsertGift_Click(object sender, RoutedEventArgs e)
    {
        if (CmbGiftPicker.SelectedItem is not ComboBoxItem item || item.Tag is not string giftName)
            return;
        var current = SplitCsv(TxtGiftNames.Text);
        if (!current.Any(x => string.Equals(x, giftName, StringComparison.OrdinalIgnoreCase)))
        {
            current.Add(giftName);
            TxtGiftNames.Text = string.Join(", ", current);
        }
    }

    private void BtnAddAction_Click(object sender, RoutedEventArgs e)
    {
        var rule = CurrentRule;
        if (rule is null) return;
        var defaultPreset = _allPresets.FirstOrDefault()?.Name ?? "spawn_zombie";
        rule.Actions.Add(new ActionDto { Preset = defaultPreset, Args = new(), DelaySeconds = 0 });
        RebuildRuleActionsUI(rule);
    }

    private void BtnRuleNew_Click(object sender, RoutedEventArgs e)
    {
        var id = $"regla_{_rules.Count + 1}";
        var defaultPreset = _allPresets.FirstOrDefault(p => p.Name == "spawn_zombie")?.Name ?? _allPresets.FirstOrDefault()?.Name ?? "ping";
        var rule = new RuleDto
        {
            Id = id,
            Name = "Nueva regla",
            Enabled = true,
            Trigger = JsonSerializer.Deserialize<Dictionary<string, JsonElement>>("{\"type\":\"gift\",\"gift\":[\"Rose\"]}")!,
            Actions = new List<ActionDto> { new() { Preset = defaultPreset, Args = new() } },
            CountMode = "once",
            CountMax = 5,
        };
        _rules.Add(rule);
        RefreshRulesList(selectIndex: _rules.Count - 1);
    }

    private void BtnRuleDuplicate_Click(object sender, RoutedEventArgs e)
    {
        if (CurrentRule is null) return;
        var clone = JsonSerializer.Deserialize<RuleDto>(JsonSerializer.Serialize(CurrentRule))!;
        clone.Id = $"{clone.Id}_copia";
        clone.Name = $"{clone.Name} (copia)";
        _rules.Add(clone);
        RefreshRulesList(selectIndex: _rules.Count - 1);
    }

    private void BtnRuleDelete_Click(object sender, RoutedEventArgs e)
    {
        if (CurrentRule is null) return;
        var idx = ListRules.SelectedIndex;
        _rules.RemoveAt(idx);
        RefreshRulesList(selectIndex: Math.Min(idx, _rules.Count - 1));
    }

    private async void BtnRulesReload_Click(object sender, RoutedEventArgs e)
    {
        await LoadRulesAsync();
        SetFooter("Reglas recargadas desde disco.");
    }

    private async void BtnRulesSave_Click(object sender, RoutedEventArgs e)
    {
        SyncEditorToCurrentRule();
        try
        {
            // Construir payload limpio sin campos calculados ('active', 'problems')
            var cleanList = _rules.Select(r =>
            {
                var d = new Dictionary<string, object?>
                {
                    ["id"] = r.Id,
                    ["name"] = r.Name,
                    ["enabled"] = r.Enabled,
                    ["trigger"] = r.Trigger,
                    ["actions"] = r.Actions.Select(a =>
                    {
                        var act = new Dictionary<string, object?>
                        {
                            ["preset"] = a.Preset,
                            ["args"] = a.Args,
                        };
                        if (a.DelaySeconds > 0) act["delay_s"] = a.DelaySeconds;
                        return act;
                    }).ToList(),
                };
                if (!string.IsNullOrEmpty(r.CountMode) && r.CountMode != "once")
                {
                    d["count_mode"] = r.CountMode;
                    d["count_max"] = r.CountMax ?? 10;
                    if (!string.IsNullOrEmpty(r.CountArg)) d["count_arg"] = r.CountArg;
                }
                if ((r.CooldownSeconds ?? 0) > 0) d["cooldown_s"] = r.CooldownSeconds;
                if ((r.Priority ?? 0) != 0) d["priority"] = r.Priority;
                if (r.Stop == true) d["stop"] = true;
                return d;
            }).ToList();

            var resp = await _api.PutJsonAsync("/api/rules", new { rules = cleanList });
            await LoadRulesAsync();

            if (resp.Issues is { Count: > 0 })
            {
                MessageBox.Show(
                    "Reglas guardadas, pero hay avisos de validacion:\n\n- " + string.Join("\n- ", resp.Issues),
                    "Reglas guardadas con avisos",
                    MessageBoxButton.OK,
                    MessageBoxImage.Warning);
            }
            else
            {
                SetFooter("Reglas guardadas y validadas correctamente.");
                MessageBox.Show("Reglas guardadas y validadas sin errores.", "Listo", MessageBoxButton.OK, MessageBoxImage.Information);
            }
        }
        catch (Exception ex)
        {
            MessageBox.Show($"No se pudieron guardar las reglas: {ex.Message}", "Error", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    // =========================================================================
    // Pestana 2B: Regalos de referencia y Ajustes
    // =========================================================================
    private async Task LoadGiftsAndSettingsAsync()
    {
        try
        {
            var gResp = await _api.GetGiftsAsync();
            if (gResp is not null)
            {
                _gifts = new ObservableCollection<GiftDto>(gResp.Gifts);
                GridGifts.ItemsSource = _gifts;
                RefreshGiftPicker();
            }

            _settingsDoc = await _api.GetSettingsAsync();
            if (_settingsDoc is not null)
            {
                TxtSetUsername.Text = _settingsDoc["tiktok_username"]?.GetValue<string>() ?? "";
                TxtSetServerDir.Text = _settingsDoc["pz_server_dir"]?.GetValue<string>() ?? "";
                TxtSetServerName.Text = _settingsDoc["server_name"]?.GetValue<string>() ?? "ztc";
                var srv = _settingsDoc["server"]?.AsObject();
                TxtSetHeap.Text = srv?["heap"]?.GetValue<string>() ?? "4g";
                ChkSetShowConsole.IsChecked = srv?["show_console"]?.GetValue<bool>() ?? false;
                var tk = _settingsDoc["tiktok"]?.AsObject();
                SelectComboText(CmbSetStreakMode, tk?["streak_mode"]?.GetValue<string>() ?? "end");

                var alerts = _settingsDoc["donation_alerts"]?.AsObject();
                ChkAlertSayInGame.IsChecked = alerts?["say_in_game"]?.GetValue<bool>() ?? true;
                _alertSoundEnabled = alerts?["sound_enabled"]?.GetValue<bool>() ?? true;
                _alertSoundFile = alerts?["sound_file"]?.GetValue<string>() ?? "";
                _alertSoundVolume = alerts?["sound_volume"]?.GetValue<double>() ?? 0.85;
                ChkAlertSoundEnabled.IsChecked = _alertSoundEnabled;
                TxtAlertSoundFile.Text = _alertSoundFile;
            }
        }
        catch (Exception ex)
        {
            SetFooter($"Error cargando regalos/ajustes: {ex.Message}");
        }
    }

    private async void BtnSaveGifts_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            GridGifts.CommitEdit();
            var list = _gifts.Where(g => !string.IsNullOrWhiteSpace(g.Name)).Select(g => new
            {
                name = g.Name.Trim(),
                id = g.Id,
                coins = Math.Max(0, g.Coins),
                aliases = g.Aliases,
            }).ToList();
            await _api.PutJsonAsync("/api/gifts", new { gifts = list });
            RefreshGiftPicker();
            SetFooter("Catalogo de regalos guardado.");
            MessageBox.Show("Regalos guardados correctamente.", "Listo", MessageBoxButton.OK, MessageBoxImage.Information);
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Error guardando regalos: {ex.Message}", "Error", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private async void BtnSaveSettings_Click(object sender, RoutedEventArgs e)
    {
        if (_settingsDoc is null) return;
        try
        {
            var user = TxtSetUsername.Text.Trim().TrimStart('@');
            _settingsDoc["tiktok_username"] = user;
            _settingsDoc["pz_server_dir"] = TxtSetServerDir.Text.Trim();
            _settingsDoc["server_name"] = TxtSetServerName.Text.Trim();

            var srv = _settingsDoc["server"]?.AsObject() ?? new JsonObject();
            srv["heap"] = TxtSetHeap.Text.Trim();
            srv["show_console"] = ChkSetShowConsole.IsChecked == true;
            _settingsDoc["server"] = srv;

            var tk = _settingsDoc["tiktok"]?.AsObject() ?? new JsonObject();
            tk["streak_mode"] = GetComboText(CmbSetStreakMode, "end");
            _settingsDoc["tiktok"] = tk;

            var alerts = _settingsDoc["donation_alerts"]?.AsObject() ?? new JsonObject();
            alerts["enabled"] = true;
            alerts["say_in_game"] = ChkAlertSayInGame.IsChecked == true;
            alerts["sound_enabled"] = ChkAlertSoundEnabled.IsChecked == true;
            alerts["sound_file"] = TxtAlertSoundFile.Text.Trim();
            _settingsDoc["donation_alerts"] = alerts;

            _alertSoundEnabled = ChkAlertSoundEnabled.IsChecked == true;
            _alertSoundFile = TxtAlertSoundFile.Text.Trim();

            await _api.PutJsonAsync("/api/settings", _settingsDoc);
            TxtTikTokUser.Text = user;
            SetFooter("Ajustes guardados en settings.json.");
            MessageBox.Show("Ajustes guardados correctamente.", "Listo", MessageBoxButton.OK, MessageBoxImage.Information);
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Error guardando ajustes: {ex.Message}", "Error", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    private void BtnBrowseSound_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Elegir sonido de donacion",
            Filter = "Archivos de audio (*.wav;*.mp3)|*.wav;*.mp3|Todos los archivos (*.*)|*.*",
        };
        if (dlg.ShowDialog() == true)
            TxtAlertSoundFile.Text = dlg.FileName;
    }

    private void BtnTestSound_Click(object sender, RoutedEventArgs e)
    {
        PlayDonationSound(TxtAlertSoundFile.Text.Trim());
    }

    // =========================================================================
    // Constructor dinamico de campos de argumentos (usado en Reglas y Presets)
    // =========================================================================
    private static (UIElement Row, Func<object?> Getter) BuildDynamicArgRow(
        PresetArgInfo spec,
        string? initialValue,
        Action<object?>? onChange)
    {
        var grid = new Grid { Margin = new Thickness(0, 0, 0, 6) };
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(160) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(180) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });

        var rangeText = (spec.Min.HasValue || spec.Max.HasValue)
            ? $" [{spec.Min?.ToString("G") ?? ""}..{spec.Max?.ToString("G") ?? ""}]"
            : "";
        var lbl = new TextBlock
        {
            Text = $"{spec.Name} ({spec.Type}{rangeText})" + (spec.Required ? " *" : ""),
            VerticalAlignment = VerticalAlignment.Center,
            Margin = new Thickness(0, 0, 8, 0),
        };
        Grid.SetColumn(lbl, 0);
        grid.Children.Add(lbl);

        Func<object?> getter;
        if (spec.Type == "bool")
        {
            var chk = new CheckBox
            {
                IsChecked = initialValue?.Equals("true", StringComparison.OrdinalIgnoreCase) == true || initialValue == "1",
                Content = "Activado (true)",
            };
            getter = () => chk.IsChecked == true;
            if (onChange is not null)
            {
                chk.Checked += (_, _) => onChange(true);
                chk.Unchecked += (_, _) => onChange(false);
            }
            Grid.SetColumn(chk, 1);
            grid.Children.Add(chk);
        }
        else
        {
            var tb = new TextBox { Text = initialValue ?? "", Margin = new Thickness(0, 0, 8, 0) };
            getter = () => CoerceArgText(spec, tb.Text);
            if (onChange is not null)
                tb.TextChanged += (_, _) => onChange(CoerceArgText(spec, tb.Text));
            Grid.SetColumn(tb, 1);
            grid.Children.Add(tb);
        }

        var desc = new TextBlock
        {
            Text = spec.Description,
            Foreground = BrushFromHex("#9AA5B8"),
            FontSize = 11,
            VerticalAlignment = VerticalAlignment.Center,
            TextWrapping = TextWrapping.Wrap,
        };
        Grid.SetColumn(desc, 2);
        grid.Children.Add(desc);

        return (grid, getter);
    }

    private static object? CoerceArgText(PresetArgInfo spec, string text)
    {
        var t = text.Trim();
        if (string.IsNullOrEmpty(t)) return null;
        if (spec.Type == "int" && int.TryParse(t, out var iv)) return iv;
        if (spec.Type == "float" && double.TryParse(t, NumberStyles.Any, CultureInfo.InvariantCulture, out var fv)) return fv;
        return t;
    }

    // =========================================================================
    // Utilidades pequenas
    // =========================================================================
    private void SetFooter(string message) => TxtFooter.Text = $"[{DateTime.Now:HH:mm:ss}] {message}";

    private static SolidColorBrush BrushFromHex(string hex)
        => (SolidColorBrush)new BrushConverter().ConvertFrom(hex)!;

    private static SolidColorBrush StateBrush(string state) => state switch
    {
        "connected" or "running" or "responding" => BrushFromHex("#22C55E"),
        "connecting" or "reconnecting" or "starting" or "stopping" or "offline" => BrushFromHex("#F59E0B"),
        "error" => BrushFromHex("#EF4444"),
        _ => BrushFromHex("#64748B"),
    };

    private static string GetComboText(ComboBox cmb, string fallback)
        => (cmb.SelectedItem as ComboBoxItem)?.Content?.ToString() ?? (cmb.Text is { Length: > 0 } ? cmb.Text : fallback);

    private static void SelectComboText(ComboBox cmb, string target)
    {
        foreach (var item in cmb.Items)
        {
            if (item is ComboBoxItem cbi && string.Equals(cbi.Content?.ToString(), target, StringComparison.OrdinalIgnoreCase))
            {
                cmb.SelectedItem = cbi;
                return;
            }
        }
        if (cmb.Items.Count > 0) cmb.SelectedIndex = 0;
    }

    private static List<string> SplitCsv(string text)
        => text.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).ToList();

    private static string GetTriggerString(Dictionary<string, JsonElement> trig, string key, string fallback)
        => trig.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.String ? (el.GetString() ?? fallback) : fallback;

    private static string GetTriggerNumberText(Dictionary<string, JsonElement> trig, string key, string fallback = "")
        => trig.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.Number ? el.GetRawText() : fallback;

    private static string GetTriggerListText(Dictionary<string, JsonElement> trig, string key)
    {
        if (!trig.TryGetValue(key, out var el)) return "";
        if (el.ValueKind == JsonValueKind.Array)
            return string.Join(", ", el.EnumerateArray().Select(x => x.ToString()));
        return el.ToString();
    }

    private static string JsonObjToString(object obj)
    {
        if (obj is JsonElement je)
        {
            return je.ValueKind switch
            {
                JsonValueKind.True => "true",
                JsonValueKind.False => "false",
                JsonValueKind.String => je.GetString() ?? "",
                _ => je.GetRawText(),
            };
        }
        if (obj is bool b) return b ? "true" : "false";
        return Convert.ToString(obj, CultureInfo.InvariantCulture) ?? "";
    }
}
