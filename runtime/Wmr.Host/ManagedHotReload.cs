using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json;
using MelonLoader;
using MelonLoader.Utils;
using Wmr.SDK;

namespace Wmr.Host
{
    // WMR C# hot reload is opt-in. Unlike legacy Melon plugins, WMR mods
    // have an explicit lifecycle and can be loaded after Data Center starts.
    // ALC unload is cooperative; SDK callbacks MUST clean external references.
    public sealed partial class Loader
    {
        private sealed class ModAssemblyContext : AssemblyLoadContext
        {
            public ModAssemblyContext(string id) : base("WMR-" + id + "-" +
                Guid.NewGuid().ToString("N"), isCollectible: true) { }

            protected override Assembly Load(AssemblyName requested)
            {
                if (requested.Name == typeof(IWmrMod).Assembly.GetName().Name)
                    return typeof(IWmrMod).Assembly;
                // Shared BCL dependencies are provided by the host. Arbitrary
                // third-party dependencies and game assemblies are not yet
                // supported by the stable SDK's isolated load contract.
                if (requested.Name == "netstandard" ||
                    requested.Name == "mscorlib" ||
                    requested.Name == "System" ||
                    requested.Name.StartsWith("System.", StringComparison.Ordinal) ||
                    requested.Name.StartsWith("Microsoft.", StringComparison.Ordinal))
                    return null;
                throw new FileNotFoundException("WMR_DEPENDENCY_NOT_SUPPORTED: " +
                    requested.Name);
            }
        }

        private static string ApprovalKey(Approval a)
        {
            var caps = a.Capabilities ?? Array.Empty<string>();
            return (a.Sha256 ?? "").ToUpperInvariant() + "|" +
                string.Join(",", caps.OrderBy(x => x, StringComparer.Ordinal));
        }

        private static string ReadApprovedRoot(LockFile config)
        {
            if (config == null || config.Schema != "wmr.enabled.v1" ||
                config.GameAppId != AppId || !config.HashMatchRequired ||
                config.Enabled == null || config.Enabled.Count > MaxMods)
                throw new InvalidDataException("INVALID_APPROVAL_LOCK");
            return VerifyWorkshopRoot(config.WorkshopRoot);
        }

        private static LockFile ReadApprovedLock()
        {
            var file = Path.Combine(MelonEnvironment.UserDataDirectory,
                "Wmr", "enabled.json");
            if (!File.Exists(file) || IsReparse(file) ||
                new FileInfo(file).Length > 65536)
                throw new InvalidDataException("APPROVAL_LOCK_MISSING_OR_UNSAFE");
            return JsonSerializer.Deserialize<LockFile>(File.ReadAllText(file));
        }

        private bool TryUnloadManaged(RunningMod item)
        {
            if (item?.Mod is not IWmrHotReloadable cleanup)
                return false;
            try
            {
                cleanup.OnUnload();
            }
            catch (Exception ex)
            {
                item.Enabled = false;
                DebugLine("HOT RELOAD REFUSED: OnUnload failed for " +
                    item.Context.ModId + " (" + ex.GetType().Name + ")");
                MelonLogger.Error(ex.ToString());
                return false;  // leave the DLL loaded, request full restart
            }

            var modId = item.Context.ModId;
            _running.Remove(item);
            var alc = item.AssemblyContext;
            item.Mod = null;
            item.Context = null;
            item.AssemblyContext = null;
            alc.Unload(); // only requests cooperative unloading
            DebugLine("Unloading requested for " + modId +
                "; external event handlers may still require restart.");
            return true;
        }

        /// <summary>
        /// Called directly by the WMR in-game Hub on the Unity main thread.
        /// New DLL hashes must already be explicitly approved in enabled.json
        /// (typically by WMR Launcher). This cannot hot-load old MelonPlugins.
        /// </summary>
        private void RefreshApprovedMods()
        {
            if (_wmrSafeMode)
            {
                DebugLine("SAFE MODE: hot loading disabled until next normal start.");
                return;
            }
            LockFile config;
            string root;
            try
            {
                config = ReadApprovedLock();
                root = ReadApprovedRoot(config);
            }
            catch (Exception ex)
            {
                DebugLine("HOT RELOAD blocked: " + ex.GetType().Name);
                return;
            }

            var approvedIds = new HashSet<string>(StringComparer.Ordinal);
            foreach (var approved in config.Enabled)
            {
                if (approved == null || string.IsNullOrEmpty(approved.ModId) ||
                    !approvedIds.Add(approved.ModId))
                {
                    DebugLine("HOT RELOAD blocked: duplicate or empty mod ID.");
                    return;
                }
            }

            foreach (var approved in config.Enabled)
            {
                var old = _running.FirstOrDefault(x =>
                    x.Context?.ModId == approved.ModId);
                var existingEvent = _eventPacks.FirstOrDefault(x =>
                    x.ModId == approved.ModId);
                var kind = approved.Kind ?? "managed";
                if ((kind == "events" && old != null) ||
                    (kind != "events" && existingEvent != null))
                {
                    DebugLine("HOT RELOAD blocked: mod type changed; restart required: " +
                        approved.ModId);
                    continue;
                }

                if (kind == "managed" && old != null)
                {
                    if (old.ApprovalFingerprint == ApprovalKey(approved))
                        continue; // already loaded exact approved binary and caps
                    if (!TryUnloadManaged(old))
                    {
                        DebugLine("RESTART REQUIRED: " + approved.ModId +
                            " has no safe hot unload.");
                        continue;
                    }
                }
                try
                {
                    // Event packages validate and replace atomically without
                    // executing DLL code. New C# mods load into an isolated ALC.
                    LoadApproved(root, approved);
                    DebugLine("HOT LOAD success: " + approved.ModId +
                        " (" + kind + ")");
                }
                catch (Exception ex)
                {
                    DebugLine("HOT LOAD refused: " + approved.ModId +
                        " (" + ex.GetType().Name + ")");
                    MelonLogger.Warning("[WMR] Hot load failed for " +
                        approved.ModId + ": " + ex.GetType().Name);
                }
            }

            // Removed packages: disable only our own WMR contexts. Legacy
            // MelonLoader mods stay governed by their early load phase.
            foreach (var item in _running.ToArray())
            {
                if (!approvedIds.Contains(item.Context?.ModId))
                {
                    if (!TryUnloadManaged(item))
                        DebugLine("RESTART REQUIRED to remove: " +
                            item.Context.ModId);
                }
            }
            var removedEvents = _eventPacks.RemoveAll(x =>
                !approvedIds.Contains(x.ModId));
            if (removedEvents > 0)
                DebugLine("Unloaded " + removedEvents + " no-code event pack(s).");
        }
    }
}
