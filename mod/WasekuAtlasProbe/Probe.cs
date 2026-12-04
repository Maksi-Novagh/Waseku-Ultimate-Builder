using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using MelonLoader;
using MelonLoader.Utils;
using UnityEngine;
using UnityEngine.SceneManagement;
using Il2CppInterop.Runtime;

[assembly: MelonInfo(typeof(WasekuAtlasProbe.Probe), "Waseku Atlas Probe", "0.1.0", "Waseku Builder")]
[assembly: MelonProcess("Data Center.exe")]

namespace WasekuAtlasProbe
{
    // One-shot, scene-read-only inspection. No instantiation, save modification,
    // transforms, wires, placement APIs, Harmony hooks or patching.
    public sealed class Probe : MelonMod
    {
        private const int MaxObjects = 6500;
        private const int MaxCandidates = 400;
        private const int MaxComponents = 12;
        private const int MaxDepth = 28;
        private const int BatchSize = 70;
        private const int MaxFieldLength = 180;
        private const int MaxCaptures = 5;
        private const string Marker = "WASEKU_ATLAS_PROBE_V1";
        private static readonly string[] Keywords =
        {
            "rack", "server", "mount", "slot", "pad", "placement", "dmz",
            "switch", "data center", "datacenter", "floor", "network",
            "storage", "cable", "patchpanel", "node", "cabinet"
        };

        private readonly Queue<Node> _pending = new();
        private readonly List<Candidate> _candidates = new();
        private readonly Dictionary<string, int> _typeCounts = new(StringComparer.Ordinal);
        private string _outputDir = "";
        private string _trigger = "";
        private string _scanReason = "manual_request";
        private bool _scanning;
        private int _frames;
        private int _seen;
        private int _skipped;
        private int _captures;
        private int _sceneCount;

        private sealed class Node
        {
            public Transform Transform { get; set; }
            public string Path { get; set; }
            public string Scene { get; set; }
            public int Depth { get; set; }

            public Node(Transform transform, string path, string scene, int depth)
            {
                Transform = transform;
                Path = path;
                Scene = scene;
                Depth = depth;
            }
        }

        private sealed class Candidate
        {
            public string scene { get; set; } = "";
            public string path { get; set; } = "";
            public string name { get; set; } = "";
            public int unity_instance_id { get; set; }
            public float x { get; set; }
            public float y { get; set; }
            public float z { get; set; }
            public string[] native_components { get; set; } = Array.Empty<string>();
            public string reason { get; set; } = "";
        }

        public override void OnInitializeMelon()
        {
            _outputDir = Path.Combine(MelonEnvironment.UserDataDirectory, "WasekuAtlasProbe");
            _trigger = Path.Combine(_outputDir, "scan.request");
            try
            {
                Directory.CreateDirectory(_outputDir);
                MelonLogger.Msg("[WASEKU] AtlasProbe 0.1 ready. Open a game save; run probe_session.py request from PowerShell.");
            }
            catch (Exception ex)
            {
                MelonLogger.Error("[WASEKU] Cannot initialize local output: " + ex.GetType().Name);
            }
        }

        public override void OnSceneWasLoaded(int buildIndex, string sceneName)
        {
            MelonLogger.Msg("[WASEKU] Scene loaded. index=" + buildIndex);
        }

        public override void OnUpdate()
        {
            try
            {
                if (_scanning)
                {
                    ScanBatch();
                    return;
                }
                if (++_frames % 45 != 0 || _captures >= MaxCaptures || !File.Exists(_trigger))
                    return;

                // Only user-issued request files cause a scan. Remove before scanning:
                // a crash never silently initiates another inspection on next startup.
                File.Delete(_trigger);
                BeginScan();
            }
            catch (Exception ex)
            {
                _scanning = false;
                _pending.Clear();
                MelonLogger.Error("[WASEKU] Probe error: " + ex.GetType().Name + ": " + Safe(ex.Message));
            }
        }

        private void BeginScan()
        {
            _pending.Clear();
            _candidates.Clear();
            _typeCounts.Clear();
            _seen = 0;
            _skipped = 0;
            _sceneCount = 0;
            _scanReason = "manual_request";

            // Each loaded scene is consulted; additive scenes are not skipped.
            for (var index = 0; index < SceneManager.sceneCount; index++)
            {
                try
                {
                    var scene = SceneManager.GetSceneAt(index);
                    if (!scene.isLoaded)
                        continue;
                    _sceneCount++;
                    var sceneName = Safe(scene.name);
                    var roots = scene.GetRootGameObjects();
                    if (roots == null)
                        continue;
                    foreach (var root in roots)
                    {
                        if (root == null)
                            continue;
                        var name = Safe(root.name);
                        var tr = root.transform;
                        if (tr != null)
                            _pending.Enqueue(new Node(tr, name, sceneName, 0));
                    }
                }
                catch (Exception ex)
                {
                    _skipped++;
                    MelonLogger.Warning("[WASEKU] Scene lookup skipped: " + ex.GetType().Name);
                }
            }

            _scanning = true;
            MelonLogger.Msg("[WASEKU] Scan started: " + _sceneCount + " loaded scenes, " +
                            _pending.Count + " roots");
            if (_pending.Count == 0)
                FinishScan();
        }

        private void ScanBatch()
        {
            int budget = BatchSize;
            while (budget-- > 0 && _pending.Count > 0 && _seen < MaxObjects)
            {
                var node = _pending.Dequeue();
                try
                {
                    var tr = node.Transform;
                    if (tr == null)
                        continue;
                    var obj = tr.gameObject;
                    if (obj == null)
                        continue;
                    _seen++;
                    var name = Safe(obj.name);
                    var path = Safe(node.Path);
                    // Match this object directly: matching an ancestor named
                    // "Floor" would otherwise fill the 400-row cap with scenery.
                    var candidateByName = LooksRelevant(name);
                    string[] componentTypes = Array.Empty<string>();
                    // Only inspect component names for likely objects; a few hundred
                    // native enumerations are much safer than introspecting all objects.
                    if (candidateByName || _seen <= 1000)
                    {
                        componentTypes = GetNativeComponentNames(obj);
                    }
                    var matchedByType = componentTypes.Any(LooksRelevant);
                    if ((candidateByName || matchedByType) && _candidates.Count < MaxCandidates)
                    {
                        var world = tr.position;
                        _candidates.Add(new Candidate
                        {
                            scene = node.Scene,
                            path = path,
                            name = name,
                            unity_instance_id = obj.GetInstanceID(),
                            x = Finite(world.x),
                            y = Finite(world.y),
                            z = Finite(world.z),
                            native_components = componentTypes,
                            reason = candidateByName ? "name_or_path" : "native_component"
                        });
                    }

                    if (node.Depth >= MaxDepth)
                        continue;
                    var count = Math.Min(tr.childCount, 200);
                    for (int child = 0; child < count && _pending.Count < MaxObjects * 2; child++)
                    {
                        var next = tr.GetChild(child);
                        if (next != null)
                            _pending.Enqueue(new Node(next,
                                Safe(path + "/" + Safe(next.name)), node.Scene, node.Depth + 1));
                    }
                }
                catch (Exception)
                {
                    _skipped++;
                }
            }
            if (_pending.Count == 0 || _seen >= MaxObjects)
                FinishScan();
        }

        private static string[] GetNativeComponentNames(GameObject obj)
        {
            var names = new List<string>(MaxComponents);
            try
            {
                var components = obj.GetComponents<Component>();
                if (components == null)
                    return names.ToArray();
                var count = Math.Min(components.Length, MaxComponents);
                for (int i = 0; i < count; i++)
                {
                    var component = components[i];
                    if (component == null)
                        continue;
                    try
                    {
                        // Use the pinned interop helper instead of reaching
                        // through the generated Component base hierarchy.
                        var pointer = IL2CPP.Il2CppObjectBaseToPtr(component);
                        if (pointer == IntPtr.Zero)
                            continue;
                        var klass = IL2CPP.il2cpp_object_get_class(pointer);
                        if (klass == IntPtr.Zero)
                            continue;
                        var name = IL2CPP.il2cpp_class_get_name_(klass) ?? "";
                        var ns = IL2CPP.il2cpp_class_get_namespace_(klass) ?? "";
                        var qualified = Safe(string.IsNullOrEmpty(ns) ? name : ns + "." + name);
                        names.Add(qualified);
                    }
                    catch (Exception)
                    {
                        // Faulty component shouldn't stop the remaining scan.
                    }
                }
            }
            catch (Exception)
            {
                // Some Unity builds omit a generic GetComponents<T> wrapper.
            }
            return names.ToArray();
        }

        private static bool LooksRelevant(string value)
        {
            return Keywords.Any(keyword => value.IndexOf(keyword, StringComparison.OrdinalIgnoreCase) >= 0);
        }

        private static float Finite(float value)
        {
            return float.IsNaN(value) || float.IsInfinity(value) ? 0f : value;
        }

        private static string Safe(string value)
        {
            if (string.IsNullOrEmpty(value))
                return "";
            var buf = value.Replace('\r', ' ').Replace('\n', ' ').Replace('\t', ' ');
            return buf.Length <= MaxFieldLength ? buf : buf.Substring(0, MaxFieldLength);
        }

        private void FinishScan()
        {
            _scanning = false;
            _pending.Clear();
            _captures++;
            try
            {
                Directory.CreateDirectory(_outputDir);
                // Latest bounded capture only. Never write Unity/game save paths.
                var output = Path.Combine(_outputDir, "capture.jsonl");
                var tmp = output + ".tmp";
                using (var stream = new StreamWriter(tmp, false))
                {
                    foreach (var row in _candidates)
                        stream.WriteLine(JsonSerializer.Serialize(row));
                }
                File.Move(tmp, output, true);

                var summary = new
                {
                    format = Marker,
                    version = 1,
                    sequence = _captures,
                    scan_reason = _scanReason,
                    loaded_scenes = _sceneCount,
                    objects_visited = _seen,
                    skipped_objects = _skipped,
                    candidates = _candidates.Count,
                    total_objects_limit = MaxObjects,
                    candidates_limit = MaxCandidates,
                    queue_exhausted = _seen < MaxObjects,
                    identity_warning = "Unity instance IDs and transform names are NOT persistent rack-pad UIDs",
                    save_files_read = false,
                    placement_methods_called = false
                };
                var summaryPath = Path.Combine(_outputDir, "summary.json");
                var summaryTmp = summaryPath + ".tmp";
                File.WriteAllText(summaryTmp, JsonSerializer.Serialize(summary));
                File.Move(summaryTmp, summaryPath, true);
                MelonLogger.Msg("[WASEKU] Capture finished: " + _seen +
                                " objects, " + _candidates.Count + " candidates, " +
                                _skipped + " skips. See UserData/WasekuAtlasProbe/");
            }
            catch (Exception ex)
            {
                MelonLogger.Error("[WASEKU] Could not write capture: " + ex.GetType().Name);
            }
        }
    }
}
