"""One plan per detected performance cause, built from the diagnosis findings.

Pure planning, nothing is written here. Only settings GameOpti already has are
planned; everything else is advice. Items marked ``auto`` can be applied as one
reversible launch set; ``advice`` items are never applied.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from .game_settings import diagnosis_ids, suggested_fps_cap
from .measured_optimization.candidates import BY_ID, Change

LAYERS = ("Game settings", "Proton", "Gamescope", "System")
CAUSES = (
    ("cpu_bottleneck", "Processor-bound"),
    ("gpu_bottleneck", "Graphics card-bound"),
    ("vram_pressure", "Video memory pressure"),
    ("ram_pressure", "System memory pressure"),
    ("frame_pacing_problem", "Uneven frame pacing"),
    ("gpu_thermal_limit", "Graphics card thermal limit"),
    ("gpu_power_limit", "Graphics card power limit"),
)
FPS_CAP = "fps_cap"


def _item(item_id: str, layer: str, title: str, why: str, effect: str, *,
          changes: tuple[Change, ...] = (), blocked: str = "", selected: bool = True,
          advice: bool = False) -> dict[str, Any]:
    auto = not advice and not blocked and bool(changes)
    return {"id": item_id, "layer": layer, "title": title, "why": why, "effect": effect,
            "kind": "auto" if auto else "advice", "blocked": blocked,
            "selected": auto and selected,
            "changes": [change.to_dict() for change in changes] if auto else []}


def _advice(item_id: str, layer: str, title: str, why: str, effect: str) -> dict[str, Any]:
    return _item(item_id, layer, title, why, effect, advice=True)


def _candidate(candidate_id: str, ctx: Any, layer: str, title: str, why: str, effect: str,
               **kwargs: Any) -> dict[str, Any]:
    """An existing measured candidate: same applicability checks and changes."""
    definition = BY_ID[candidate_id]
    state = definition.check(ctx)
    if ctx.launcher not in definition.launchers:
        return _item(candidate_id, layer, title, why, effect, blocked="Not verified for this launcher")
    if not state.available:
        return _item(candidate_id, layer, title, why, effect, blocked=state.reason)
    return _item(candidate_id, layer, title, why, effect, changes=definition.plan(ctx), **kwargs)


def _fps_cap(ctx: Any, measurement: Any, bottleneck: Any, why: str) -> dict[str, Any]:
    title = "FPS limit"
    effect = "Steadier frame delivery; average FPS will not rise above the limit"
    cap = suggested_fps_cap(measurement, replace(bottleneck, conclusion="cpu_bottleneck"))
    profile = ctx.profile
    current = 0 if profile.target_fps_mode == "unlimited" else int(profile.target_fps)
    blocked = ""
    if not cap:
        blocked = "The recording has no stable frame rate to derive a limit from"
    elif "frame_limit" in diagnosis_ids(bottleneck):
        blocked = "A frame limit already appears to be active; do not add a second one"
    elif ctx.user_frame_limiter:
        blocked = "A frame limit is already set in your launch configuration; do not add a second one"
    elif profile.gamescope_nested_refresh > 0 or profile.gamescope_framerate_limit > 0:
        blocked = "A Gamescope refresh or frame limit is already set; do not add a second one"
    elif not ctx.gamescope_active:
        blocked = "Set the limit in the game menu; Gamescope is not active for this game"
    elif current and cap >= current:
        blocked = "The game already has a limit at or below this value"
    changes = () if blocked else (
        Change("optimization", "target_fps_mode", profile.target_fps_mode, "manual", "FPS limit mode"),
        Change("optimization", "target_fps", profile.target_fps, cap, "FPS limit"))
    item = _item(FPS_CAP, "Gamescope", title, why, effect, changes=changes, blocked=blocked)
    item["value"] = cap
    return item


def _smart_scope(ctx: Any, smart: Mapping[str, Any]) -> dict[str, Any]:
    title = "Smart GPU Scope CPU priority"
    why = "Background applications compete with the game for the busy processor"
    effect = "The game gets a larger CPU share when opted-in background apps compete; no effect without them"
    blocked = ""
    if ctx.launcher == "heroic_flatpak":
        blocked = "The launcher Flatpak cannot reach the host systemd scope"
    elif not smart.get("available"):
        blocked = "Open the GPU memory card to check that resource control is available"
    elif smart.get("enabled") and smart.get("mode") != "monitor":
        blocked = "Smart GPU Scope resource control is already enabled"
    changes = () if blocked else (
        Change("gpu_memory", "smartScope", bool(smart.get("enabled")), True, "Smart GPU Scope"),
        Change("gpu_memory", "smartMode", smart.get("mode") or "monitor",
               smart["mode"] if smart.get("mode") in ("balanced", "performance") else "balanced", "Resource mode"))
    return _item("smart_scope", "System", title, why, effect, changes=changes, blocked=blocked)


def _cause_items(cause: str, ctx: Any, measurement: Any, bottleneck: Any,
                 smart: Mapping[str, Any], upscaler: str) -> list[dict[str, Any]]:
    if cause == "cpu_bottleneck":
        why = "The processor limits the frame rate"
        gamemode = (
            _item("gamemode", "System", "GameMode", why, "Already enabled for this game", blocked="Already enabled")
            if ctx.profile.gamemode_enabled else
            _candidate("gamemode", ctx, "System", "GameMode", why,
                       "Requests performance CPU scheduling while the game runs"))
        return [
            gamemode,
            _smart_scope(ctx, smart),
            _fps_cap(ctx, measurement, bottleneck, "A limit the processor can hold reduces swings in frame time"),
            _advice("cpu_settings", "Game settings", "Lower processor-heavy settings", why,
                    "Use the settings plan under Settings analysis; crowd and detail distance cost processor time"),
            _advice("sync_status", "Proton", "Proton synchronization (ntsync/fsync)", why,
                    "Leave it at the Proton default. The ntsync override stays a manual Proton Tweaks choice"),
        ]
    if cause == "gpu_bottleneck":
        why = "The graphics card is fully loaded"
        upscale_why = "Rendering fewer pixels reduces graphics card load"
        upscale_effect = "Higher frame rate is likely; image becomes softer"
        if upscaler == "Unknown":
            upscale = _item("gamescope_fsr_upscale", "Gamescope", "Gamescope FSR upscaling", upscale_why,
                            upscale_effect,
                            blocked="The OptiScaler state could not be read; check Upscaling and effects")
        elif upscaler == "OptiScaler":
            upscale = _item("gamescope_fsr_upscale", "Gamescope", "Gamescope FSR upscaling", upscale_why,
                            upscale_effect,
                            blocked="OptiScaler is installed for this game; do not stack Gamescope FSR on it")
        else:
            upscale = _candidate("gamescope_fsr_upscale", ctx, "Gamescope", "Gamescope FSR upscaling",
                                 upscale_why, upscale_effect, selected=False)
        return [
            upscale,
            _advice("optiscaler", "Game settings",
                    "OptiScaler upscaling" if upscaler == "OptiScaler" else "In-game upscaling or OptiScaler",
                    upscale_why, "Choose one upscaler under Upscaling and effects or in the game menu"),
            _advice("gpu_settings", "Game settings", "Performance settings goal", why,
                    "Use the Performance goal of the settings plan to lower the costliest graphics options"),
        ]
    if cause == "vram_pressure":
        why = "Stutters coincided with full video memory"
        return [
            _candidate("gpu_memory_priority", ctx, "System", "GPU memory protection (dmem.low)", why,
                       "Other applications are less likely to push the game's video memory out", selected=False),
            _candidate("vkd3d_no_upload_hvv", ctx, "Proton", "vkd3d no_upload_hvv", why,
                       "Frees video memory used by upload buffers; frame rate may change either way",
                       selected=False),
            _advice("texture_settings", "Game settings", "Lower texture quality", why,
                    "Use the settings plan; lower textures need less video memory"),
            _advice("gpu_memory_setup", "System", "GPU memory protection setup", why,
                    "Host preparation needs administrator rights and is done on the GPU memory card"),
        ]
    if cause == "ram_pressure":
        return [_advice("background_memory", "System", "Close background applications",
                        "System memory was nearly full and swap grew", "Fewer pauses while memory is reclaimed")]
    if cause == "frame_pacing_problem":
        why = "Frame times were uneven"
        return [
            _fps_cap(ctx, measurement, bottleneck, why),
            _advice("vrr", "Gamescope", "Variable refresh rate and present mode", why,
                    "If the monitor supports VRR, enable it; otherwise try the game's V-Sync setting"),
            _advice("shader_cache", "Proton", "Warm up the shader cache", why,
                    "Repeat the same scene; first-run shader compilation stutters usually fade"),
            _advice("compositor", "System", "Compositor settings", why,
                    "GameOpti does not change the compositor automatically"),
        ]
    why = ("The graphics card reported a thermal limit" if cause == "gpu_thermal_limit"
           else "The graphics card reported a power limit")
    return [_advice("thermal" if cause == "gpu_thermal_limit" else "power", "System",
                    "Check cooling and airflow" if cause == "gpu_thermal_limit" else "Check the power profile", why,
                    "GameOpti changes no voltage, fan or power setting; review these manually")]


def build_cause_plans(ctx: Any, measurement: Any, bottleneck: Any, *,
                      smart: Mapping[str, Any] | None = None, upscaler: str = "None",
                      upscaling: bool = True) -> list[dict[str, Any]]:
    """A plan for every detected cause; a shared item appears only once."""

    findings = diagnosis_ids(bottleneck)
    plans: list[dict[str, Any]] = []
    seen: set[str] = set()
    for cause, title in CAUSES:
        if cause not in findings:
            continue
        items = [item for item in _cause_items(cause, ctx, measurement, bottleneck, smart or {}, upscaler)
                 if item["id"] not in seen
                 and (upscaling or item["id"] not in ("gamescope_fsr_upscale", "optiscaler"))]
        seen.update(item["id"] for item in items)
        if items:
            plans.append({"cause": cause, "title": title, "items": items})
    return plans


def selected_items(plans: list[dict[str, Any]], item_ids: list[str]) -> list[dict[str, Any]]:
    """Only applicable launch items; advice is never returned."""

    wanted = set(item_ids)
    return [item for plan in plans for item in plan["items"] if item["id"] in wanted and item["kind"] == "auto"]


__all__ = ["CAUSES", "FPS_CAP", "LAYERS", "build_cause_plans", "selected_items"]
