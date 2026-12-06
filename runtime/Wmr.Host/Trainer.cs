using System;
using MelonLoader;
using UnityEngine;

namespace Wmr.Host
{
    // WMR Trainer v0.1: local Unity time diagnostics and reversible time-scale
    // controls only. NO money, inventory, spawn, rack/saves or network writes.
    // The local/solo acknowledgement is NOT automatic multiplayer detection.
    public sealed partial class Loader
    {
        private bool _trainerSoloConfirmed;
        private bool _trainerChangedSpeed;
        private float _trainerOriginalSpeed = 1f;
        private float _trainerAppliedSpeed = 1f;

        private void TrainerSetSpeed(float speed)
        {
            if (_wmrSafeMode || !_trainerSoloConfirmed || speed < 0.25f || speed > 2f)
                return;
            try
            {
                if (!_trainerChangedSpeed)
                    _trainerOriginalSpeed = Time.timeScale;
                Time.timeScale = speed;
                _trainerChangedSpeed = true;
                _trainerAppliedSpeed = speed;
                DebugLine("TRAINER: local Time.timeScale = " + speed.ToString("0.00") +
                    " (manual single-player acknowledgement)");
            }
            catch (Exception ex)
            {
                DebugLine("TRAINER unavailable: " + ex.GetType().Name);
            }
        }

        private void TrainerRestoreSpeed()
        {
            if (_trainerChangedSpeed)
            {
                try
                {
                    // Do not overwrite another mod's later time-scale change.
                    if (Math.Abs(Time.timeScale - _trainerAppliedSpeed) < 0.001f)
                        Time.timeScale = _trainerOriginalSpeed;
                }
                catch (Exception ex)
                {
                    MelonLogger.Warning("[WMR] Trainer speed restore failed: " +
                        ex.GetType().Name);
                }
            }
            _trainerChangedSpeed = false;
            _trainerSoloConfirmed = false;
        }

        private void TrainerOnSceneLoaded()
        {
            TrainerRestoreSpeed(); // approval never persists between scenes
        }

        private void RenderTrainerPanel()
        {
            GUI.Label(new Rect(30f, 142f, 680f, 25f),
                "WMR Trainer v0.1 — diagnostics + reversible local game speed");
            try
            {
                var delta = Time.unscaledDeltaTime;
                var fps = delta > 0.001f ? 1f / delta : 0f;
                GUI.Label(new Rect(30f, 176f, 660f, 25f),
                    "FPS (approx): " + fps.ToString("0") +
                    "   Time.timeScale: " + Time.timeScale.ToString("0.00") +
                    "   Unscaled Delta: " + delta.ToString("0.0000"));
            }
            catch
            {
                GUI.Label(new Rect(30f, 176f, 660f, 25f),
                    "Unity time diagnostics unavailable in this build.");
            }
            GUI.Label(new Rect(30f, 209f, 680f, 25f),
                "No network-state detector is verified. Do NOT use speed tools in coop.");
            bool agreed = GUI.Toggle(new Rect(30f, 239f, 690f, 30f),
                _trainerSoloConfirmed,
                "I confirm I am testing a single-player/offline session");
            if (agreed != _trainerSoloConfirmed)
            {
                if (!agreed) TrainerRestoreSpeed();
                else _trainerSoloConfirmed = true;
            }
            if (_trainerSoloConfirmed)
            {
                if (GUI.Button(new Rect(30f, 284f, 110f, 38f), "0.5x"))
                    TrainerSetSpeed(0.5f);
                if (GUI.Button(new Rect(151f, 284f, 110f, 38f), "1.0x"))
                    TrainerSetSpeed(1f);
                if (GUI.Button(new Rect(272f, 284f, 110f, 38f), "2.0x"))
                    TrainerSetSpeed(2f);
                if (GUI.Button(new Rect(401f, 284f, 175f, 38f), "Restore / Disable"))
                    TrainerRestoreSpeed();
            }
            GUI.Label(new Rect(30f, 341f, 680f, 22f),
                "Trainer is disabled on each scene transition and when WMR exits.");
            GUI.Label(new Rect(30f, 370f, 680f, 22f),
                "Money, inventory, teleport, racks, SAN: unavailable until game APIs are verified.");
            GUI.Label(new Rect(30f, 395f, 680f, 22f),
                "No cheat affects the save or Designer Room in this prototype.");
        }

        public override void OnDeinitializeMelon()
        {
            BridgeShutdown();
            TrainerRestoreSpeed();
            // The game is quitting. Mods are not reloaded during shutdown.
            foreach (var item in _running.ToArray())
                if (item.Mod is Wmr.SDK.IWmrHotReloadable)
                    TryUnloadManaged(item);
        }
    }
}
