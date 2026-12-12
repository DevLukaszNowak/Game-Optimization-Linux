# Per-game frame generation

Open **Game details → Upscaling & effects → Frame generation**. Interpolation
increases displayed frames; it does not increase the game's simulation rate.

The setup flow is **Choose → Install → Resolve requirements → Configure → Apply**.
Installation, dependency readiness, saved settings and runtime evidence are
separate states. Advanced settings start collapsed. Reset changes the editor;
Apply saves the selection for the next launch.

## Backends

| Backend | Supported component | Additional requirement | Main controls |
| --- | --- | --- | --- |
| lsfg-vk | 2.0.0 | Separately purchased Lossless Scaling; `lsfg-vk.dll` from its `lsfg-vk` Steam branch | Multiplier, flow scale, performance model, FP16, swapchain compatibility; VSync pacing |
| MAKO Renderer | 5.5.0, standalone `render-v5.5.0`; rollback to 4.6.0 | MAKO FG V1.30 needs no DLL. The optional Lossless Scaling model and Renderer 4.6 require a separate purchase and a compatible `Lossless.dll`. | Multiplier, flow scale, model and mode, FP16, base FPS cap, adaptive target and maximum multiplier |
| afmf-linux | 1.3.1 | No Lossless Scaling purchase | Fixed 2×, motion search/quality, pacing, minimum FPS, governor and HUD handling |

afmf-linux is an independent project, not AMD's official Linux driver feature.
Its supplied layer is 64-bit and needs Vulkan 1.1+ for interpolation. A Vulkan
1.0 application may only repeat frames despite a generated-frame counter.
lsfg-vk and MAKO supply 32/64-bit layers. GameOpti checks the selected executable's
architecture and the environment that actually runs it.

Downloads require confirmation and use pinned sizes and SHA-256 checks. Progress,
cancellation, retry, reinstall and removal are available. Components are shared;
settings remain per game and per backend. Installing a component does not enable
it globally. Existing installations owned by other tools are preserved.

### MAKO update, rollback and licensing

New MAKO profiles default to **MAKO FG**. Existing MAKO profiles keep their
Lossless Scaling selection and their saved per-game values. After updating or
rolling back, open each affected game and check the model before selecting
**Apply**. For Lossless Scaling, discover or select the DLL from the public
Steam release and validate it for the installed MAKO version. For MAKO FG on
5.5, Apply works without a DLL or validation receipt. The upstream Renderer may
fall back from LSFG to MAKO FG at startup if LSFG is unavailable. The launch log
reports the initialized model. The rollback action installs the previously pinned
4.6.0 release, using a local verified download when available. Installation does
not write per-game profiles or launch options.

The upstream Renderer source is GPL-3.0-or-later. MAKO FG by Eugenio Segala
ships as unmodified weights and compiled GPU shaders under CC BY-NC 4.0, with
a separately licensed prebuilt runtime for free non-commercial use. Its runtime
and training source are unpublished. GameOpti downloads the official archive
on request and keeps its license files beside the installed component. The
GameOpti package contains its integration code. [Renderer license](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/LICENSE.md), [MAKO FG license and attribution](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/mako-fg/LICENSE), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).

For lsfg-vk, use the `lsfg-vk` Steam branch of Lossless Scaling and validate
`lsfg-vk.dll` independently. GameOpti preserves the selected Steam branch and
the user's DLL files.

## Launching and compatibility

Steam uses GameOpti's runner. Heroic and Lutris use their existing managed launch
configuration. Launcher Flatpaks need access to the component and configuration
in their own environment. Runner setup and permission changes have restore actions.
A configured runner appears as ready, with repair as a secondary action.

Profiles live in `games/<key>/frame-generation.json`; lsfg-vk/MAKO use a dedicated
TOML configuration. **Off + Apply** requests no generator for that game on the next
launch; it adds a guard only for a concrete inherited activation, and keeps installed
components and saved backend values.
The selected generator runs inside the game command, separately from Gamescope.
GameOpti Flatpak can use managed MAKO 5.5 with a host launcher through the
GameOpti runner. Managed MAKO 5.5 uses upstream `mako-launch`, which runs in
the game's execution environment. Steam Flatpak, Heroic Flatpak and Lutris
Flatpak require upstream's matching Vulkan extension and independent setup.
The upstream guide covers Freedesktop 23.08, 24.08, 25.08 and 26.08.
[MAKO Flatpak guide](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/FLATPAK-GUIDE.md).

- Disable in-game or mod-provided frame generation before enabling an external
  generator. GameOpti does not silently stack them.
- afmf-linux is incompatible with OptiScaler injection in this integration. Use
  **Open OptiScaler** to reach its existing restore/remove flow, or select another
  backend. Navigation never removes files. Return and recheck requirements;
  unsaved frame-generation edits are retained.
- MAKO's managed path is SDR. Detected HDR and ReShade stop Apply or launch.
  Upstream supports a separate experimental HDR path on compatible Gamescope
  sessions. [MAKO HDR pipeline](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/HDR-PIPELINE.md).
- MAKO 5.5 native launch automatically places host MangoHud on the real-frame
  side of the layer chain when its configuration supplies a positive FPS limit.
  Without a limit it can count output frames. A readable independent MAKO
  MangoHud override or the combination of MangoHud and vkBasalt requires user
  resolution in GameOpti. [MAKO layer ordering](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/LAYER-CHAINING.md).
- Gamescope, HUD and post-processing combinations need testing in the chosen
  game. OptiScaler, DLSS Enabler and DXVK loaders are not overwritten.
- Anti-cheat warnings do not bypass protection. Use an appropriate offline or
  single-player test environment.

The Steam guard reads the selected game's current manifest. A complete
installation with a paused update is distinct from active file writes. Downloads,
staging, commit operations and incomplete/unknown states remain protected.
**Recheck requirements** is read-only and preserves pending edits.

## Runtime evidence and a practical test

A loaded module, saved configuration and confirmed generation are different
results. Runtime evidence must match the selected component, actual game
executable and session. For afmf-linux, initialization and nonzero generated
frames without interpolation errors are required. No real/output FPS split is
shown unless the measurement source can distinguish them.

1. Record the same scene with **Off**, unchanged graphics and a fresh launch.
2. Install one backend, resolve requirements and start with 2× and defaults.
   Use a stable base FPS cap; a Gamescope output limit is not a base FPS limit.
3. On the target GPU, apply, restart and compare the same scene. For MAKO 5.5
   select MAKO FG, Balanced, 80% flow scale, Fixed 2× and a 60 FPS base cap on
   a display set to at least 120 Hz. Leave `Lossless.dll` unset. Confirm
   `fg-model selected=MAKO FG V1.30 source=release` in the matching game log.
   MAKO's rectangular overlay reports real and generated presents separately.
   To show it for one trial, add `overlay = true` to the generated `[[profile]]`
   in `mako.toml` after applying, then remove it or reapply the profile after
   the run. Require sustained nonzero generated presents and check displayed
   output, camera motion, HUD edges, artifacts and input response. Record the
   GPU, Mesa/driver, Steam Runtime, game, resolution and session mode.
4. Test MAKO adaptive mode or afmf pacing/governor separately. Restore **Off**
   and restart to stop managed generation.

For native MangoHud, use a second Fixed 2× run with MAKO's base cap disabled
and MangoHud `fps_limit=60`. Check that the real side holds close to 60 FPS and
the display receives the generated output toward 120 FPS. For a short run,
prepend `MAKO_PRESENT_DIAGNOSTICS=1` to the existing Steam launch options and
check `mangohud_position=above-renderer` and `mangohud_fps_limit=1` in the log.
The system needs a compatible Vulkan driver for the frame-sharing path.
[MAKO FG device requirements](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/mako-fg/MODEL_CARD.md#how-to-use), [MAKO diagnostics](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/COLLECT_DIAGNOSTICS.md).

## Upstream references

- [lsfg-vk configuration](https://lsfg-vk.dev/docs/configuration/configuration-options/)
  and [environment variables](https://lsfg-vk.dev/docs/configuration/environment-variables/)
- [MAKO Renderer 5.5.0](https://github.com/eugeniosegala/MAKO/releases/tag/render-v5.5.0),
  [configuration reference](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/CONFIGURATION-REFERENCE.md)
  and [MAKO FG V1.30 model card](https://github.com/eugeniosegala/MAKO/blob/render-v5.5.0/engine/docs/mako-fg/MODEL_CARD.md)
- [afmf-linux](https://github.com/serialexperimentslainnnn/afmf-linux/releases/tag/v1.3.1)
- [Khronos Vulkan layer interface](https://github.com/KhronosGroup/Vulkan-Loader/blob/main/docs/LoaderLayerInterface.md)
- [GOverlay](https://github.com/benjamimgois/goverlay), a workflow reference;
  GameOpti's interface and integration are implemented separately.


## Off and launch isolation

Off does not request a GameOpti generator. Missing components and opt-in layers
without an inherited activation request add no suppression variables. A discovered
generator with a concrete inherited request is blocked using its manifest's disable
switch; an ungated implicit generator may also need a scoped block because it can
follow an independent global profile. These guards do not prove generation was active.

Only the identified generator request is removed from explicit Vulkan selectors.
Unrelated layers, existing filters, library paths and preloads remain intact. Broad
force-enable filters that cannot be narrowed safely require an explicit resolution.
Filter semantics were verified on 26.10.2026 against the host loader 1.4.363 (also
used inside Steam Linux Runtime 4) and the Freedesktop 25.08 runtime loader 1.4.321,
which treats `**` and `VK_INSTANCE_LAYERS` differently; plans are safe for both.
MAKO spatial scaling is not treated as a frame generator by Off. A previous
backend's per-game settings and presets remain saved when switching or choosing Off.

The main launch summary lists selected features. Expand **Technical launch details**
for the command template, managed environment and the reason for each scoped guard.
The actual Steam command and inherited runtime environment are resolved at launch;
a template is not evidence that a runtime variable was cleared or a generator loaded.
