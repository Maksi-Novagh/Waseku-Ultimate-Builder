using System;
using System.Collections.Generic;

namespace Wmr.Host
{
    // Bridge and mod diagnostics remain available without Unity IMGUI.
    // The full overlay consumes the same bounded queue when enabled.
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

    }
}
