using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using MelonLoader;
using MelonLoader.Utils;

namespace Wmr.Host
{
    // WMR Studio <-> Data Center v1 bridge: local files only, no sockets,
    // shell commands, game save access, cheat commands or privilege escalation.
    // Studio may request a single user-initiated refresh; the existing Host
    // will ONLY load/replace hash-approved packages from enabled.json.
    // Old MelonMods/Plugins are never affected by the bridge.
    public sealed partial class Loader
    {
        private const long BridgeIntervalMs = 1000;
        private const int BridgeCommandMaxBytes = 2048;
        private const int BridgeStatusMaxBytes = 4096;
        private const string BridgeStatusSchema = "wmr.bridge.status.v1";
        private const string BridgeCommandSchema = "wmr.bridge.command.v1";

        private string _bridgeDirectory;
        private long _bridgeNextTick;
        private int _bridgeErrors;
        private bool _bridgeInitialized;
        private string _bridgeLastRequestId = "";
        private string _bridgeLastRequestResult = "NONE";

        private sealed class BridgeCommand
        {
            [JsonPropertyName("schema")] public string Schema { get; set; }
            [JsonPropertyName("game_app_id")] public string AppId { get; set; }
            [JsonPropertyName("request_id")] public string RequestId { get; set; }
            [JsonPropertyName("action")] public string Action { get; set; }
        }

        private sealed class BridgeStatus
        {
            [JsonPropertyName("schema")] public string Schema { get; set; }
            [JsonPropertyName("game_app_id")] public string AppId { get; set; }
            [JsonPropertyName("host_version")] public string Version { get; set; }
            [JsonPropertyName("pid")] public int Pid { get; set; }
            [JsonPropertyName("utc_ms")] public long UtcMs { get; set; }
            [JsonPropertyName("status")] public string State { get; set; }
            [JsonPropertyName("safe_mode")] public bool SafeMode { get; set; }
            [JsonPropertyName("managed_mods")] public int ManagedMods { get; set; }
            [JsonPropertyName("event_packs")] public int EventPacks { get; set; }
            [JsonPropertyName("hub_gui_ok")] public bool GuiAvailable { get; set; }
            [JsonPropertyName("last_request_id")] public string LastRequestId { get; set; }
            [JsonPropertyName("last_request_result")] public string LastRequestResult { get; set; }
        }

        private void BridgeEnsureInitialized()
        {
            if (_bridgeInitialized) return;
            var wmr = Path.Combine(MelonEnvironment.UserDataDirectory, "Wmr");
            if (!Directory.Exists(wmr) || IsReparse(wmr))
                throw new InvalidDataException("UNSAFE_WMR_BRIDGE_PARENT");
            var directory = Path.Combine(wmr, "Bridge");
            if (Directory.Exists(directory) && IsReparse(directory))
                throw new InvalidDataException("UNSAFE_WMR_BRIDGE_DIRECTORY");
            if (!Directory.Exists(directory))
                Directory.CreateDirectory(directory);
            if (IsReparse(directory))
                throw new InvalidDataException("UNSAFE_WMR_BRIDGE_DIRECTORY");
            _bridgeDirectory = directory;
            _bridgeInitialized = true;
        }

        private static bool BridgeUnsafeFile(string path)
        {
            return File.Exists(path) && IsReparse(path);
        }

        private void BridgeWriteStatus(string state)
        {
            if (!_bridgeInitialized) return;
            var path = Path.Combine(_bridgeDirectory, "status.json");
            var temporary = Path.Combine(_bridgeDirectory,
                ".status-" + Guid.NewGuid().ToString("N") + ".tmp");
            if (BridgeUnsafeFile(path))
                throw new InvalidDataException("BRIDGE_STATUS_REPARSE");
            var status = new BridgeStatus {
                Schema = BridgeStatusSchema,
                AppId = AppId,
                Version = "0.2.0",
                Pid = System.Diagnostics.Process.GetCurrentProcess().Id,
                UtcMs = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                State = state,
                SafeMode = _wmrSafeMode,
                ManagedMods = _running.Count(x => x.Enabled),
                EventPacks = _eventPacks.Count,
#if WUB_HEADLESS_HOST
                // The optional Unity IMGUI overlay is excluded from this build.
                // Never advertise a non-existent in-game Hub to Studio.
                GuiAvailable = false,
#else
                GuiAvailable = !_debugGuiFailed,
#endif
                LastRequestId = _bridgeLastRequestId,
                LastRequestResult = _bridgeLastRequestResult
            };
            var json = JsonSerializer.Serialize(status);
            if (Encoding.UTF8.GetByteCount(json) > BridgeStatusMaxBytes)
                throw new InvalidDataException("BRIDGE_STATUS_OVERSIZED");
            try
            {
                File.WriteAllText(temporary, json, new UTF8Encoding(false));
                File.Move(temporary, path, true);
            }
            finally
            {
                if (File.Exists(temporary)) File.Delete(temporary);
            }
        }

        private void BridgeProcessCommand()
        {
            if (!_bridgeInitialized) return;
            var commandFile = Path.Combine(_bridgeDirectory, "command.json");
            if (!File.Exists(commandFile)) return;
            if (BridgeUnsafeFile(commandFile) ||
                new FileInfo(commandFile).Length > BridgeCommandMaxBytes)
            {
                // Refuse to touch unsafe input files. This is diagnostic only,
                // never a reason to run or approve a package.
                _bridgeLastRequestResult = "UNSAFE_COMMAND";
                return;
            }

            // Snapshot the command and remove it before execution. If invalid,
            // it is rejected without loading code. This bridge does not accept
            // trainer/gameplay commands or arbitrary file paths.
            var raw = File.ReadAllText(commandFile, Encoding.UTF8);
            BridgeCommand parsed;
            try
            {
                parsed = JsonSerializer.Deserialize<BridgeCommand>(raw);
            }
            catch (JsonException)
            {
                _bridgeLastRequestResult = "INVALID_JSON";
                File.Delete(commandFile);
                return;
            }
            if (parsed == null ||
                parsed.Schema != BridgeCommandSchema ||
                parsed.AppId != AppId ||
                string.IsNullOrEmpty(parsed.RequestId) ||
                parsed.RequestId.Length > 70 ||
                !parsed.RequestId.All(c => (c >= 'a' && c <= 'z') ||
                    (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-'))
            {
                _bridgeLastRequestResult = "INVALID_COMMAND";
                File.Delete(commandFile);
                return;
            }

            _bridgeLastRequestId = parsed.RequestId;
            File.Delete(commandFile);
            if (parsed.Action != "refresh_approved_mods")
            {
                _bridgeLastRequestResult = "UNSUPPORTED_ACTION";
                return;
            }
            if (_wmrSafeMode)
            {
                _bridgeLastRequestResult = "SAFE_MODE";
                return;
            }
            _bridgeLastRequestResult = "ACCEPTED_REFRESH";
            // This method re-reads the hash-pinned approval lock and refuses
            // new or changed DLL bytes without prior explicit user consent.
            RefreshApprovedMods();
            DebugLine("Studio bridge: approved mod refresh requested.");
        }

        private void BridgeTick()
        {
            var now = Environment.TickCount64;
            if (now < _bridgeNextTick) return;
            _bridgeNextTick = now + BridgeIntervalMs;
            // Retry bounded I/O every second. Studio can have status.json
            // open during our atomic replacement; a transient sharing error
            // must NOT permanently disconnect the Host.
            try
            {
                BridgeEnsureInitialized();
                try
                {
                    BridgeProcessCommand();
                }
                catch (Exception ex)
                {
                    _bridgeLastRequestResult = "COMMAND_REJECTED";
                    DebugLine("Studio bridge rejected command: " + ex.GetType().Name);
                    MelonLogger.Warning("[WMR] Studio bridge command rejected: " +
                        ex.GetType().Name);
                }
                BridgeWriteStatus("RUNNING");
                _bridgeErrors = 0;
            }
            catch (Exception ex)
            {
                if (_bridgeErrors < 20) _bridgeErrors++;
                if (_bridgeErrors == 1 || _bridgeErrors == 5 ||
                    _bridgeErrors == 20)
                    MelonLogger.Warning("[WMR] Studio bridge I/O retry " +
                        _bridgeErrors + ": " + ex.GetType().Name);
            }
        }

        private void BridgeShutdown()
        {
            if (!_bridgeInitialized) return;
            try { BridgeWriteStatus("STOPPED"); }
            catch { /* game exit must not fail because of local diagnostics */ }
        }
    }
}
