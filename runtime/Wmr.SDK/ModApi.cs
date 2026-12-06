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

    /// <summary>
    /// Optional lifecycle contract for C# mods that support hot swapping.
    /// WMR will refuse to hot-replace a managed mod that does not implement
    /// this interface. Mods must unregister events, release their resources
    /// and stop their background work in OnUnload.
    /// </summary>
    public interface IWmrHotReloadable
    {
        void OnUnload();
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
