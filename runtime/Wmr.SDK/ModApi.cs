using System;

namespace Wmr.SDK
{
    // Stable API v1 for Data Center mods. No dependency on Unity's IL2CPP
    // generated types: consumers compile without copying game assemblies.
    public interface IWmrMod
    {
        void OnLoad(IWmrContext context);
        void OnSceneLoaded(string sceneName);
        void OnUpdate();
    }

    public interface IWmrContext
    {
        string ModId { get; }
        bool HasCapability(string capability);
        void Log(string message);
        // Bounded live debug value displayed in the in-game WMR panel.
        void Debug(string label, object value);
    }

    public static class WmrCapabilities
    {
        public const string Logging = "logging";
        public const string SceneEvents = "events.scene";
        public const string UpdateEvents = "events.update";
    }
}
