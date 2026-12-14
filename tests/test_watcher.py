import importlib.machinery
import importlib.util
from pathlib import Path
import sys
import unittest

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "bin" / "llm-game-watcher"
loader = importlib.machinery.SourceFileLoader("llm_game_watcher", str(SCRIPT_PATH))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
assert spec is not None and spec.loader is not None
sys.modules[loader.name] = mod
spec.loader.exec_module(mod)


class TestGameClassifier(unittest.TestCase):
    def test_ignores_steam_client_and_log_trackers(self) -> None:
        self.assertIsNone(
            mod.classify_process(
                10,
                "python3",
                [
                    "python3",
                    "/opt/tools/log_tracker.py",
                    "-l",
                    "/var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/compatdata/12345/pfx/Player.log",
                ],
            )
        )
        self.assertIsNone(
            mod.classify_process(
                11,
                "steam",
                ["/var/app/com.valvesoftware.Steam/.local/share/Steam/steamrt64/steam"],
            )
        )
        self.assertIsNone(
            mod.classify_process(
                12,
                "steamwebhelper",
                ["./steamwebhelper", "--user-data-dir=/tmp/htmlcache"],
            )
        )

    def test_detects_steam_reaper_proton_native_and_ff14(self) -> None:
        self.assertEqual(
            mod.classify_process(
                20,
                "reaper",
                ["/usr/lib/Steam/ubuntu12_32/reaper", "SteamLaunch", "AppId=2141910", "--", "/bin/true"],
            ),
            "steam:AppId=2141910(pid=20)",
        )
        self.assertEqual(
            mod.classify_process(
                21,
                "ffxiv_dx11.exe",
                ["Z:\\opt\\xlcore\\ffxiv\\game\\ffxiv_dx11.exe"],
            ),
            "ff14:ffxiv_dx11.exe(pid=21)",
        )
        self.assertEqual(
            mod.classify_process(
                22,
                "wine64-preloader",
                ["wine64-preloader", "C:\\Program Files\\ffxiv_dx11.exe"],
            ),
            "ff14:ffxiv_dx11.exe(pid=22)",
        )
        self.assertEqual(
            mod.classify_process(
                23,
                "SlayTheSpire",
                ["/var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common/SlayTheSpire/SlayTheSpire"],
            ),
            "steam-native:SlayTheSpire(pid=23)",
        )
        self.assertEqual(
            mod.classify_process(24, "gamescope", ["gamescope", "-W", "2560", "-H", "1440"]),
            "gamescope(pid=24)",
        )


class TestDecisionEngine(unittest.TestCase):
    def test_launch_settle_promote_demote_and_restore(self) -> None:
        eng = mod.DecisionEngine()
        t = 1000.0
        nxt, _ = eng.step(t, ["steam:AppId=2141910(pid=20)"], "work", mod.GpuSample(t, 19.98, 17.5, 2.48, 14.6, 2.9, 20.0))
        self.assertEqual(nxt, "game")

        promoted = None
        for _ in range(25):
            t += 2.0
            nxt, _ = eng.step(t, ["steam:AppId=2141910(pid=20)"], "game", mod.GpuSample(t, 19.98, 7.0, 12.98, 0.0, 7.0, 45.0))
            if nxt:
                promoted = nxt
                break
        self.assertEqual(promoted, "compact")

        # Two consecutive low-VRAM samples demote and trigger 5-min cooldown
        t += 2.0
        self.assertIsNone(eng.step(t, ["steam:AppId=2141910(pid=20)"], "compact", mod.GpuSample(t, 19.98, 17.8, 2.18, 6.8, 11.0, 70.0))[0])
        t += 2.0
        nxt, _ = eng.step(t, ["steam:AppId=2141910(pid=20)"], "compact", mod.GpuSample(t, 19.98, 18.0, 1.98, 6.8, 11.2, 72.0))
        self.assertEqual(nxt, "game")
        self.assertGreater(eng.promo_cooldown_until, t + 250)

        # Exit debounce restores work after 15s
        restored = None
        for i in range(10):
            t += 2.0
            nxt, _ = eng.step(t, [], "game", mod.GpuSample(t, 19.98, 2.5, 17.48, 0.0, 2.5, 5.0))
            if i < 6:
                self.assertIsNone(nxt)
            elif nxt:
                restored = nxt
                break
        self.assertEqual(restored, "work")

    def test_very_light_game_promotes_to_light_after_90s(self) -> None:
        eng = mod.DecisionEngine()
        t = 2000.0
        eng.step(t, ["steam-native:Balatro(pid=30)"], "work", mod.GpuSample(t, 19.98, 17.0, 2.98, 14.6, 2.4, 15.0))
        mode = "game"
        seen_modes = []
        for _ in range(55):
            t += 2.0
            llm_vram = {"game": 0.0, "compact": 6.87, "light": 10.5}[mode]
            used = 3.5 + llm_vram
            nxt, _ = eng.step(t, ["steam-native:Balatro(pid=30)"], mode, mod.GpuSample(t, 19.98, used, 19.98 - used, llm_vram, 3.5, 25.0))
            if nxt:
                mode = nxt
                seen_modes.append(mode)
        self.assertEqual(seen_modes, ["compact", "light"])


if __name__ == "__main__":
    unittest.main()
