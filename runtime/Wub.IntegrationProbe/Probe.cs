using System;
using System.IO;
using System.Text;
using System.Text.Json;
using MelonLoader;
using MelonLoader.Utils;

[assembly: MelonInfo(typeof(Wub.IntegrationProbe.Probe), "WUB Integration Probe", "0.1.0", "WUB Contributors")]

namespace Wub.IntegrationProbe
{
    // One-job MelonLoader mod: proves that the genuine in-game callback loop
    // runs. No Unity types, game methods, sockets, code injection or game saves.
    public sealed class Probe : MelonMod
    {
        private const long PeriodMs = 1000;
        private const int MaxFailuresLogged = 3;
        private string? _directory;
        private long _nextTick;
        private long _ticks;
        private int _failures;

        public override void OnInitializeMelon()
        {
            MelonLogger.Msg("[WUB-PROBE] Loaded by MelonLoader; zero game actions.");
            Pulse("RUNNING");
        }

        public override void OnUpdate()
        {
            var now = Environment.TickCount64;
            if (now < _nextTick) return;
            _nextTick = now + PeriodMs;
            _ticks++;
            Pulse("RUNNING");
        }

        public override void OnDeinitializeMelon()
        {
            Pulse("STOPPED");
            MelonLogger.Msg("[WUB-PROBE] Shutdown.");
        }

        private static bool IsReparse(string path)
        {
            if (!Directory.Exists(path) && !File.Exists(path)) return false;
            return (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
        }

        private void Pulse(string state)
        {
            string? temporary = null;
            try
            {
                string? directory = _directory;
                if (directory is null)
                {
                    var userdata = MelonEnvironment.UserDataDirectory;
                    if (!Directory.Exists(userdata) || IsReparse(userdata))
                        throw new IOException("UNSAFE_USERDATA_DIRECTORY");
                    var wmr = Path.Combine(userdata, "Wmr");
                    if (IsReparse(wmr)) throw new IOException("UNSAFE_WMR_DIRECTORY");
                    Directory.CreateDirectory(wmr);
                    if (IsReparse(wmr)) throw new IOException("UNSAFE_WMR_DIRECTORY");
                    var folder = Path.Combine(wmr, "Probe");
                    if (IsReparse(folder)) throw new IOException("UNSAFE_PROBE_DIRECTORY");
                    Directory.CreateDirectory(folder);
                    if (IsReparse(folder)) throw new IOException("UNSAFE_PROBE_DIRECTORY");
                    directory = folder;
                    _directory = folder;
                }
                if (IsReparse(directory) || IsReparse(MelonEnvironment.UserDataDirectory))
                    throw new IOException("UNSAFE_PROBE_DIRECTORY");
                var path = Path.Combine(directory, "status.json");
                if (IsReparse(path)) throw new IOException("UNSAFE_PROBE_STATUS");
                var status = new
                {
                    schema = "wub.probe.status.v1",
                    game_app_id = "4170200",
                    probe_version = "0.1.0",
                    pid = System.Diagnostics.Process.GetCurrentProcess().Id,
                    utc_ms = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                    status = state,
                    update_ticks = _ticks
                };
                var payload = JsonSerializer.Serialize(status);
                if (Encoding.UTF8.GetByteCount(payload) > 1024)
                    throw new IOException("PROBE_STATUS_TOO_LARGE");
                temporary = Path.Combine(directory,
                    ".status-" + Guid.NewGuid().ToString("N") + ".tmp");
                File.WriteAllText(temporary, payload, new UTF8Encoding(false));
                File.Move(temporary, path, true);
                _failures = 0;
            }
            catch (Exception ex)
            {
                if (++_failures <= MaxFailuresLogged)
                    MelonLogger.Warning("[WUB-PROBE] Status write refused: " +
                        ex.GetType().Name);
            }
            finally
            {
                if (temporary != null)
                {
                    try { if (File.Exists(temporary)) File.Delete(temporary); }
                    catch { /* do not interrupt the game callback loop */ }
                }
            }
        }
    }
}
