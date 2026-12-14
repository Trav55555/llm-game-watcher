# llm-game-watcher

Automatic Steam and Final Fantasy XIV game detector, graceful `llama-server` slot drainer, and AMD GPU VRAM headroom manager for Linux desktops.

When you share a single desktop GPU between a local `llama.cpp` server (`:8086`) and gaming, two annoyances show up fast:

1. Launching a game while a 14+ GiB model sits in VRAM pushes the game into PCIe GTT swap or crashes it.
2. Simply killing your local LLM server breaks local agents or security watchdogs that fail closed when `:8086` goes down.

`llm-game-watcher` watches `/proc` and AMD DRM sysfs (`/sys/class/drm/card*/device/*`) with zero external dependencies (Python 3 stdlib + Bash + `systemd --user`):

- **On game launch:** waits up to 10s for in-flight `llama-server` `/slots` requests to finish, then shifts `:8086` onto an integrated-GPU fallback (`Vulkan1`, **0.00 GiB** discrete GPU VRAM) so the game gets the entire discrete GPU while `:8086` stays online.
- **During gameplay:** measures non-LLM VRAM (`card_used - llm_vram`) and rolling GPU busy %. If the game is lightweight (for example a card game or 2D title) and stays comfortably below VRAM and compute ceilings across a settling window, it automatically brings up a smaller discrete-GPU tier (`compact` or `light`) with >= 4 GiB of spare VRAM headroom.
- **On VRAM or load spikes:** if free VRAM drops below `2.5 GiB` for 4s or GPU busy pins `>= 90%` for 16s, it drains (<= 5s) and immediately demotes back to the zero-VRAM iGPU fallback with a 5-minute promotion cooldown so it never flaps during raids or cutscenes.
- **On game exit:** waits a 15s debounce (avoiding launcher handoff flaps), then restores your full daily-driver model (`work`).
- **Manual override:** `llm-mode` lets you pin any mode (`work`, `light`, `compact`, `game`, `off`) without the watcher fighting you, and `llm-mode auto` hands control back.

## Mode ladder

The four `:8086` `systemd --user` units declare `Conflicts=` with one another so only one runs at a time. Example footprints measured on an AMD Radeon RX 7900 XT (20 GiB VRAM) + Ryzen 5 7600 integrated Raphael iGPU (`Vulkan1`):

| Mode | Example Unit | Device | Discrete VRAM | When used |
|---|---|---|---:|---|
| `work` | `qwen4-35b-a3b-vkopt.service` | `Vulkan0` (dGPU) | ~14.6 GiB | Default when no game is running |
| `light` | `bonsai-2.5-27b-vkopt.service` | `Vulkan0` (dGPU) | ~10.5 GiB | Very light games (`non_llm <= 5.5 GiB`, `busy_mean <= 50%`, `p90 <= 65%` for 60s after 90s settle) |
| `compact` | `llm-game-compact.service` | `Vulkan0` (dGPU) | ~6.9 GiB | Medium/light games (`non_llm <= 9.0 GiB`, `busy_mean <= 65%`, `p90 <= 80%` for 45s after 45s settle) |
| `game` | `llm-game-fallback.service` | `Vulkan1` (iGPU) | **0.00 GiB** | Immediate target on game launch, heavy games, or protective demotion |
| `off` | *(none)* | - | 0.00 GiB | Manual full stop (`llm-mode off`) |

## Game detection rules

`llm-game-watcher` scans `/proc/<pid>/{comm,cmdline}` every 2s and matches:

- **Final Fantasy XIV** (XIVLauncher Flatpak, Steam, or Wine): `ffxiv_dx11.exe` / `ffxiv.exe` directly or as an argument to Wine/Proton preloaders. Idle launcher windows do not trigger.
- **Steam games** (Flatpak `com.valvesoftware.Steam` and native):
  - Valve's `reaper` wrapper containing `SteamLaunch` and `AppId=<digits>`.
  - Proton `waitforexitandrun` under `/steamapps/common/`.
  - Native binaries whose executable `argv[0]` lives inside `/steamapps/common/`.
- **Gamescope:** `gamescope` microcompositor processes.

Generic shells, Python/uv scripts, Steam client processes (`steam`, `steamwebhelper`, `bwrap`, `srt-logger`, `pv-adverb`) are ignored, so external log trackers reading files under `steamapps/compatdata/` will not cause false positives.

## Quickstart

1. Install the scripts to `~/.local/bin`:

```bash
install -Dm755 bin/llm-mode ~/.local/bin/llm-mode
install -Dm755 bin/llm-game-watcher ~/.local/bin/llm-game-watcher
```

2. Adapt the unit templates in [examples/systemd/](examples/systemd/) to your model paths and install them into `~/.config/systemd/user/`.
3. Enable and start the watcher:

```bash
systemctl --user daemon-reload
systemctl --user enable --now llm-game-watcher.service
```

4. Check status or switch modes manually:

```bash
llm-mode status      # Policy, watcher state, detected games, :8086 health, VRAM
llm-mode game        # Pin zero-dGPU-VRAM iGPU fallback
llm-mode compact     # Pin compact dGPU tier
llm-mode light       # Pin light dGPU tier
llm-mode work        # Pin full daily-driver tier
llm-mode off         # Stop all :8086 LLM units
llm-mode auto        # Clear manual pin and resume automatic switching
```

## Configuration via environment variables

Both `llm-mode` and `llm-game-watcher` accept environment overrides (for example via `Environment=` in `llm-game-watcher.service`):

| Variable | Default | Description |
|---|---|---|
| `LLM_PORT` | `8086` | Local `llama-server` port |
| `LLM_DRM_CARD` | `card1` | AMD DRM card directory under `/sys/class/drm/` |
| `LLM_WORK_UNIT` | `qwen4-35b-a3b-vkopt.service` | Full daily-driver systemd unit |
| `LLM_LIGHT_UNIT` | `bonsai-2.5-27b-vkopt.service` | Light-game dGPU systemd unit |
| `LLM_COMPACT_UNIT` | `llm-game-compact.service` | Compact-game dGPU systemd unit |
| `LLM_GAME_UNIT` | `llm-game-fallback.service` | Zero-dGPU-VRAM iGPU/CPU fallback unit |

## Testing

```bash
python3 -m unittest discover -s tests -v
./bin/llm-game-watcher --self-test
./bin/llm-game-watcher --check
```

## License

MIT
