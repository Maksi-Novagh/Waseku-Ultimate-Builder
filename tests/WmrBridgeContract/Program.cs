using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Text;
using MelonLoader.Utils;

// Inert, build-local substitutes. No real MelonLoader assembly is loaded.
namespace MelonLoader
{
    internal static class MelonLogger
    {
        public static void Warning(string message) { }
    }
}

namespace MelonLoader.Utils
{
    internal static class MelonEnvironment
    {
        public static string UserDataDirectory { get; set; }
    }
}

namespace Wmr.Host
{
    // This partial type compiles and exercises the exact production
    // StudioBridge.cs, substituting only its game/loader dependencies.
    public sealed partial class Loader
    {
        private const string AppId = "4170200";
        private bool _wmrSafeMode;
        private readonly List<RunningModStub> _running = new();
        private readonly List<int> _eventPacks = new();
        private int _approvedRefreshCalls;

        private sealed class RunningModStub
        {
            public bool Enabled { get; set; } = true;
        }

        private void DebugLine(string message) { }
        private void RefreshApprovedMods() { ++_approvedRefreshCalls; }

        private static bool IsReparse(string path) =>
            (File.Exists(path) || Directory.Exists(path)) &&
            (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;

        private void ForceBridgeTick()
        {
            // The production bridge polls once per second; advance the
            // synthetic test deterministically without any sleeping/timers.
            _bridgeNextTick = 0;
            BridgeTick();
        }

        private static void Require(bool ok, string description)
        {
            if (!ok) throw new Exception("CONTRACT_FAIL: " + description);
        }

        private static JsonElement ReadStatus(string path)
        {
            using var json = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            return json.RootElement.Clone();
        }

        private static string String(JsonElement doc, string key) =>
            doc.GetProperty(key).GetString() ?? "";

        private static void WriteCommand(string file, string requestId, string action)
        {
            var command = new
            {
                schema = "wmr.bridge.command.v1",
                game_app_id = "4170200",
                request_id = requestId,
                action
            };
            File.WriteAllText(file, JsonSerializer.Serialize(command), Encoding.UTF8);
        }

        internal static void RunContract()
        {
            var root = Path.Combine(Path.GetTempPath(),
                "WUB-Bridge-Contract-" + Guid.NewGuid().ToString("N"));
            var originalUserData = MelonEnvironment.UserDataDirectory;
            try
            {
                var userData = Path.Combine(root, "UserData");
                Directory.CreateDirectory(Path.Combine(userData, "Wmr"));
                MelonEnvironment.UserDataDirectory = userData;
                var bridge = new Loader();
                var statusFile = Path.Combine(userData, "Wmr", "Bridge", "status.json");
                var commandFile = Path.Combine(userData, "Wmr", "Bridge", "command.json");

                // 1. Initial callback and schema, all inside the disposable
                // user-data fixture; no Data Center files can be reached.
                bridge.ForceBridgeTick();
                Require(File.Exists(statusFile), "status heartbeat missing");
                var status = ReadStatus(statusFile);
                Require(String(status, "schema") == "wmr.bridge.status.v1", "status schema");
                Require(String(status, "game_app_id") == "4170200", "Steam AppID");
                Require(String(status, "status") == "RUNNING", "initial state");
                Require(!status.GetProperty("hub_gui_ok").GetBoolean(),
                    "headless Host falsely reported a Unity GUI");
                Require(status.GetProperty("managed_mods").GetInt32() == 0,
                    "invented approved mods");
                Require(status.GetProperty("pid").GetInt32() == Environment.ProcessId,
                    "incorrect process ID");
                Require(status.GetProperty("utc_ms").GetInt64() > 0,
                    "missing heartbeat timestamp");

                // 2. Invalid JSON is consumed, never interpreted as an action.
                File.WriteAllText(commandFile, "{invalid-json", Encoding.UTF8);
                bridge.ForceBridgeTick();
                status = ReadStatus(statusFile);
                Require(String(status, "last_request_result") == "INVALID_JSON",
                    "malformed JSON was not rejected");
                Require(!File.Exists(commandFile), "malformed command left queued");
                Require(bridge._approvedRefreshCalls == 0, "invalid JSON caused code refresh");

                // 3. Invalid request ID cannot pass the production allowlist.
                WriteCommand(commandFile, "../test", "refresh_approved_mods");
                bridge.ForceBridgeTick();
                status = ReadStatus(statusFile);
                Require(String(status, "last_request_result") == "INVALID_COMMAND",
                    "invalid command ID was accepted");
                Require(!File.Exists(commandFile), "invalid command was not consumed");
                Require(bridge._approvedRefreshCalls == 0, "invalid ID caused code refresh");

                // 4. Gameplay and arbitrary commands are unsupported.
                WriteCommand(commandFile, "wub-test-unsafe", "teleport_player");
                bridge.ForceBridgeTick();
                status = ReadStatus(statusFile);
                Require(String(status, "last_request_result") == "UNSUPPORTED_ACTION",
                    "unsupported gameplay action was accepted");
                Require(bridge._approvedRefreshCalls == 0,
                    "unsupported action caused code refresh");

                // 5. Safe mode rejects an otherwise well-formed mod refresh.
                bridge._wmrSafeMode = true;
                WriteCommand(commandFile, "wub-test-safe", "refresh_approved_mods");
                bridge.ForceBridgeTick();
                status = ReadStatus(statusFile);
                Require(status.GetProperty("safe_mode").GetBoolean(),
                    "safe mode not reflected in heartbeat");
                Require(String(status, "last_request_result") == "SAFE_MODE",
                    "safe mode accepted a refresh");
                Require(bridge._approvedRefreshCalls == 0, "safe mode loaded code");

                // 6. Authorized refresh request crosses the protocol exactly
                // once. The stub only increments a counter; it runs no DLL.
                bridge._wmrSafeMode = false;
                WriteCommand(commandFile, "wub-test-approved", "refresh_approved_mods");
                bridge.ForceBridgeTick();
                status = ReadStatus(statusFile);
                Require(String(status, "last_request_result") == "ACCEPTED_REFRESH",
                    "approved refresh was not acknowledged");
                Require(String(status, "last_request_id") == "wub-test-approved",
                    "request correlation ID missing");
                Require(bridge._approvedRefreshCalls == 1, "refresh count not one");
                Require(!File.Exists(commandFile), "accepted refresh left queued");
                bridge.ForceBridgeTick();
                Require(bridge._approvedRefreshCalls == 1,
                    "refresh replayed without a new command");

                // 7. A graceful end sends STOPPED rather than a false
                // connected heartbeat. This is still NOT a real game process.
                bridge.BridgeShutdown();
                status = ReadStatus(statusFile);
                Require(String(status, "status") == "STOPPED",
                    "shutdown did not record STOPPED");

                // 8. Missing Wmr parent stays fail-closed and does not create
                // game/user paths on its own.
                MelonEnvironment.UserDataDirectory = Path.Combine(root, "NoWmr");
                Directory.CreateDirectory(MelonEnvironment.UserDataDirectory);
                var other = new Loader();
                other.ForceBridgeTick();
                Require(!Directory.Exists(Path.Combine(
                    MelonEnvironment.UserDataDirectory, "Wmr", "Bridge")),
                    "bridge created an unapproved parent folder");
                Console.WriteLine("[PASS] 8 WMR Studio bridge contract scenarios, production StudioBridge.cs");
                Console.WriteLine("[SAFE] Test stubs only; no real MelonLoader, game, mods or proxy DLL loaded.");
            }
            finally
            {
                MelonEnvironment.UserDataDirectory = originalUserData;
                if (Directory.Exists(root)) Directory.Delete(root, true);
            }
        }
    }
}

internal static class Program
{
    private static int Main()
    {
        try
        {
            Wmr.Host.Loader.RunContract();
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("[FAIL] WMR bridge contract: " + ex);
            return 1;
        }
    }
}
