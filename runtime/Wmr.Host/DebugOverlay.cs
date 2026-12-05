using System;
using System.Collections.Generic;
using System.Linq;
using MelonLoader;
using UnityEngine;

namespace Wmr.Host
{
    // A compact in-game inspector using Unity's built-in IMGUI.
    // Requires generated UnityEngine.CoreModule + IMGUIModule assemblies.
    // It displays only bounded WMR status/events and never edits game state.
    public sealed partial class Loader
    {
        private const int MaxDebugLines = 48;
        private readonly Queue<string> _debugLines = new();
        private bool _debugExpanded;
        private bool _debugGuiFailed;

        private void DebugLine(string message)
        {
            var clean = (message ?? "").Replace('\r', ' ').Replace('\n', ' ');
            if (clean.Length > 210) clean = clean.Substring(0, 210);
            _debugLines.Enqueue(clean);
            while (_debugLines.Count > MaxDebugLines)
                _debugLines.Dequeue();
        }

        public override void OnGUI()
        {
            if (_debugGuiFailed)
                return;
            try
            {
                if (GUI.Button(new Rect(12f, 12f, 160f, 30f),
                    _debugExpanded ? "WMR: hide debugger" : "WMR: show debugger"))
                    _debugExpanded = !_debugExpanded;
                if (!_debugExpanded)
                    return;
                GUI.Box(new Rect(12f, 48f, 670f, 370f),
                    "Waseku Mod Runtime | In-game developer inspector");
                GUI.Label(new Rect(26f, 75f, 645f, 24f),
                    "Managed: " + _running.Count + "  |  Event packs: " +
                    _eventPacks.Count + "  |  API: v1  |  full-trust DLLs");
                var items = _debugLines.Reverse().Take(15).ToArray();
                for (int i = 0; i < items.Length; i++)
                    GUI.Label(new Rect(26f, 105f + i * 19f, 635f, 19f),
                        items[i]);
            }
            catch (Exception ex)
            {
                _debugGuiFailed = true;
                MelonLogger.Warning("[WMR] Debug overlay disabled: " +
                    ex.GetType().Name);
            }
        }
    }
}
