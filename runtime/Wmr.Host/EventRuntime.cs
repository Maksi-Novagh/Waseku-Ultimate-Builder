using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using MelonLoader;

namespace Wmr.Host
{
    // Data-only event format: no assembly loading, scripting, reflection,
    // dynamic invocation or arbitrary actions. Fixed logging callbacks only.
    public sealed partial class Loader
    {
        private const int MaxEventJsonBytes = 32768;
        private const int MaxEventMessages = 8;
        private const int MaxMessageChars = 180;
        private readonly List<RunningEventPack> _eventPacks = new();

        private sealed class EventFile
        {
            [JsonPropertyName("schema")] public string Schema { get; set; }
            [JsonPropertyName("on_load")] public string[] OnLoad { get; set; }
            [JsonPropertyName("on_scene_loaded")] public string[] OnSceneLoaded { get; set; }
            [JsonPropertyName("on_interval")] public string[] OnInterval { get; set; }
            [JsonPropertyName("interval_seconds")] public int IntervalSeconds { get; set; }
        }

        private sealed class RunningEventPack
        {
            public string ModId { get; set; }
            public EventFile File { get; set; }
            public long NextRunTick { get; set; }
            public string ApprovalFingerprint { get; set; }
        }

        private static void CheckMessages(string[] messages, bool allowsScene)
        {
            if (messages == null || messages.Length > MaxEventMessages)
                throw new InvalidDataException("INVALID_EVENT_MESSAGE_LIST");
            foreach (var text in messages)
            {
                if (text == null || text.Length == 0 || text.Length > MaxMessageChars ||
                    text.Any(char.IsControl))
                    throw new InvalidDataException("INVALID_EVENT_MESSAGE");
                var stripped = allowsScene ? text.Replace("{scene}", "") : text;
                if (stripped.Contains('{') || stripped.Contains('}'))
                    throw new InvalidDataException("INVALID_EVENT_PLACEHOLDER");
            }
        }

        private static EventFile ParseEvents(byte[] bytes)
        {
            using var doc = JsonDocument.Parse(bytes);
            if (doc.RootElement.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("EVENT_FILE_NOT_OBJECT");
            var validKeys = new HashSet<string>(StringComparer.Ordinal)
            {
                "schema", "on_load", "on_scene_loaded", "on_interval", "interval_seconds"
            };
            var supplied = doc.RootElement.EnumerateObject().Select(x => x.Name).ToArray();
            if (supplied.Length != validKeys.Count || supplied.Distinct().Count() != validKeys.Count ||
                !supplied.All(validKeys.Contains))
                throw new InvalidDataException("INVALID_EVENT_FILE_KEYS");
            var parsed = JsonSerializer.Deserialize<EventFile>(bytes);
            if (parsed == null || parsed.Schema != "wmr.events.v1" ||
                parsed.IntervalSeconds < 10 || parsed.IntervalSeconds > 3600)
                throw new InvalidDataException("INVALID_EVENT_FILE");
            CheckMessages(parsed.OnLoad, false);
            CheckMessages(parsed.OnSceneLoaded, true);
            CheckMessages(parsed.OnInterval, false);
            return parsed;
        }

        private void LoadEventPackage(Approval approved, string folder)
        {
            var path = Path.Combine(folder, approved.EntryData);
            if (!File.Exists(path) || IsReparse(path) ||
                new FileInfo(path).Length == 0 ||
                new FileInfo(path).Length > MaxEventJsonBytes)
                throw new InvalidDataException("EVENT_FILE_MISSING_OR_UNSAFE");
            var bytes = File.ReadAllBytes(path);
            if (bytes.Length == 0 || bytes.Length > MaxEventJsonBytes ||
                !Convert.ToHexString(SHA256.HashData(bytes)).Equals(
                    approved.Sha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("EVENT_PACK_HASH_CHANGED_REAPPROVAL_REQUIRED");
            var data = ParseEvents(bytes);
            bool LogGranted = approved.Capabilities.Contains("logging");
            if ((data.OnLoad.Length > 0 || data.OnSceneLoaded.Length > 0 ||
                 data.OnInterval.Length > 0) && !LogGranted)
                throw new InvalidDataException("EVENT_LOGGING_CAPABILITY_REQUIRED");
            if (data.OnSceneLoaded.Length > 0 && !approved.Capabilities.Contains("events.scene"))
                throw new InvalidDataException("EVENT_SCENE_CAPABILITY_REQUIRED");
            if (data.OnInterval.Length > 0 && !approved.Capabilities.Contains("events.update"))
                throw new InvalidDataException("EVENT_INTERVAL_CAPABILITY_REQUIRED");
            var existing = _eventPacks.FindIndex(x => x.ModId == approved.ModId);
            if (existing >= 0 &&
                _eventPacks[existing].ApprovalFingerprint == ApprovalKey(approved))
                return; // identical approved payload and capabilities

            var entry = new RunningEventPack {
                ModId = approved.ModId,
                File = data,
                NextRunTick = Environment.TickCount64 + data.IntervalSeconds * 1000L,
                ApprovalFingerprint = ApprovalKey(approved)
            };
            // Entire new JSON was validated before changing the old pack.
            if (existing >= 0)
                _eventPacks[existing] = entry;
            else
                _eventPacks.Add(entry);
            DebugLine((existing >= 0 ? "HOT RELOADED" : "Loaded") +
                " no-code event mod: " + approved.ModId);
            foreach (var message in data.OnLoad)
                EventLog(approved.ModId, message);
        }

        private void EventLog(string modId, string message)
        {
            var clean = (message ?? "").Replace('\r', ' ').Replace('\n', ' ');
            if (clean.Length > 300) clean = clean.Substring(0, 300);
            MelonLogger.Msg("[WMR-EVENT:" + modId + "] " + clean);
            DebugLine("EVENT " + modId + ": " + clean);
        }

        private void RunEventScene(string scene)
        {
            var safeScene = (scene ?? "").Replace('\r', ' ').Replace('\n', ' ');
            if (safeScene.Length > 80) safeScene = safeScene.Substring(0, 80);
            foreach (var entry in _eventPacks)
                foreach (var message in entry.File.OnSceneLoaded)
                    EventLog(entry.ModId, message.Replace("{scene}", safeScene));
        }

        private void RunEventUpdate()
        {
            var tick = Environment.TickCount64;
            foreach (var entry in _eventPacks)
            {
                if (tick < entry.NextRunTick) continue;
                entry.NextRunTick = tick + entry.File.IntervalSeconds * 1000L;
                foreach (var message in entry.File.OnInterval)
                    EventLog(entry.ModId, message);
            }
        }
    }
}
