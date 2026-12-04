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

[assembly: MelonInfo(typeof(WasekuAtlasProbe.Probe), "Waseku Atlas Probe", "0.3.2", "Waseku Builder")]
[assembly: MelonProcess("Data Center.exe")]

namespace WasekuAtlasProbe
{
    // One-shot, scene-read-only inspection. No instantiation, save modification,
    // transforms, wires, placement APIs, Harmony hooks or patching.
    public sealed class Probe : MelonMod
    {
        // Generous bounded census: expected historic pads were ~1,048,
        // so the original 400-result cap could never produce a full atlas.
        private const int MaxObjects = 150000;
        private const int MaxRackMounts = 2200;
        private const int MaxOtherCandidates = 160;
        private const int MaxComponents = 12;
        private const int MaxDepth = 32;
        private const int MaxChildrenPerNode = 2048;
        private const int MaxQueuedNodes = 80000;
        private const int MaxFieldDefinitions = 64;
        private const int MaxMethodDefinitions = 96;
        private const int BatchSize = 96;
        private const int MaxFieldLength = 180;
        private const int MaxCaptures = 5;
        private const string Marker = "WASEKU_ATLAS_PROBE_V2";
        private static readonly string[] Keywords =
        {
            "rack", "server", "mount", "placement", "dmz",
            "switch", "datacenter", "network", "storage",
            "cable", "patchpanel", "cabinet", "ups", "san"
        };

        private readonly Queue<Node> _pending = new();
        private readonly List<Candidate> _mounts = new();
        private readonly List<Candidate> _candidates = new();
        private readonly List<FieldDefinition> _rackFields = new();
        private readonly List<MethodDefinition> _rackMethods = new();
        private readonly List<FieldDefinition> _placementParameterFields = new();
        private string _placementParameterClass = "";
        private bool _placementParameterInspected;
        private string _outputDir = "";
        private string _trigger = "";
        private string _scanReason = "manual_request";
        private bool _scanning;
        private int _frames;
        private int _seen;
        private int _skipped;
        private int _captures;
        private int _sceneCount;
        private int _rackMountsSeen;
        private int _nativeRackMountsSeen;
        private int _mountNamesWithSuffix;
        private int _mountNamesWithSuffixNative;
        private int _namedMountsWithoutNativeComponent;
        private int _rackMountsDropped;
        private int _otherCandidatesDropped;
        private int _childrenSkipped;
        private int _queueSkipped;
        private int _depthChildrenSkipped;
        private bool _fieldSchemaAttempted;

        private sealed class FieldDefinition
        {
            public string name { get; set; } = "";
            public string type { get; set; } = "";
        }

        private sealed class MethodDefinition
        {
            public string name { get; set; } = "";
            public string returns { get; set; } = "";
            public string[] parameters { get; set; } = Array.Empty<string>();
        }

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
            public string kind { get; set; } = "";
        }

        public override void OnInitializeMelon()
        {
            _outputDir = Path.Combine(MelonEnvironment.UserDataDirectory, "WasekuAtlasProbe");
            _trigger = Path.Combine(_outputDir, "scan.request");
            try
            {
                Directory.CreateDirectory(_outputDir);
                // A previous process may have crashed mid-scan: clear only
                // our ephemeral marker, never the existing capture or saves.
                var inProgress = Path.Combine(_outputDir, "scan.inprogress");
                if (File.Exists(inProgress))
                    File.Delete(inProgress);
                MelonLogger.Msg("[WASEKU] AtlasProbe 0.3.2 ready. Open a world; run probe_session.py request from PowerShell.");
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
                try { File.Delete(Path.Combine(_outputDir, "scan.inprogress")); }
                catch (Exception) { }
                MelonLogger.Error("[WASEKU] Probe error: " + ex.GetType().Name + ": " + Safe(ex.Message));
            }
        }

        private void BeginScan()
        {
            _pending.Clear();
            _mounts.Clear();
            _candidates.Clear();
            _rackFields.Clear();
            _rackMethods.Clear();
            _placementParameterFields.Clear();
            _placementParameterClass = "";
            _placementParameterInspected = false;
            _fieldSchemaAttempted = false;
            _seen = 0;
            _skipped = 0;
            _sceneCount = 0;
            _rackMountsSeen = 0;
            _nativeRackMountsSeen = 0;
            _mountNamesWithSuffix = 0;
            _mountNamesWithSuffixNative = 0;
            _namedMountsWithoutNativeComponent = 0;
            _rackMountsDropped = 0;
            _otherCandidatesDropped = 0;
            _childrenSkipped = 0;
            _queueSkipped = 0;
            _depthChildrenSkipped = 0;
            _scanReason = "manual_request";
            File.WriteAllText(Path.Combine(_outputDir, "scan.inprogress"), "SCANNING_V2");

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
                        {
                            if (_pending.Count < MaxQueuedNodes)
                                _pending.Enqueue(new Node(tr, name, sceneName, 0));
                            else
                                _queueSkipped++;
                        }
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
                    // The game has real "RackMount" components, so reserve
                    // independent capacity for them. Do not lose second-floor
                    // mounts to unrelated objects named "Floor" or "Server".
                    // IMPORTANT: Unity duplicate names are "RackMount (1)".
                    // v0.3 tested "RackMount(" and therefore missed suffixed
                    // mounts once the unrelated 160-item candidate cap filled.
                    var mountNameWithSuffix = name.StartsWith("RackMount (", StringComparison.OrdinalIgnoreCase)
                        || name.StartsWith("RackMount(", StringComparison.OrdinalIgnoreCase);
                    var nameLooksLikeMount = name.Equals("RackMount", StringComparison.OrdinalIgnoreCase)
                        || mountNameWithSuffix;
                    var candidateByName = LooksRelevant(name);
                    string[] componentTypes = Array.Empty<string>();
                    // When the non-rack reservoir is full, avoid repeatedly
                    // fetching native components for broad scenery names.
                    // RackMount-named objects still get full verification.
                    if (nameLooksLikeMount || _seen <= 1000 ||
                        (candidateByName && _candidates.Count < MaxOtherCandidates))
                        componentTypes = GetNativeComponentNames(obj);

                    var nativeRackMount = componentTypes.Any(type =>
                        type.Equals("RackMount", StringComparison.Ordinal)
                        || type.EndsWith(".RackMount", StringComparison.Ordinal));
                    var isMount = nameLooksLikeMount || nativeRackMount;
                    var matchedByType = componentTypes.Any(LooksRelevant);

                    if (isMount)
                    {
                        _rackMountsSeen++;
                        if (mountNameWithSuffix) _mountNamesWithSuffix++;
                        if (nameLooksLikeMount && !nativeRackMount) _namedMountsWithoutNativeComponent++;
                        if (mountNameWithSuffix && nativeRackMount) _mountNamesWithSuffixNative++;
                        if (nativeRackMount)
                        {
                            _nativeRackMountsSeen++;
                            if (!_fieldSchemaAttempted)
                                ReadRackMountFieldSchema(obj);
                        }
                    }

                    if (isMount || candidateByName || matchedByType)
                    {
                        var isAllowed = isMount
                            ? _mounts.Count < MaxRackMounts
                            : _candidates.Count < MaxOtherCandidates;
                        if (isAllowed)
                        {
                            var world = tr.position;
                            var row = new Candidate
                            {
                                scene = node.Scene,
                                path = path,
                                name = name,
                                unity_instance_id = obj.GetInstanceID(),
                                x = Finite(world.x),
                                y = Finite(world.y),
                                z = Finite(world.z),
                                native_components = componentTypes,
                                reason = nativeRackMount ? "native_RackMount"
                                    : candidateByName ? "name" : "native_component",
                                kind = isMount ? "rack_mount" : "other"
                            };
                            if (isMount) _mounts.Add(row);
                            else _candidates.Add(row);
                        }
                        else if (isMount) _rackMountsDropped++;
                        else _otherCandidatesDropped++;
                    }

                    var childCount = tr.childCount;
                    if (node.Depth >= MaxDepth)
                    {
                        _depthChildrenSkipped += childCount;
                        continue;
                    }
                    var allowedChildren = Math.Min(childCount, MaxChildrenPerNode);
                    _childrenSkipped += childCount - allowedChildren;
                    for (int child = 0; child < allowedChildren; child++)
                    {
                        if (_pending.Count >= MaxQueuedNodes)
                        {
                            _queueSkipped += allowedChildren - child;
                            break;
                        }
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

        // Metadata-only schema: reveal field NAMES and TYPE NAMES of the
        // first native RackMount component, never read field values and never
        // call arbitrary game methods or reflection property getters.
        private void ReadRackMountFieldSchema(GameObject obj)
        {
            _fieldSchemaAttempted = true;
            try
            {
                var components = obj.GetComponents<Component>();
                if (components == null)
                    return;
                for (int i = 0; i < Math.Min(components.Length, MaxComponents); i++)
                {
                    var item = components[i];
                    if (item == null)
                        continue;
                    var pointer = IL2CPP.Il2CppObjectBaseToPtr(item);
                    if (pointer == IntPtr.Zero)
                        continue;
                    var klass = IL2CPP.il2cpp_object_get_class(pointer);
                    if (klass == IntPtr.Zero)
                        continue;
                    var className = IL2CPP.il2cpp_class_get_name_(klass);
                    if (className != "RackMount")
                        continue;
                    var iter = IntPtr.Zero;
                    for (int fieldIndex = 0; fieldIndex < MaxFieldDefinitions; fieldIndex++)
                    {
                        var field = IL2CPP.il2cpp_class_get_fields(klass, ref iter);
                        if (field == IntPtr.Zero)
                            break;
                        var name = Safe(IL2CPP.il2cpp_field_get_name_(field));
                        var typePointer = IL2CPP.il2cpp_field_get_type(field);
                        var type = typePointer == IntPtr.Zero ? ""
                            : Safe(IL2CPP.il2cpp_type_get_name_(typePointer));
                        _rackFields.Add(new FieldDefinition { name = name, type = type });
                    }
                    // Metadata only: capture method signatures for the first
                    // RackMount to locate the game's own placement API later.
                    // Do not invoke the methods or access any field values.
                    var methodIter = IntPtr.Zero;
                    for (int methodIndex = 0; methodIndex < MaxMethodDefinitions; methodIndex++)
                    {
                        var method = IL2CPP.il2cpp_class_get_methods(klass, ref methodIter);
                        if (method == IntPtr.Zero)
                            break;
                        var methodName = Safe(IL2CPP.il2cpp_method_get_name_(method));
                        var returnPtr = IL2CPP.il2cpp_method_get_return_type(method);
                        var returnType = returnPtr == IntPtr.Zero ? ""
                            : Safe(IL2CPP.il2cpp_type_get_name_(returnPtr));
                        var parameterTypes = new List<string>();
                        var parameterCount = Math.Min(IL2CPP.il2cpp_method_get_param_count(method), 8u);
                        for (uint parameter = 0; parameter < parameterCount; parameter++)
                        {
                            var paramPtr = IL2CPP.il2cpp_method_get_param(method, parameter);
                            parameterTypes.Add(paramPtr == IntPtr.Zero ? ""
                                : Safe(IL2CPP.il2cpp_type_get_name_(paramPtr)));
                        }
                        _rackMethods.Add(new MethodDefinition {
                            name = methodName,
                            returns = returnType,
                            parameters = parameterTypes.ToArray()
                        });
                        // Follow only the declared *type metadata* of the
                        // native InstantiateRack(InteractObjectData) argument.
                        // Never instantiate or invoke RackMount methods.
                        if (methodName == "InstantiateRack" && parameterCount == 1
                            && !_placementParameterInspected
                            && parameterTypes.Count == 1
                            && (parameterTypes[0] == "InteractObjectData"
                                || parameterTypes[0].EndsWith(".InteractObjectData",
                                    StringComparison.Ordinal)))
                        {
                            ReadPlacementDataTypeMetadata(
                                IL2CPP.il2cpp_method_get_param(method, 0));
                        }
                    }
                    MelonLogger.Msg("[WASEKU] RackMount metadata: " + _rackFields.Count +
                        " fields, " + _rackMethods.Count + " methods");
                    break;
                }
            }
            catch (Exception ex)
            {
                MelonLogger.Warning("[WASEKU] RackMount metadata discovery skipped: " + ex.GetType().Name);
            }
        }

        private void ReadPlacementDataTypeMetadata(IntPtr parameterType)
        {
            _placementParameterInspected = true;
            try
            {
                if (parameterType == IntPtr.Zero)
                    return;
                var klass = IL2CPP.il2cpp_class_from_il2cpp_type(parameterType);
                if (klass == IntPtr.Zero)
                    return;
                var className = Safe(IL2CPP.il2cpp_class_get_name_(klass));
                if (className != "InteractObjectData")
                    return;
                _placementParameterClass = className;
                var iter = IntPtr.Zero;
                for (int index = 0; index < MaxFieldDefinitions; index++)
                {
                    var field = IL2CPP.il2cpp_class_get_fields(klass, ref iter);
                    if (field == IntPtr.Zero)
                        break;
                    var fieldName = Safe(IL2CPP.il2cpp_field_get_name_(field));
                    var typePtr = IL2CPP.il2cpp_field_get_type(field);
                    var fieldType = typePtr == IntPtr.Zero ? ""
                        : Safe(IL2CPP.il2cpp_type_get_name_(typePtr));
                    _placementParameterFields.Add(new FieldDefinition {
                        name = fieldName,
                        type = fieldType
                    });
                }
                MelonLogger.Msg("[WASEKU] InstantiateRack payload fields (metadata only): "
                    + _placementParameterFields.Count);
            }
            catch (Exception ex)
            {
                MelonLogger.Warning("[WASEKU] Placement argument metadata unavailable: "
                    + ex.GetType().Name);
            }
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
            var pendingAtEnd = _pending.Count;
            _pending.Clear();
            _captures++;
            try
            {
                Directory.CreateDirectory(_outputDir);
                // Two independent reservoirs: capture all real mount candidates
                // before non-mount scenery. No scene/game data is modified.
                var output = Path.Combine(_outputDir, "capture.jsonl");
                var tmp = output + ".tmp";
                using (var stream = new StreamWriter(tmp, false))
                {
                    foreach (var row in _mounts)
                        stream.WriteLine(JsonSerializer.Serialize(row));
                    foreach (var row in _candidates)
                        stream.WriteLine(JsonSerializer.Serialize(row));
                }
                File.Move(tmp, output, true);

                var complete = pendingAtEnd == 0 && _childrenSkipped == 0
                    && _queueSkipped == 0 && _depthChildrenSkipped == 0;
                var summary = new
                {
                    format = Marker,
                    version = 2,
                    sequence = _captures,
                    scan_reason = _scanReason,
                    loaded_scenes = _sceneCount,
                    objects_visited = _seen,
                    skipped_objects = _skipped,
                    candidates = _mounts.Count + _candidates.Count,
                    rack_mounts_seen = _rackMountsSeen,
                    native_rack_mounts_seen = _nativeRackMountsSeen,
                    suffixed_rack_mount_names_seen = _mountNamesWithSuffix,
                    suffixed_rack_mount_names_native_confirmed = _mountNamesWithSuffixNative,
                    named_rack_mounts_without_native_component = _namedMountsWithoutNativeComponent,
                    rack_mounts_captured = _mounts.Count,
                    rack_mounts_dropped = _rackMountsDropped,
                    other_candidates_captured = _candidates.Count,
                    other_candidates_dropped = _otherCandidatesDropped,
                    rack_mount_field_schema = _rackFields,
                    rack_mount_method_schema = _rackMethods,
                    instantiate_rack_parameter_type = _placementParameterClass,
                    instantiate_rack_parameter_field_schema = _placementParameterFields,
                    total_objects_limit = MaxObjects,
                    rack_mounts_limit = MaxRackMounts,
                    other_candidates_limit = MaxOtherCandidates,
                    queue_exhausted = complete,
                    pending_nodes_at_finish = pendingAtEnd,
                    children_skipped_per_node_limit = _childrenSkipped,
                    nodes_skipped_queue_limit = _queueSkipped,
                    children_skipped_depth_limit = _depthChildrenSkipped,
                    // Full queue exhaustion does not imply detection completeness.
                    // Require native verification for every named RackMount.
                    complete_rack_mount_census = complete && _rackMountsDropped == 0 &&
                        _skipped == 0 && _namedMountsWithoutNativeComponent == 0,
                    census_scope = "Loaded scenes; exact and suffixed RackMount names native-verified; no global class query.",
                    component_inspection_optimized = true,
                    identity_warning = "Unity instance IDs and transform names are NOT persistent rack-pad UIDs",
                    save_files_read = false,
                    placement_methods_called = false
                };
                var summaryPath = Path.Combine(_outputDir, "summary.json");
                var summaryTmp = summaryPath + ".tmp";
                File.WriteAllText(summaryTmp, JsonSerializer.Serialize(summary));
                File.Move(summaryTmp, summaryPath, true);
                MelonLogger.Msg("[WASEKU] Capture finished: " + _seen +
                    " objects, " + _rackMountsSeen + " RackMounts seen, " +
                    _rackMountsDropped + " dropped; complete=" + summary.complete_rack_mount_census);
            }
            catch (Exception ex)
            {
                MelonLogger.Error("[WASEKU] Could not write capture: " + ex.GetType().Name);
            }
            finally
            {
                try { File.Delete(Path.Combine(_outputDir, "scan.inprogress")); }
                catch (Exception) { }
            }
        }
    }
}
