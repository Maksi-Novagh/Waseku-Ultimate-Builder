using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using MelonLoader;
using MelonLoader.Utils;
using Wmr.SDK;

[assembly: MelonInfo(typeof(Wmr.Host.Loader), "Waseku Mod Runtime", "0.1.0", "WMR Contributors")]
[assembly: MelonProcess("Data Center.exe")]

namespace Wmr.Host
{
    // WMR 0.1 is an original game-specific managed host, NOT a standalone
    // Unity native detour yet. The already validated MelonLoader boots it.
    // Mods are loaded from their Steam Workshop folder, never copied to Mods.
    public sealed partial class Loader : MelonMod
    {
        private const string AppId = "4170200";
        private const int MaxMods = 64;
        private const long MaxDllBytes = 20 * 1024 * 1024;
        private static readonly Regex DataFile = new Regex(@"^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.json$");
        private const int SlowTickMs = 16;
        private static readonly Regex ItemId = new Regex(@"^[1-9][0-9]{0,19}$");
        private static readonly Regex AssemblyFile = new Regex(@"^[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.dll$");
        private static readonly Regex ModId = new Regex(@"^[a-z][a-z0-9]*(?:[.-][a-z0-9]+){1,12}$");
        private readonly List<RunningMod> _running = new List<RunningMod>();
        private bool _initialized;
        private bool _wmrSafeMode;

        private sealed class LockFile
        {
            [JsonPropertyName("schema")] public string Schema { get; set; }
            [JsonPropertyName("game_app_id")] public string GameAppId { get; set; }
            [JsonPropertyName("workshop_root")] public string WorkshopRoot { get; set; }
            [JsonPropertyName("hash_match_required")] public bool HashMatchRequired { get; set; }
            [JsonPropertyName("enabled")] public List<Approval> Enabled { get; set; }
        }

        private sealed class Approval
        {
            [JsonPropertyName("workshop_item_id")] public string WorkshopItemId { get; set; }
            [JsonPropertyName("mod_id")] public string ModId { get; set; }
            [JsonPropertyName("version")] public string Version { get; set; }
            [JsonPropertyName("kind")] public string Kind { get; set; }
            [JsonPropertyName("entry_data")] public string EntryData { get; set; }
            [JsonPropertyName("entry_assembly")] public string Dll { get; set; }
            [JsonPropertyName("entry_type")] public string EntryType { get; set; }
            [JsonPropertyName("sha256")] public string Sha256 { get; set; }
            [JsonPropertyName("capabilities")] public string[] Capabilities { get; set; }
        }

        private sealed class PackageManifest
        {
            [JsonPropertyName("schema")] public string Schema { get; set; }
            [JsonPropertyName("id")] public string Id { get; set; }
            [JsonPropertyName("version")] public string Version { get; set; }
            [JsonPropertyName("entry_data")] public string EntryData { get; set; }
            [JsonPropertyName("runtime_api")] public int RuntimeApi { get; set; }
            [JsonPropertyName("entry_assembly")] public string Dll { get; set; }
            [JsonPropertyName("entry_type")] public string EntryType { get; set; }
            [JsonPropertyName("capabilities")] public string[] Capabilities { get; set; }
        }

        private sealed class Context : IWmrContext
        {
            private readonly HashSet<string> _allowed;
            private readonly Action<string> _trace;
            public string ModId { get; private set; }

            public Context(string id, IEnumerable<string> allowed, Action<string> trace)
            {
                ModId = id;
                _allowed = new HashSet<string>(allowed, StringComparer.Ordinal);
                _trace = trace;
            }
            public bool HasCapability(string capability) { return _allowed.Contains(capability); }
            public void Log(string message)
            {
                if (!HasCapability(WmrCapabilities.Logging)) return;
                var text = (message ?? "").Replace('\r', ' ').Replace('\n', ' ');
                if (text.Length > 400) text = text.Substring(0, 400);
                MelonLogger.Msg("[WMR:" + ModId + "] " + text);
                _trace?.Invoke("LOG " + ModId + ": " + text);
            }
            public void Debug(string label, object value)
            {
                if (!HasCapability(WmrCapabilities.Logging)) return;
                var text = ((label ?? "") + " = " + (value?.ToString() ?? "(null)"))
                    .Replace('\r', ' ').Replace('\n', ' ');
                if (text.Length > 180) text = text.Substring(0, 180);
                _trace?.Invoke("DEBUG " + ModId + ": " + text);
            }
        }

        private sealed class RunningMod
        {
            public IWmrMod Mod { get; set; }
            public Context Context { get; set; }
            public ModAssemblyContext AssemblyContext { get; set; }
            public string ApprovedSha256 { get; set; }
            public string ApprovalFingerprint { get; set; }
            public bool Enabled { get; set; } = true;
            public int SlowTicks { get; set; }
        }

        public override void OnInitializeMelon()
        {
            if (_initialized) return;
            _initialized = true;
            var safeModeFile = Path.Combine(MelonEnvironment.UserDataDirectory,
                "Wmr", "safe-mode.flag");
            if (File.Exists(safeModeFile))
            {
                _wmrSafeMode = true;
                DebugLine("SAFE MODE: WMR managed mods/events disabled.");
                MelonLogger.Warning("[WMR] Safe mode enabled for WMR packages. " +
                    "Legacy Melon plugins may still load at bootstrap.");
                return;
            }
            var config = Path.Combine(MelonEnvironment.UserDataDirectory,
                "Wmr", "enabled.json");
            if (!File.Exists(config))
            {
                DebugLine("WMR host started. No mods approved.");
                MelonLogger.Msg("[WMR] Host ready; no approved mods. No Workshop DLL was executed.");
                return;
            }
            try
            {
                if (IsReparse(config) || new FileInfo(config).Length > 65536)
                    throw new InvalidDataException("UNSAFE_APPROVAL_FILE");
                var settings = JsonSerializer.Deserialize<LockFile>(
                    File.ReadAllText(config));
                if (settings == null || settings.Schema != "wmr.enabled.v1"
                    || settings.GameAppId != AppId || !settings.HashMatchRequired
                    || settings.Enabled == null || settings.Enabled.Count > MaxMods)
                    throw new InvalidDataException("INVALID_APPROVAL_LOCK");
                var root = VerifyWorkshopRoot(settings.WorkshopRoot);
                var seen = new HashSet<string>(StringComparer.Ordinal);
                foreach (var approved in settings.Enabled)
                {
                    if (approved == null || approved.ModId == null || !seen.Add(approved.ModId))
                    {
                        MelonLogger.Warning("[WMR] Invalid/duplicate mod approval skipped.");
                        continue;
                    }
                    try { LoadApproved(root, approved); }
                    catch (Exception ex)
                    {
                        MelonLogger.Warning("[WMR] Mod " + approved.ModId +
                            " not loaded: " + ex.GetType().Name);
                        DebugLine("ERROR " + approved.ModId + ": " + ex.GetType().Name);
                    }
                }
                MelonLogger.Msg("[WMR] " + (_running.Count + _eventPacks.Count) +
                    " approved WMR mod(s) loaded from Steam Workshop folders.");
                DebugLine("Loaded managed=" + _running.Count + ", events=" + _eventPacks.Count);
            }
            catch (Exception ex)
            {
                MelonLogger.Error("[WMR] No mods loaded; approval rejected: " + ex.GetType().Name);
            }
        }

        private static bool IsReparse(string path)
        {
            return (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
        }

        private static string VerifyWorkshopRoot(string input)
        {
            if (string.IsNullOrWhiteSpace(input)) throw new InvalidDataException("MISSING_WORKSHOP_ROOT");
            var root = Path.GetFullPath(input);
            var expectedDev = Path.GetFullPath(Path.Combine(
                MelonEnvironment.UserDataDirectory, "Wmr", "DevMods"));
            if (root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
                    .Equals(expectedDev.TrimEnd(Path.DirectorySeparatorChar,
                        Path.AltDirectorySeparatorChar), StringComparison.OrdinalIgnoreCase))
            {
                var checkDev = new DirectoryInfo(root);
                for (int i = 0; i < 4; i++)
                {
                    if (checkDev == null || !checkDev.Exists || IsReparse(checkDev.FullName))
                        throw new InvalidDataException("UNSAFE_LOCAL_DEV_PACKAGE_ROOT");
                    checkDev = checkDev.Parent;
                }
                return root;
            }
            var directory = new DirectoryInfo(root);
            var requiredSegments = new string[] { AppId, "content", "workshop", "steamapps" };
            for (int i = 0; i < requiredSegments.Length; i++)
            {
                if (directory == null || !directory.Exists || IsReparse(directory.FullName))
                    throw new InvalidDataException("UNSAFE_WORKSHOP_ROOT");
                if (!directory.Name.Equals(requiredSegments[i], StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("WRONG_WORKSHOP_APP");
                directory = directory.Parent;
            }
            return root;
        }

        private static bool IsAllowedCapability(string value)
        {
            return value == WmrCapabilities.Logging
                || value == WmrCapabilities.SceneEvents
                || value == WmrCapabilities.UpdateEvents;
        }

        private void LoadApproved(string root, Approval approved)
        {
            var kind = approved.Kind ?? "managed";
            if (string.IsNullOrEmpty(approved.WorkshopItemId) ||
                !ItemId.IsMatch(approved.WorkshopItemId) ||
                string.IsNullOrEmpty(approved.ModId) || !ModId.IsMatch(approved.ModId) ||
                (kind != "managed" && kind != "events") ||
                (kind == "managed" && (string.IsNullOrEmpty(approved.Dll)
                   || !AssemblyFile.IsMatch(approved.Dll) || string.IsNullOrEmpty(approved.EntryType))) ||
                (kind == "events" && (string.IsNullOrEmpty(approved.EntryData)
                   || !DataFile.IsMatch(approved.EntryData))) ||
                string.IsNullOrEmpty(approved.Sha256) || approved.Sha256.Length != 64 ||
                !approved.Sha256.All(Uri.IsHexDigit) ||
                approved.Capabilities == null || approved.Capabilities.Length > 3 ||
                approved.Capabilities.Distinct().Count() != approved.Capabilities.Length ||
                !approved.Capabilities.All(IsAllowedCapability))
                throw new InvalidDataException("INVALID_APPROVED_MOD");
            var folder = Path.Combine(root, approved.WorkshopItemId);
            if (!Directory.Exists(folder) || IsReparse(folder))
                throw new InvalidDataException("UNSAFE_MOD_DIRECTORY");
            var manifestPath = Path.Combine(folder, "wmr.mod.json");
            if (!File.Exists(manifestPath) || IsReparse(manifestPath)
                || new FileInfo(manifestPath).Length > 16384)
                throw new InvalidDataException("UNSAFE_MOD_MANIFEST");
            var manifest = JsonSerializer.Deserialize<PackageManifest>(
                File.ReadAllText(manifestPath));
            if (manifest == null ||
                manifest.Schema != (kind == "events" ? "wmr.events.v1" : "wmr.mod.v1") ||
                manifest.RuntimeApi != 1 || manifest.Id != approved.ModId ||
                manifest.Version != approved.Version ||
                (kind == "managed" && (manifest.Dll != approved.Dll || manifest.EntryType != approved.EntryType)) ||
                (kind == "events" && manifest.EntryData != approved.EntryData) ||
                manifest.Capabilities == null ||
                manifest.Capabilities.OrderBy(x => x).SequenceEqual(
                    approved.Capabilities.OrderBy(x => x)) == false)
                throw new InvalidDataException("MOD_MANIFEST_CHANGED_SINCE_APPROVAL");

            if (kind == "events")
            {
                LoadEventPackage(approved, folder);
                return;
            }

            var dll = Path.Combine(folder, approved.Dll);
            if (!File.Exists(dll) || IsReparse(dll) ||
                new FileInfo(dll).Length == 0 || new FileInfo(dll).Length > MaxDllBytes)
                throw new InvalidDataException("UNSAFE_MOD_DLL");
            // Verify and load THE SAME bytes to avoid a Steam update
            // swapping a DLL between the SHA check and execution.
            var bytes = File.ReadAllBytes(dll);
            if (bytes.LongLength == 0 || bytes.LongLength > MaxDllBytes)
                throw new InvalidDataException("UNSAFE_MOD_DLL_SIZE");
            var digest = Convert.ToHexString(SHA256.HashData(bytes));
            if (!digest.Equals(approved.Sha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("MOD_UPDATED_REAPPROVAL_REQUIRED");

            // In-process .NET mods are full-trust; API capability labels
            // are NOT an operating-system security sandbox.
            // This executes ONLY after explicit hash-bound user approval.
            // Collectible assembly context is required for WMR C# hot reload.
            // Legacy MelonMods/Plugins are *never* loaded through this path.
            var loadContext = new ModAssemblyContext(approved.ModId);
            try
            {
                using var image = new MemoryStream(bytes, writable: false);
                var assembly = loadContext.LoadFromStream(image);
                var type = assembly.GetType(approved.EntryType, throwOnError: true);
                if (!typeof(IWmrMod).IsAssignableFrom(type) || type.IsAbstract)
                    throw new InvalidDataException("MOD_DOES_NOT_IMPLEMENT_SDK");
                var mod = (IWmrMod)Activator.CreateInstance(type);
                var context = new Context(approved.ModId, approved.Capabilities, DebugLine);
                mod.OnLoad(context);
                _running.Add(new RunningMod {
                    Mod = mod, Context = context, AssemblyContext = loadContext,
                    ApprovedSha256 = approved.Sha256.ToUpperInvariant(),
                    ApprovalFingerprint = ApprovalKey(approved)
                });
            }
            catch
            {
                loadContext.Unload();
                throw;
            }
            MelonLogger.Msg("[WMR] Loaded approved Workshop mod: " + approved.ModId);
            DebugLine("Loaded C# mod: " + approved.ModId);
        }

        public override void OnSceneWasLoaded(int buildIndex, string sceneName)
        {
            RunEventScene(sceneName ?? "");
            foreach (var item in _running)
            {
                if (!item.Enabled || !item.Context.HasCapability(WmrCapabilities.SceneEvents)) continue;
                try { item.Mod.OnSceneLoaded(sceneName ?? ""); }
                catch (Exception ex) { Disable(item, ex.GetType().Name + ": " + ex.Message); MelonLogger.Error(ex.ToString()); }
            }
        }

        public override void OnUpdate()
        {
            BridgeTick(); // bounded 1 Hz Studio connection on Unity main thread
            RunEventUpdate();
            foreach (var item in _running)
            {
                if (!item.Enabled || !item.Context.HasCapability(WmrCapabilities.UpdateEvents)) continue;
                try
                {
                    var watch = System.Diagnostics.Stopwatch.StartNew();
                    item.Mod.OnUpdate();
                    watch.Stop();
                    if (watch.ElapsedMilliseconds > SlowTickMs && ++item.SlowTicks >= 3)
                        Disable(item, "REPEATED_SLOW_UPDATE");
                }
                catch (Exception ex) { Disable(item, ex.GetType().Name + ": " + ex.Message); MelonLogger.Error(ex.ToString()); }
            }
        }

        public override void OnDeinitializeMelon()
        {
            BridgeShutdown();
            // The game is quitting. Hot-reloadable mods must release their resources.
            foreach (var item in _running.ToArray())
                if (item.Mod is Wmr.SDK.IWmrHotReloadable)
                    TryUnloadManaged(item);
        }

        private void Disable(RunningMod item, string reason)
        {
            item.Enabled = false;
            var clean = (reason ?? "UNKNOWN").Replace('\r', ' ').Replace('\n', ' ');
            if (clean.Length > 240) clean = clean.Substring(0, 240);
            MelonLogger.Warning("[WMR] Mod " + item.Context.ModId +
                " disabled for this session: " + clean);
            DebugLine("DISABLED " + item.Context.ModId + ": " + clean);
        }
    }
}
