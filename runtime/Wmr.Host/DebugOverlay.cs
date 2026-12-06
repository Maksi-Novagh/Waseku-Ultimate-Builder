using System;
using System.Collections.Generic;
using System.Linq;
using MelonLoader;
using UnityEngine;

namespace Wmr.Host
{
    // WMR Hub prototype. Unity IMGUI; does not hook or replace game UI.
    // Mods tab can hot-load from a previously approved WMR lock. Trainer tab
    // provides strictly local controls with manual solo acknowledgement.
    public sealed partial class Loader
    {
        private const int MaxDebugLines = 48;
        private readonly Queue<string> _debugLines = new();
        private bool _debugExpanded;
        private bool _debugGuiFailed;
        private int _hubTab;

        private void DebugLine(string message)
        {
            var clean = (message ?? "").Replace('\r', ' ').Replace('\n', ' ');
            if (clean.Length > 210) clean = clean.Substring(0, 210);
            _debugLines.Enqueue(clean);
            while (_debugLines.Count > MaxDebugLines)
                _debugLines.Dequeue();
        }

        private void RenderModsPanel()
        {
            GUI.Label(new Rect(30f, 142f, 700f, 27f),
                "WMR managed mods: " + _running.Count +
                " | JSON event packs: " + _eventPacks.Count);
            if (GUI.Button(new Rect(30f, 183f, 258f, 38f),
                "Load / Hot reload approved WMR mods"))
                RefreshApprovedMods(); // full-trust code only after separate approval

            GUI.Label(new Rect(30f, 232f, 690f, 25f),
                "C# reload needs IWmrHotReloadable.OnUnload(). Melon plugins need restart.");
            var y = 266f;
            foreach (var item in _running.Take(10))
            {
                GUI.Label(new Rect(35f, y, 675f, 22f),
                    "C# " + (item.Context?.ModId ?? "unloaded") + " | " +
                    (item.Enabled ? "running" : "disabled") + " | " +
                    (item.Mod is Wmr.SDK.IWmrHotReloadable ?
                        "hot-reload opt-in" : "restart required"));
                y += 22f;
            }
            foreach (var pack in _eventPacks.Take(12).Where(_ => y < 444f))
            {
                GUI.Label(new Rect(35f, y, 675f, 22f),
                    "JSON " + pack.ModId + " | hot-reloadable data");
                y += 22f;
            }
            GUI.Label(new Rect(30f, 450f, 695f, 21f),
                "WMR refuses unapproved DLL hashes. Workshop subscriptions are not yet integrated.");
        }

        private void RenderDeveloperPanel()
        {
            GUI.Label(new Rect(30f, 142f, 690f, 27f),
                "Developer Center | latest WMR diagnostics (read-only)");
            var items = _debugLines.Reverse().Take(15).ToArray();
            for (int i = 0; i < items.Length; i++)
                GUI.Label(new Rect(30f, 177f + i * 19f, 715f, 19f), items[i]);
            if (GUI.Button(new Rect(30f, 465f, 125f, 30f), "Clear WMR logs"))
                _debugLines.Clear();
        }

        public override void OnGUI()
        {
            if (_debugGuiFailed) return;
            try
            {
                if (GUI.Button(new Rect(12f, 12f, 160f, 30f),
                    _debugExpanded ? "WMR: close Hub" : "WMR: open Hub"))
                {
                    _debugExpanded = !_debugExpanded;
                    if (!_debugExpanded) TrainerRestoreSpeed();
                }
                if (!_debugExpanded) return;

                GUI.Box(new Rect(12f, 48f, 752f, 462f),
                    "Waseku Mod Runtime | Mods · Trainer · Developer Center");
                if (GUI.Button(new Rect(30f, 95f, 132f, 33f), "My mods"))
                    _hubTab = 0;
                if (GUI.Button(new Rect(173f, 95f, 132f, 33f), "Trainer"))
                    _hubTab = 1;
                if (GUI.Button(new Rect(316f, 95f, 132f, 33f), "Developer"))
                    _hubTab = 2;

                if (_hubTab == 0) RenderModsPanel();
                else if (_hubTab == 1) RenderTrainerPanel();
                else RenderDeveloperPanel();
            }
            catch (Exception ex)
            {
                _debugGuiFailed = true;
                TrainerRestoreSpeed();
                MelonLogger.Warning("[WMR] Hub disabled: " +
                    ex.GetType().Name);
            }
        }
    }
}
