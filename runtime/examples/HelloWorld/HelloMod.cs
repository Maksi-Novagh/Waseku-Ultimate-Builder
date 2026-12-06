using Wmr.SDK;

namespace Wmr.Sample
{
    // Example: a WMR v1 mod needs no MelonMod class or Unity interop SDK.
    public sealed class HelloMod : IWmrMod, IWmrHotReloadable
    {
        private IWmrContext _context;

        public void OnLoad(IWmrContext context)
        {
            _context = context;
            _context.Log("Hello Data Center! WMR v1 mod started.");
        }

        public void OnSceneLoaded(string sceneName)
        {
            _context.Log("Loaded scene: " + sceneName);
        }

        public void OnUpdate()
        {
            // Intentionally empty. Never touch game state from a sample.
        }

        public void OnUnload()
        {
            // Called by WMR before cooperative AssemblyLoadContext unload.
            // Authors should unsubscribe external events and release handles.
            _context?.Log("Hello Data Center! WMR hot unload requested.");
            _context = null;
        }
    }
}
