pragma Singleton
import QtQuick
import "pages/details" as Details

QtObject {
    // Blocked reasons of launch plan items come from the measured-optimization candidates.
    property QtObject measured: Details.MeasuredOptimizationText {}

    function text(value) {
        return String(value === undefined || value === null ? "" : value)
    }

    // Presentation name for a stable launcher id / backend launcher value.
    // Ids stay "steam" | "heroic" | "lutris" | "custom" (backend "Manual").
    function launcherName(value) {
        switch (text(value).trim().toLowerCase()) {
        case "steam": return "Steam"
        case "heroic": return "Heroic Games Launcher"
        case "lutris": return "Lutris"
        case "manual":
        // Distinct text from the profile "Custom": shown as "Własne" in Polish.
        case "custom": return qsTr("Custom games", "launcher source")
        default: return text(value)
        }
    }

    // disabled | waiting_for_game | manual | missing | running | error.

    // lspci describes the chip and its PCI identifiers; people know the card name.
    function cardName(raw) {
        const value = String(raw || "").replace(/\s*\(rev [\da-f]+\)/i, "").replace(/\s*\[[\da-f]{4}:[\da-f]{4}\]/i, "").trim()
        const vendor = value.match(/^(Advanced Micro Devices, Inc\.( \[AMD\/ATI\])?|NVIDIA Corporation|Intel Corporation)\s*/)
        if (!vendor) return value
        const brand = vendor[1].startsWith("Advanced") ? "AMD" : vendor[1].split(" ")[0]
        const rest = value.substring(vendor[0].length)
        const names = rest.match(/\[([^\]]+)\]/g)
        if (!names) return brand + " " + rest
        const models = names[names.length - 1].slice(1, -1).split("/").map(part => part.trim())
        const desktop = models.filter(part => !/^\d{3,4}[MS]( XT)?$/.test(part))
        return brand + " " + (desktop.length ? desktop : models).join(" / ")
    }

    function graphicsCard(controller) {
        const info = controller && controller.systemInfo || ({})
        const name = String(info.gpu || info.gpuModel || info.vulkanDevice || "").trim()
        return !name || /^Device \[.*\]/i.test(name) || /^(unknown|not checked|unavailable|n\/a|-)$/i.test(name)
            ? qsTr("Graphics card not detected") : qsTr("Graphics card · %1").arg(cardName(name))
    }

    function profile(value) {
        switch (text(value)) {
        case "Fast": return qsTr("Fast")
        case "Balanced": return qsTr("Balanced")
        case "Maximum": return qsTr("Maximum")
        case "Auto": return qsTr("Auto")
        case "Maximum Performance": return qsTr("Maximum Performance")
        case "Quiet": return qsTr("Quiet")
        case "Custom": return qsTr("Custom")
        default: return status(text(value))
        }
    }

    function optimizationCategory(value) {
        switch (text(value)) {
        case "competitive": return qsTr("Competitive")
        case "fast_action": return qsTr("Fast action")
        case "cinematic": return qsTr("Cinematic single-player")
        case "platformer_2d": return qsTr("Platformer / 2D")
        case "strategy_simulation": return qsTr("Strategy / simulation")
        case "retro": return qsTr("Retro")
        case "custom": return qsTr("Custom")
        default: return qsTr("Unknown")
        }
    }

    function status(value) {
        var original = text(value)
        switch (original.trim().toLowerCase().replace(/_/g, " ")) {
        case "active": return qsTr("Active")
        case "analyzing": return qsTr("Analyzing")
        case "available": return qsTr("Available")
        case "calculating": return qsTr("Calculating…")
        case "calculating...": return qsTr("Calculating…")
        case "cancelled": return qsTr("Cancelled")
        case "checking": return qsTr("Checking")
        case "checking analysis cache": return qsTr("Checking analysis cache")
        case "compatible": return qsTr("Compatible")
        case "completed": return qsTr("Completed")
        case "completed with warning": return qsTr("Completed with warning")
        case "compressed": return qsTr("Compressed")
        case "blocked": return qsTr("Blocked")
        case "detected": return qsTr("Detected")
        case "error": return qsTr("Error")
        case "failed": return qsTr("Failed")
        case "drive disconnected": return qsTr("Drive disconnected")
        case "finalizing report": return qsTr("Finalizing report")
        case "fully supported": return qsTr("Fully supported")
        case "game-dependent": return qsTr("Game-dependent")
        case "healthy": return qsTr("Healthy")
        case "high": return qsTr("High")
        case "high benefit": return qsTr("High benefit")
        case "in progress": return qsTr("In progress")
        case "interrupted": return qsTr("Interrupted")
        case "loaded cached report": return qsTr("Loaded cached report")
        case "low": return qsTr("Low")
        case "low benefit": return qsTr("Low benefit")
        case "measuring existing compression": return qsTr("Measuring existing compression")
        case "measuring compression": return qsTr("Measuring compression")
        case "missing": return qsTr("Missing")
        case "missing files": return qsTr("Missing files")
        case "measurement failed": return qsTr("Measurement failed")
        case "measurement unavailable": return qsTr("Measurement unavailable")
        case "moderate": return qsTr("Moderate")
        case "medium": return qsTr("Moderate")
        case "moderate benefit": return qsTr("Moderate benefit")
        case "needs attention": return qsTr("Needs attention")
        case "never": return qsTr("Never")
        case "not calculated": return qsTr("Not calculated")
        case "not checked": return qsTr("Not checked")
        case "not configured": return qsTr("Not configured")
        case "not detected": return qsTr("Not detected")
        case "not installed": return qsTr("Not installed")
        case "not requested": return qsTr("Not requested")
        case "not run": return qsTr("Not run")
        case "optional": return qsTr("Optional")
        case "partial support": return qsTr("Partial support")
        case "paused": return qsTr("Paused")
        case "planned": return qsTr("Planned")
        case "previously measured": return qsTr("Previously measured")
        case "queued": return qsTr("Queued")
        case "ready": return qsTr("Ready")
        case "restored": return qsTr("Restored")
        case "kept": return qsTr("Kept")
        case "reverted": return qsTr("Reverted")
        case "pending": return qsTr("Pending")
        case "not applied": return qsTr("Not applied")
        case "running": return qsTr("Running")
        case "scan incomplete": return qsTr("Scan incomplete")
        case "scanning files": return qsTr("Scanning files")
        case "supported": return qsTr("Supported")
        case "testing samples": return qsTr("Testing samples")
        case "uncompressed": return qsTr("Uncompressed")
        case "unsupported": return qsTr("Unsupported")
        case "unavailable": return qsTr("Unavailable")
        case "library unavailable": return qsTr("Library unavailable")
        case "unknown": return qsTr("Unknown")
        case "validating path": return qsTr("Validating path")
        case "verification required": return qsTr("Verification required")
        case "waiting for authorization": return qsTr("Waiting for authorization")
        case "verified": return qsTr("Verified")
        case "very high": return qsTr("Very high")
        default: return original
        }
    }

    function compressionClassification(value) {
        switch (text(value).trim().toLowerCase()) {
        case "strongly_compressed": return qsTr("Strongly compressed")
        case "moderately_compressed": return qsTr("Moderately compressed")
        case "low_effect": return qsTr("Low effect")
        case "no_compression": return qsTr("No compression")
        case "shared_extents_blocked":
            return qsTr("Operation blocked by shared extents or snapshots")
        case "measurement_unavailable": return qsTr("Measurement unavailable")
        default: return qsTr("Measurement unavailable")
        }
    }

    // Footer and list text for a game whose card does not show a Btrfs measurement.
    function compressionEngine(filesystem, engine, state, missing) {
        const name = text(filesystem)
        if (name === "" || name.toLowerCase() === "unknown")
            return qsTr("Filesystem unknown")
        if (engine === "")
            return qsTr("%1 · no compression").arg(name)
        if (state === "error")
            return qsTr("%1 · tool check failed").arg(name)
        if (state === "missing") {
            const first = text(missing[0])
            return qsTr("%1 · missing %2").arg(name)
                .arg(missing.length > 1 ? first + " +" + (missing.length - 1) : first)
        }
        return qsTr("%1 · %2").arg(name).arg(engine === "btrfs" ? "zstd" : "SquashFS")
    }

    function updateStatus(value) {
        var original = text(value)
        switch (original) {
        case "Demo mode · update checks disabled":
            return qsTr("Demo mode · update checks disabled")
        case "Local-only mode · update checks disabled":
            return qsTr("Local-only mode · update checks disabled")
        case "Up to date":
            return qsTr("Up to date")
        default:
            return status(original)
        }
    }

    function scanMessage(value) {
        var original = text(value)
        var match
        switch (original) {
        case "Game library scan complete.":
            return qsTr("Game library scan complete.")
        case "Game library refresh queued":
            return qsTr("Game library refresh queued")
        case "Scanning configured game libraries…":
            return qsTr("Scanning game libraries…")
        case "No installed games were detected in configured launcher locations":
            return qsTr("No installed games found")
        case "Using safe demonstration data":
            return qsTr("Using safe demonstration data")
        case "Waiting to scan local Steam libraries":
            return qsTr("Waiting to scan local Steam libraries")
        case "Refreshing demonstration library":
            return qsTr("Refreshing demonstration library")
        case "Scanning local Steam libraries…":
            return qsTr("Scanning local Steam libraries…")
        case "Steam was not found in standard or configured locations":
            return qsTr("Steam was not found in standard or configured locations")
        case "Steam was found, but no installed games were detected":
            return qsTr("Steam was found, but no installed games were detected")
        default:
            break
        }

        match = original.match(/^Game library scan incomplete(?:: ([^·]+))?(?: · ([0-9]+) size scans unavailable)?$/)
        if (match)
            return qsTr("Game library scan incomplete")
                    + (match[1] ? ": " + match[1].trim() : "")
                    + (match[2] ? " · " + qsTr("%1 size scans unavailable").arg(match[2]) : "")
        match = original.match(/^Game library scan failed: (.+)$/)
        if (match)
            return qsTr("Game library scan failed: %1").arg(message(match[1]))
        match = original.match(/^Showing ([0-9]+) cached games while Steam is scanned$/)
        if (match)
            return qsTr("Showing %1 cached games while Steam is scanned").arg(match[1])
        match = original.match(/^Found ([0-9]+) games; calculating exact disk usage…$/)
        if (match)
            return qsTr("Found %1 games; calculating exact disk usage…").arg(match[1])
        match = original.match(/^Found ([0-9]+) games$/)
        if (match)
            return qsTr("Found %1 games").arg(match[1])
        match = original.match(/^Demo library ready · ([0-9]+) games$/)
        if (match)
            return qsTr("Demo library ready · %1 games").arg(match[1])
        match = original.match(/^Steam library ready · ([0-9]+) games · ([0-9]+) size scans unavailable$/)
        if (match)
            return qsTr("Steam library ready · %1 games · %2 size scans unavailable")
                    .arg(match[1]).arg(match[2])
        match = original.match(/^Steam library ready · ([0-9]+) games$/)
        if (match)
            return qsTr("Steam library ready · %1 games").arg(match[1])
        match = original.match(/^Steam library scan failed: (.+)$/)
        if (match)
            return qsTr("Steam library scan failed: %1").arg(message(match[1]))
        return original
    }

    function gameLabel(value) {
        var original = text(value)
        switch (original) {
        case "Steam library": return qsTr("Steam library")
        case "Unknown game": return qsTr("Unknown game")
        default: return original
        }
    }

    function taskLabel(value) {
        if (value === "Game analysis") return qsTr("Analysis")
        var original = text(value)
        var match
        switch (original) {
        case "Analysis": return qsTr("Analysis")
        case "Compression": return qsTr("Compression")
        case "Verification": return qsTr("Verification")
        case "Optimization": return qsTr("Optimization")
        case "Texture enhancement": return qsTr("Texture enhancement")
        case "Backup": return qsTr("Backup")
        case "Restore": return qsTr("Restore")
        case "Library scan": return qsTr("Library scan")
        case "Size calculation": return qsTr("Size calculation")
        case "Scan Steam libraries": return qsTr("Scan Steam libraries")
        case "Task": return qsTr("Task")
        default:
            break
        }
        match = original.match(/^Analyze (.+)$/)
        if (match)
            return qsTr("Analyze %1").arg(match[1])
        match = original.match(/^Calculate size: (.+)$/)
        if (match)
            return qsTr("Calculate size: %1").arg(match[1])
        match = original.match(/^Compress (.+) \((Fast|Balanced|Maximum|Auto)\)$/)
        if (match)
            return qsTr("Compress %1 (%2)").arg(match[1]).arg(profile(match[2]))
        match = original.match(/^Compress (.+)$/)
        if (match)
            return qsTr("Compress %1").arg(match[1])
        return original
    }

    function actionLabel(value) {
        var original = text(value)
        var match
        switch (original) {
        case "starting the library scan": return qsTr("starting the library scan")
        case "adding a manual demo game": return qsTr("adding a manual demo game")
        default:
            break
        }
        match = original.match(/^queuing analysis for (.+)$/)
        if (match)
            return qsTr("queuing analysis for %1").arg(match[1])
        match = original.match(/^queuing demo compression for (.+)$/)
        if (match)
            return qsTr("queuing demo compression for %1").arg(match[1])
        match = original.match(/^queuing compression for (.+)$/)
        if (match)
            return qsTr("queuing compression for %1").arg(match[1])
        match = original.match(/^saving setting (.+)$/)
        if (match)
            return qsTr("saving setting %1").arg(match[1])
        match = original.match(/^restoring demo backup (.+)$/)
        if (match)
            return qsTr("restoring demo backup %1").arg(match[1])
        match = original.match(/^deleting demo backup (.+)$/)
        if (match)
            return qsTr("deleting demo backup %1").arg(match[1])
        match = original.match(/^building launch preview for (.+)$/)
        if (match)
            return qsTr("building launch preview for %1").arg(match[1])
        match = original.match(/^loading optimization profile (.+)$/)
        if (match)
            return qsTr("loading optimization profile %1").arg(profile(match[1]))
        match = original.match(/^trying to (pause|resume|cancel) demo task (.+)$/)
        if (match) {
            var operation = match[1] === "pause" ? qsTr("pause")
                          : match[1] === "resume" ? qsTr("resume") : qsTr("cancel")
            return qsTr("trying to %1 demo task %2").arg(operation).arg(match[2])
        }
        return original
    }

    function decimal(value) {
        var point = Qt.locale().decimalPoint
        return point === "." ? String(value) : String(value).replace(/(\d)\.(\d)/g, "$1" + point + "$2")
    }

    // "one" / "few" (2-4, not 12-14) / "many", as Polish numerals require.
    function pluralForm(count) {
        var n = Math.abs(Number(count))
        if (n === 1) return 0
        if (Qt.locale().name.indexOf("pl") !== 0) return 1
        var tens = n % 100
        return n % 10 >= 2 && n % 10 <= 4 && (tens < 12 || tens > 14) ? 1 : 2
    }
    function games(count) {
        return [qsTr("%1 game", "one"), qsTr("%1 games", "few"), qsTr("%1 games", "many")][pluralForm(count)].arg(count)
    }
    function needsAttention(count) {
        return [qsTr("Needs attention", "one"), qsTr("Need attention", "few"), qsTr("Need attention", "many")][pluralForm(count)]
    }
    function gamesOf(shown, total) {
        return (Number(total) === 1 ? qsTr("%1 of %2 game") : qsTr("%1 of %2 games")).arg(shown).arg(total)
    }
    function cores(count) {
        return [qsTr("%1 core", "one"), qsTr("%1 cores", "few"), qsTr("%1 cores", "many")][pluralForm(count)].arg(count)
    }
    function threads(count) {
        return [qsTr("%1 thread", "one"), qsTr("%1 threads", "few"), qsTr("%1 threads", "many")][pluralForm(count)].arg(count)
    }

    function message(value) {
        var progressText = text(value)
        if (progressText.indexOf("Checking removal safety: ") === 0)
            return qsTr("Checking removal safety: %1").arg(progressText.substring(25))
        var original = text(value)
        if (original.indexOf("\n") >= 0)
            return original.split("\n").map(message).join("\n")
        var match
        match = original.match(/^(.+) detected on the host$/)
        if (match)
            return qsTr("%1 detected on the host").arg(match[1])
        match = original.match(/^(.+) was not detected on the host PATH$/)
        if (match)
            return qsTr("%1 was not detected on the host PATH").arg(match[1])
        match = original.match(/^The game will render at (\d+[×x]\d+) and display at (\d+[×x]\d+)$/)
        if (match)
            return qsTr("The game will render at %1 and display at %2").arg(match[1]).arg(match[2])
        switch (original) {
        case "Gamescope chooses the render and output size automatically": return qsTr("Gamescope chooses the render and output size automatically")
        case "The Steam installation of this game was not found": return qsTr("The Steam installation of this game was not found")
        case "HelixSR is installed in this game. Remove it on the HelixSR tab first": return qsTr("HelixSR is installed in this game. Remove it on the HelixSR tab first")
        case "Existing files are not managed by this installation; they are preserved": return qsTr("Existing files are not managed by this installation; they are preserved")
        case "Recording unavailable. VerseHUD requires Vulkan, DXVK or VKD3D and cannot record native OpenGL.": return qsTr("Recording unavailable. VerseHUD requires Vulkan, DXVK or VKD3D and cannot record native OpenGL.")
        case "Recording is disabled for games with anti-cheat.": return qsTr("Recording is disabled for games with anti-cheat.")
        case "The VerseHUD recording is damaged or incomplete.": return qsTr("The VerseHUD recording is damaged or incomplete.")
        case "Record both sessions with the same recorder.": return qsTr("Record both sessions with the same recorder.")
        case "Recording exceeded four hours.": return qsTr("Recording exceeded four hours.")
        case "No usable frames remain after trimming the recording.": return qsTr("No usable frames remain after trimming the recording.")
        case "Game process detected; VerseHUD records until the game exits": return qsTr("Game process detected; VerseHUD records until the game exits")
        case "Game exited; the recording is ready for processing": return qsTr("Game exited; the recording is ready for processing")
        case "Recording detected; waiting for runner completion": return qsTr("Recording detected; waiting for runner completion")
        case "Runner completion received; recording is ready for processing": return qsTr("Runner completion received; recording is ready for processing")
        case "VerseHUD recording": return qsTr("VerseHUD recording")
        case "Recording settings apply only to the game.": return qsTr("Recording settings apply only to the game.")
        case "Optimization profiles require a supported game": return qsTr("Optimization profiles require a supported game")
        case "Invalid Aqueous application matcher": return qsTr("Invalid Aqueous application matcher")
        case "Aqueous layout must be game or floating": return qsTr("Aqueous layout must be game or floating")
        case "HDR and VRR need Aqueous on the display itself; the nested window is SDR": return qsTr("HDR and VRR need Aqueous on the display itself; the nested window is SDR")
        case "Resolution must be empty or WxH": return qsTr("Resolution must be empty or WxH")
        case "Refresh rate needs a resolution and must be 1-1000 Hz": return qsTr("Refresh rate needs a resolution and must be 1-1000 Hz")
        case "Output scale must be 0.5-3.0": return qsTr("Output scale must be 0.5-3.0")
        case "Invalid output connector": return qsTr("Invalid output connector")
        case "Workspace must be a positive integer": return qsTr("Workspace must be a positive integer")
        case "Size must be native or WxH": return qsTr("Size must be native or WxH")
        case "Invalid scope profile": return qsTr("Invalid scope profile")
        case "Invalid scope selection": return qsTr("Invalid scope selection")
        case "Aqueous options must be a mapping": return qsTr("Aqueous options must be a mapping")
        case "Incomplete GameOpti rule markers; file left untouched": return qsTr("Incomplete GameOpti rule markers; file left untouched")
        case "frame generation is not set up: HelixSR Scaler installed for upscaling only": return qsTr("frame generation is not set up: HelixSR Scaler installed for upscaling only")
        case "HelixSR-FG files are missing or incomplete in this release": return qsTr("HelixSR-FG files are missing or incomplete in this release")
        case "HelixSR-FG files are incomplete. Reinstall HelixSR Scaler with HelixSR-FG.": return qsTr("HelixSR-FG files are incomplete. Reinstall HelixSR Scaler with HelixSR-FG.")
        case "HelixSR did not confirm the requested frame generation setup": return qsTr("HelixSR did not confirm the requested frame generation setup")
        case "HelixSR-FG is installed and selected in OptiScaler. Enable DLSS Frame Generation in the game.": return qsTr("HelixSR-FG is installed and selected in OptiScaler. Enable DLSS Frame Generation in the game.")
        case "HelixSR-FG files are installed. Select the provider in OptiScaler to use them.": return qsTr("HelixSR-FG files are installed. Select the provider in OptiScaler to use them.")
        case "Frame generation needs a DirectX 12 game with DLSS Frame Generation; in this game AMD FSR or XeSS frame generation can be picked in HelixSR Scaler's menu (Insert)": return qsTr("Frame generation needs a DirectX 12 game with DLSS Frame Generation; in this game AMD FSR or XeSS frame generation can be picked in HelixSR Scaler's menu (Insert)")
        case "Heroic Flatpak cannot be checked from here": return qsTr("Heroic Flatpak cannot be checked from here")
        case "Lutris Flatpak cannot be checked from here": return qsTr("Lutris Flatpak cannot be checked from here")
        case "Preliminary recommendation - game measurement required":
            return qsTr("Preliminary recommendation - game measurement required")
        case "Recommendation uses saved session measurements":
            return qsTr("Recommendation uses saved session measurements")
        case "No saved session measurements": return qsTr("No saved session measurements")
        case "Saved session measurements are available": return qsTr("Saved session measurements are available")
        case "A safe preliminary profile was used": return qsTr("A safe preliminary profile was used")
        case "Competitive profile follows the display refresh rate": return qsTr("Competitive profile follows the display refresh rate")
        case "Fast action favors responsive but bounded frame rate": return qsTr("Fast action favors responsive but bounded frame rate")
        case "A stable 60 FPS is a conservative starting point for this category": return qsTr("A stable 60 FPS is a conservative starting point for this category")
        case "Stability is preferred over maximum frame rate": return qsTr("Stability is preferred over maximum frame rate")
        case "Unknown category keeps a non-aggressive baseline": return qsTr("Unknown category keeps a non-aggressive baseline")
        case "User goal prioritizes low latency": return qsTr("User goal prioritizes low latency")
        case "User goal limits load and avoids an aggressive system profile": return qsTr("User goal limits load and avoids an aggressive system profile")
        case "User goal prioritizes image quality over maximum FPS": return qsTr("User goal prioritizes image quality over maximum FPS")
        case "gamemoderun or gamemoded is not installed": return qsTr("gamemoderun or gamemoded is not installed")
        case "GameMode is installed, but its service is unavailable": return qsTr("GameMode is installed, but its service is unavailable")
        case "GameMode is available (service diagnostic passed)": return qsTr("GameMode is available (service diagnostic passed)")
        case "Gamescope is unavailable. GameOpti launches without a compositor wrapper.": return qsTr("Gamescope is unavailable. GameOpti launches without a compositor wrapper.")
        case "Aqueous needs an available installation, a parent display and the native Steam runner. GameOpti launches without a compositor wrapper.": return qsTr("Aqueous needs an available installation, a parent display and the native Steam runner. GameOpti launches without a compositor wrapper.")
        case "gamescope is not installed": return qsTr("gamescope is not installed")
        case "Gamescope is available": return qsTr("Gamescope is available")
        case "gamescope --help failed": return qsTr("gamescope --help failed")
        case "Done": return qsTr("Done")
        case "Manual game entries are available only in Demo mode":
            return qsTr("Manual game entries are available only in Demo mode")
        case "The selected game could not be found":
            return qsTr("The selected game could not be found")
        case "Select a game before opening its details":
            return qsTr("Select a game before opening its details")
        case "Game analysis is not implemented yet":
            return qsTr("Game analysis is not implemented yet")
        case "Btrfs compression is not implemented yet":
            return qsTr("Btrfs compression is not implemented yet")
        case "Setting saved locally":
            return qsTr("Setting saved locally")
        case "Steam locations were saved and will apply after restart":
            return qsTr("Steam locations were saved and will apply after restart")
        case "Backup restore is not implemented yet":
            return qsTr("Backup restore is not implemented yet")
        case "Backup deletion is not implemented yet":
            return qsTr("Backup deletion is not implemented yet")
        case "Demo backup removed from the in-memory list":
            return qsTr("Demo backup removed from the in-memory list")
        case "Steam library scan failed; cached games remain available":
            return qsTr("Steam library scan failed; cached games remain available")
        case "Remove this library from Steam before forgetting its cache":
            return qsTr("Remove this library from Steam before forgetting its cache")
        case "The library path still exists and cannot be forgotten safely":
            return qsTr("The library path still exists and cannot be forgotten safely")
        case "A task for this library is still active":
            return qsTr("A task for this library is still active")
        case "Library cache was forgotten":
            return qsTr("Library cache was forgotten")
        case "Local settings could not be loaded; safe defaults are active":
            return qsTr("Local settings could not be loaded; safe defaults are active")
        case "System information is temporarily unavailable":
            return qsTr("System information is temporarily unavailable")
        case "The demo task queue could not be updated":
            return qsTr("The demo task queue could not be updated")
        case "The task list could not be updated":
            return qsTr("The task list could not be updated")
        case "Exact compsize measurement was not requested; savings are not measured":
            return qsTr("Exact compsize measurement was not requested; savings are not measured")
        case "Waiting for authorization to measure compression":
            return qsTr("Waiting for authorization to measure compression")
        case "unknown provider error":
            return qsTr("unknown provider error")
        case "directory changed or could not be read completely":
            return qsTr("directory changed or could not be read completely")
        case "directory could not be read":
            return qsTr("directory could not be read")
        case "Select an available game first":
            return qsTr("Select an available game first")
        case "The selected entry is not a Steam game":
            return qsTr("The selected entry is not a Steam game")
        case "Invalid Steam AppID":
            return qsTr("Invalid Steam AppID")
        case "Game installation directory not found":
            return qsTr("Game installation directory not found")
        case "Flatpak executable not found":
            return qsTr("Flatpak executable not found")
        case "Steam executable not found":
            return qsTr("Steam executable not found")
        case "Compression is available in the next implementation stage":
            return qsTr("Compression is available in the next implementation stage")
        case "A read-only analysis cannot be paused; it can be cancelled":
            return qsTr("A read-only analysis cannot be paused; it can be cancelled")
        case "A read-only analysis cannot be resumed":
            return qsTr("A read-only analysis cannot be resumed")
        case "Compression analysis was cancelled":
            return qsTr("Compression analysis was cancelled")
        case "The game path does not exist.":
            return qsTr("The game path does not exist.")
        case "A symbolic link cannot be used as the analysis root.":
            return qsTr("A symbolic link cannot be used as the analysis root.")
        case "The game path is not a directory.":
            return qsTr("The game path is not a directory.")
        case "The file scan reached its time limit; totals are partial.":
            return qsTr("The file scan reached its time limit; totals are partial.")
        case "The game appears to be running; future writes must wait.":
            return qsTr("The game appears to be running; future writes must wait.")
        case "Sampling was skipped because the analysis time limit expired.":
            return qsTr("Sampling was skipped because the analysis time limit expired.")
        case "The game directory is not writable by the current user.":
            return qsTr("The game directory is not writable by the current user.")
        case "The sample test stopped at its time limit.":
            return qsTr("The sample test stopped at its time limit.")
        case "ZSTD sampling support is unavailable; no numeric savings estimate was generated.":
            return qsTr("ZSTD sampling support is unavailable; no numeric savings estimate was generated.")
        case "Exact compsize measurement is unavailable because the optional privileged host component is not installed":
            return qsTr("Exact compsize measurement is unavailable because the optional privileged host component is not installed")
        case "compsize measurement is unavailable":
        case "Privileged compsize measurement is unavailable":
            return qsTr("Privileged compsize measurement is unavailable")
        case "compsize not installed":
            return qsTr("compsize not installed")
        case "compsize returned an unrecognized report":
            return qsTr("compsize returned an unrecognized report")
        case "Measured with compsize":
            return qsTr("Measured with compsize")
        case "Not run":
            return qsTr("Not run")
        case "Not run on a non-Btrfs filesystem":
            return qsTr("Not run on a non-Btrfs filesystem")
        case "Btrfs compression tools unavailable":
            return qsTr("Btrfs compression tools unavailable")
        case "The analysis report does not match this game path":
            return qsTr("The analysis report does not match this game path")
        case "The analyzed game path is unavailable":
            return qsTr("The analyzed game path is unavailable")
        case "A complete analysis is required":
            return qsTr("A complete analysis is required")
        case "The game is not on a verified Btrfs filesystem":
            return qsTr("The game is not on a verified Btrfs filesystem")
        case "The game directory is not writable":
            return qsTr("The game directory is not writable")
        case "The downloaded release is missing HelixSR Scaler.":
            return qsTr("The downloaded release is missing HelixSR Scaler.")
        case "Build the HLX DLSS network before applying HelixSR Scaler.":
            return qsTr("Build the HLX DLSS network before applying HelixSR Scaler.")
        case "Build the FSR drop-in before applying it to the game.":
            return qsTr("Build the FSR drop-in before applying it to the game.")
        case "An FSR file is in a folder GameOpti cannot write to":
            return qsTr("An FSR file is in a folder GameOpti cannot write to")
        case "The game is currently running":
            return qsTr("The game is currently running")
        case "Steam is currently installing or updating this game":
            return qsTr("Steam is currently installing or updating this game")
        case "Another write task is active for this game":
            return qsTr("Another write task is active for this game")
        case "Shared Btrfs extents were detected; recompression is blocked because defragmentation would break reflink sharing":
            return qsTr("Shared Btrfs extents were detected; recompression is blocked because defragmentation would break reflink sharing")
        case "Shared-extent risk could not be measured reliably; operation is blocked (fail closed)":
            return qsTr("Shared-extent risk could not be measured reliably; operation is blocked (fail closed)")
        case "The file plan could not be built completely":
            return qsTr("The file plan could not be built completely")
        case "Available Btrfs space could not be measured":
            return qsTr("Available Btrfs space could not be measured")
        case "Only verified Steam installations are supported":
            return qsTr("Only verified Steam installations are supported")
        case "The Steam library is unavailable":
            return qsTr("The Steam library is unavailable")
        case "The game model is not on Btrfs":
            return qsTr("The game model is not on Btrfs")
        case "Explicit confirmation is required":
            return qsTr("Explicit confirmation is required")
        case "The game path changed after planning":
            return qsTr("The game path changed after planning")
        case "The Steam manifest path does not match this library":
            return qsTr("The Steam manifest path does not match this library")
        case "Unknown compression plan":
            return qsTr("Unknown compression plan")
        case "Final verification failed":
            return qsTr("Final verification failed")
        case "Review and confirm the compression plan before starting":
            return qsTr("Review and confirm the compression plan before starting")
        case "This game update was ignored":
            return qsTr("This game update was ignored")
        case "The compression plan is no longer available":
            return qsTr("The compression plan is no longer available")
        case "The game library is unavailable":
            return qsTr("The game library is unavailable")
        case "Compression state requires verification after an interrupted operation":
            return qsTr("Compression state requires verification after an interrupted operation")
        case "Automatic recording is not available for Lutris games yet. Record the game in the VerseHUD application and use Import recording":
            return qsTr("Automatic recording is not available for Lutris games yet. Record the game in the VerseHUD application and use Import recording")
        case "Record a comparison or revert the pending Automatic Optimization test first": return qsTr("Record a comparison or revert the pending Automatic Optimization test first")
        case "Record a comparison or revert the pending setting test first": return qsTr("Record a comparison or revert the pending setting test first")
        case "Baseline recording requires an available game": return qsTr("Baseline recording requires an available game")
        case "Install GameOpti Runner first": return qsTr("Install GameOpti Runner first")
        case "DLSS and FSR cannot be enabled together": return qsTr("DLSS and FSR cannot be enabled together")
        case "Record a baseline before the comparison": return qsTr("Record a baseline before the comparison")
        case "No optimization change is pending comparison": return qsTr("No optimization change is pending comparison")
        case "A comparison has already been saved for this settings bundle": return qsTr("A comparison has already been saved for this settings bundle")
        case "Record a representative baseline before applying a setting test": return qsTr("Record a representative baseline before applying a setting test")
        case "Record a new representative baseline after the graphics settings change": return qsTr("Record a new representative baseline after the graphics settings change")
        case "HelixSR does not list this GPU.": return qsTr("HelixSR does not list this GPU.")
        case "HelixSR's test GPU: every upscaler is tested.": return qsTr("HelixSR's test GPU: every upscaler is tested.")
        case "This card has NVIDIA DLSS. HelixSR is made for cards without it.": return qsTr("This card has NVIDIA DLSS. HelixSR is made for cards without it.")
        case "Expected to work: HLX DLSS, Preset K and HLX FSR 4 (no HLX FSR 4 Full).": return qsTr("Expected to work: HLX DLSS, Preset K and HLX FSR 4 (no HLX FSR 4 Full).")
        case "Expected to work on the 32-bit path: HLX DLSS and HLX FSR 4 only.": return qsTr("Expected to work on the 32-bit path: HLX DLSS and HLX FSR 4 only.")
        case "Should work: HLX DLSS, Preset K and HLX FSR 4. Not tested by HelixSR.": return qsTr("Should work: HLX DLSS, Preset K and HLX FSR 4. Not tested by HelixSR.")
        case "RDNA 1: every upscaler is expected to work. Not tested by HelixSR.": return qsTr("RDNA 1: every upscaler is expected to work. Not tested by HelixSR.")
        case "RDNA 2: every upscaler is expected to work, with 8-bit paths. Not tested by HelixSR.": return qsTr("RDNA 2: every upscaler is expected to work, with 8-bit paths. Not tested by HelixSR.")
        case "RDNA 3 or newer: may work; HLX FSR 4 Full is expected on RDNA 3. These cards also run AMD's own FSR 4.": return qsTr("RDNA 3 or newer: may work; HLX FSR 4 Full is expected on RDNA 3. These cards also run AMD's own FSR 4.")
        case "Experimental: HLX DLSS and HLX FSR 4 only.": return qsTr("Experimental: HLX DLSS and HLX FSR 4 only.")
        case "Recording cancelled":
            return qsTr("Recording cancelled")
        case "No measurement is running for this game":
            return qsTr("No measurement is running for this game")
        case "GameOpti cannot see running games here, so it could not tell when the game ends":
            return qsTr("GameOpti cannot see running games here, so it could not tell when the game ends")
        case "A comparison recording is already active for this game": return qsTr("A comparison recording is already active for this game")
        case "The current measurement is being saved.": return qsTr("The current measurement is being saved.")
        case "Finish the game session first. The measurement saves automatically.": return qsTr("Finish the game session first. The measurement saves automatically.")
        case "Finish the game session first, then launch the comparison.": return qsTr("Finish the game session first, then launch the comparison.")
        case "Comparison measurement saved": return qsTr("Comparison measurement saved")
        case "A baseline recording is already active for this game":
            return qsTr("A baseline recording is already active for this game")
        case "Could not reach GitHub. Check the internet connection and try again":
            return qsTr("Could not reach GitHub. Check the internet connection and try again")
        case "GitHub did not list any Nightly build right now; the installation was not changed. Try again in a few minutes":
            return qsTr("GitHub did not list any Nightly build right now; the installation was not changed. Try again in a few minutes")
        case "DLSS Enabler is active for this game; switch back to OptiScaler first":
            return qsTr("DLSS Enabler is active for this game; switch back to OptiScaler first")
        case "Use the DLSS Enabler switch; it installs files and keeps OptiScaler restorable":
            return qsTr("Use the DLSS Enabler switch; it installs files and keeps OptiScaler restorable")
        case "GitHub did not list any Stable release right now; the installation was not changed. Try again in a few minutes":
            return qsTr("GitHub did not list any Stable release right now; the installation was not changed. Try again in a few minutes")
        case "Confirm replacing the listed files to continue":
            return qsTr("Confirm replacing the listed files to continue")
        case "The game was moved to another Steam library. Confirm the new location before changing OptiScaler files":
            return qsTr("The game was moved to another Steam library. Confirm the new location before changing OptiScaler files")
        case "The OptiScaler installation is inconsistent: the recorded files were not found in the current game directory. Nothing was changed":
            return qsTr("The OptiScaler installation is inconsistent: the recorded files were not found in the current game directory. Nothing was changed")
        case "The game was moved to another Steam library; confirm the new location":
            return qsTr("The game was moved to another Steam library; confirm the new location")
        case "Inconsistent installation: recorded files are missing in the current game directory":
            return qsTr("Inconsistent installation: recorded files are missing in the current game directory")
        case "The game directory is not writable. In Flatpak, grant access to this Steam library, then try again":
            return qsTr("The game directory is not writable. In Flatpak, grant access to this Steam library, then try again")
        case "game directory is unavailable":
            return qsTr("game directory is unavailable")
        case "OptiScaler requires a Windows game executable running through Wine or Proton":
            return qsTr("OptiScaler requires a Windows game executable running through Wine or Proton")
        case "The game directory is not writable. In Flatpak, grant access to this game library, then try again":
            return qsTr("The game directory is not writable. In Flatpak, grant access to this game library, then try again")
        case "Anti-cheat files were detected; automatic installation is blocked":
            return qsTr("Anti-cheat files were detected; automatic installation is blocked")
        case "Checking official release": return qsTr("Checking official release")
        case "Downloading official release": return qsTr("Downloading official release")
        case "Checking removal safety": return qsTr("Checking removal safety")
        case "Cancelling": return qsTr("Cancelling")
        case "Verifying and extracting release": return qsTr("Verifying and extracting release")
        case "Verifying installation": return qsTr("Verifying installation")
        case "Creating backups": return qsTr("Creating backups")
        case "Installing files": return qsTr("Installing files")
        case "A game file or directory is not accessible":
            return qsTr("A game file or directory is not accessible")
        case "Checking OptiScaler took too long":
            return qsTr("Checking OptiScaler took too long")
        case "The installation can only be relocated when every recorded file matches in the new game directory":
            return qsTr("The installation can only be relocated when every recorded file matches in the new game directory")
        case "conflicting files require confirmation":
            return qsTr("conflicting files require confirmation")
        case "select a local OptiScaler archive":
            return qsTr("select a local OptiScaler archive")
        case "this 7z archive uses BCJ2 and the bundled extractor is unavailable":
            return qsTr("this 7z archive uses BCJ2 and the bundled extractor is unavailable")
        case "Check the official OptiScaler release before creating an installation plan":
            return qsTr("Check the official OptiScaler release before creating an installation plan")
        case "Check the official OptiScaler release before installation":
            return qsTr("Check the official OptiScaler release before installation")
        case "Select an available Steam game first":
            return qsTr("Select an available Steam game first")
        case "OptiScaler is not installed":
            return qsTr("OptiScaler is not installed")
        case "A Steam update is currently active":
            return qsTr("A Steam update is currently active")
        case "OptiScaler operation cancelled":
            return qsTr("OptiScaler operation cancelled")
        case "OptiScaler is not installed for this game":
            return qsTr("OptiScaler is not installed for this game")
        case "OptiScaler operation was cancelled":
            return qsTr("OptiScaler operation was cancelled")
        case "An OptiScaler task for this game is already active":
            return qsTr("An OptiScaler task for this game is already active")
        case "Game settings": return qsTr("Game settings")
        case "System": return qsTr("System")
        case "Processor-bound": return qsTr("Processor-bound")
        case "Graphics card-bound": return qsTr("Graphics card-bound")
        case "Video memory pressure": return qsTr("Video memory pressure")
        case "System memory pressure": return qsTr("System memory pressure")
        case "Uneven frame pacing": return qsTr("Uneven frame pacing")
        case "Graphics card thermal limit": return qsTr("Graphics card thermal limit")
        case "Graphics card power limit": return qsTr("Graphics card power limit")
        case "FPS limit": return qsTr("FPS limit")
        case "Steadier frame delivery; average FPS will not rise above the limit": return qsTr("Steadier frame delivery; average FPS will not rise above the limit")
        case "The recording has no stable frame rate to derive a limit from": return qsTr("The recording has no stable frame rate to derive a limit from")
        case "A frame limit already appears to be active; do not add a second one": return qsTr("A frame limit already appears to be active; do not add a second one")
        case "A frame limit is already set in your launch configuration; do not add a second one": return qsTr("A frame limit is already set in your launch configuration; do not add a second one")
        case "A Gamescope refresh or frame limit is already set; do not add a second one": return qsTr("A Gamescope refresh or frame limit is already set; do not add a second one")
        case "Set the limit in the game menu; Gamescope is not active for this game": return qsTr("Set the limit in the game menu; Gamescope is not active for this game")
        case "The game already has a limit at or below this value": return qsTr("The game already has a limit at or below this value")
        case "Smart GPU Scope CPU priority": return qsTr("Smart GPU Scope CPU priority")
        case "Background applications compete with the game for the busy processor": return qsTr("Background applications compete with the game for the busy processor")
        case "The game gets a larger CPU share when opted-in background apps compete; no effect without them": return qsTr("The game gets a larger CPU share when opted-in background apps compete; no effect without them")
        case "The launcher Flatpak cannot reach the host systemd scope": return qsTr("The launcher Flatpak cannot reach the host systemd scope")
        case "Open the GPU memory card to check that resource control is available": return qsTr("Open the GPU memory card to check that resource control is available")
        case "Smart GPU Scope resource control is already enabled": return qsTr("Smart GPU Scope resource control is already enabled")
        case "The processor limits the frame rate": return qsTr("The processor limits the frame rate")
        case "Already enabled for this game": return qsTr("Already enabled for this game")
        case "Already enabled": return qsTr("Already enabled")
        case "Requests performance CPU scheduling while the game runs": return qsTr("Requests performance CPU scheduling while the game runs")
        case "A limit the processor can hold reduces swings in frame time": return qsTr("A limit the processor can hold reduces swings in frame time")
        case "Lower processor-heavy settings": return qsTr("Lower processor-heavy settings")
        case "Use the settings plan under Settings analysis; crowd and detail distance cost processor time": return qsTr("Use the settings plan under Settings analysis; crowd and detail distance cost processor time")
        case "Proton synchronization (ntsync/fsync)": return qsTr("Proton synchronization (ntsync/fsync)")
        case "Leave it at the Proton default. The ntsync override stays a manual Proton Tweaks choice": return qsTr("Leave it at the Proton default. The ntsync override stays a manual Proton Tweaks choice")
        case "The graphics card is fully loaded": return qsTr("The graphics card is fully loaded")
        case "Rendering fewer pixels reduces graphics card load": return qsTr("Rendering fewer pixels reduces graphics card load")
        case "Higher frame rate is likely; image becomes softer": return qsTr("Higher frame rate is likely; image becomes softer")
        case "Gamescope FSR upscaling": return qsTr("Gamescope FSR upscaling")
        case "The OptiScaler state could not be read; check Upscaling and effects": return qsTr("The OptiScaler state could not be read; check Upscaling and effects")
        case "OptiScaler is installed for this game; do not stack Gamescope FSR on it": return qsTr("OptiScaler is installed for this game; do not stack Gamescope FSR on it")
        case "OptiScaler upscaling": return qsTr("OptiScaler upscaling")
        case "In-game upscaling or OptiScaler": return qsTr("In-game upscaling or OptiScaler")
        case "Choose one upscaler under Upscaling and effects or in the game menu": return qsTr("Choose one upscaler under Upscaling and effects or in the game menu")
        case "Performance settings goal": return qsTr("Performance settings goal")
        case "Use the Performance goal of the settings plan to lower the costliest graphics options": return qsTr("Use the Performance goal of the settings plan to lower the costliest graphics options")
        case "Stutters coincided with full video memory": return qsTr("Stutters coincided with full video memory")
        case "GPU memory protection (dmem.low)": return qsTr("GPU memory protection (dmem.low)")
        case "Other applications are less likely to push the game's video memory out": return qsTr("Other applications are less likely to push the game's video memory out")
        case "vkd3d no_upload_hvv": return qsTr("vkd3d no_upload_hvv")
        case "Frees video memory used by upload buffers; frame rate may change either way": return qsTr("Frees video memory used by upload buffers; frame rate may change either way")
        case "Lower texture quality": return qsTr("Lower texture quality")
        case "Use the settings plan; lower textures need less video memory": return qsTr("Use the settings plan; lower textures need less video memory")
        case "GPU memory protection setup": return qsTr("GPU memory protection setup")
        case "Host preparation needs administrator rights and is done on the GPU memory card": return qsTr("Host preparation needs administrator rights and is done on the GPU memory card")
        case "Close background applications": return qsTr("Close background applications")
        case "System memory was nearly full and swap grew": return qsTr("System memory was nearly full and swap grew")
        case "Fewer pauses while memory is reclaimed": return qsTr("Fewer pauses while memory is reclaimed")
        case "Frame times were uneven": return qsTr("Frame times were uneven")
        case "Variable refresh rate and present mode": return qsTr("Variable refresh rate and present mode")
        case "If the monitor supports VRR, enable it; otherwise try the game's V-Sync setting": return qsTr("If the monitor supports VRR, enable it; otherwise try the game's V-Sync setting")
        case "Warm up the shader cache": return qsTr("Warm up the shader cache")
        case "Repeat the same scene; first-run shader compilation stutters usually fade": return qsTr("Repeat the same scene; first-run shader compilation stutters usually fade")
        case "Compositor settings": return qsTr("Compositor settings")
        case "GameOpti does not change the compositor automatically": return qsTr("GameOpti does not change the compositor automatically")
        case "The graphics card reported a thermal limit": return qsTr("The graphics card reported a thermal limit")
        case "The graphics card reported a power limit": return qsTr("The graphics card reported a power limit")
        case "Check cooling and airflow": return qsTr("Check cooling and airflow")
        case "Check the power profile": return qsTr("Check the power profile")
        case "GameOpti changes no voltage, fan or power setting; review these manually": return qsTr("GameOpti changes no voltage, fan or power setting; review these manually")
        case "Not verified for this launcher": return qsTr("Not verified for this launcher")
        case "Record a VerseHUD baseline to apply and verify launch changes": return qsTr("Record a VerseHUD baseline to apply and verify launch changes")
        case "Select at least one launch change": return qsTr("Select at least one launch change")
        case "Measure the FPS limit on its own; it would hide the gain from graphics settings": return qsTr("Measure the FPS limit on its own; it would hide the gain from graphics settings")
        case "The plan changed. Review it before applying.": return qsTr("The plan changed. Review it before applying.")
        case "A settings plan is available.": return qsTr("A settings plan is available.")
        case "Configuration files were invalid or unsupported.": return qsTr("Configuration files were invalid or unsupported.")
        case "No safely modifiable settings were found.": return qsTr("No safely modifiable settings were found.")
        case "No supported existing configuration file was found.": return qsTr("No supported existing configuration file was found.")
        case "A representative baseline is required before recommending a settings change.": return qsTr("A representative baseline is required before recommending a settings change.")
        case "The saved baseline is not representative enough for measured settings recommendations.": return qsTr("The saved baseline is not representative enough for measured settings recommendations.")
        case "No changes needed": return qsTr("No changes needed")
        case "No supported changes meet this settings goal.": return qsTr("No supported changes meet this settings goal.")
        case "Turns off a visual effect because you asked to; do not expect a higher frame rate": return qsTr("Turns off a visual effect because you asked to; do not expect a higher frame rate")
        case "The selected setting is not safely editable": return qsTr("The selected setting is not safely editable")
        case "The config changed after analysis": return qsTr("The config changed after analysis")
        case "The config changed while it was being saved": return qsTr("The config changed while it was being saved")
        case "Some tested settings were already restored in the game. Revert the settings bundle and record a new baseline.": return qsTr("Some tested settings were already restored in the game. Revert the settings bundle and record a new baseline.")
        case "MangoHud log is not a supported file": return qsTr("MangoHud log is not a supported file")
        case "MangoHud log header was not found": return qsTr("MangoHud log header was not found")
        case "MangoHud log contains no performance samples": return qsTr("MangoHud log contains no performance samples")
        case "MangoHud log contains no frametime samples": return qsTr("MangoHud log contains no frametime samples")
        case "Game is unavailable": return qsTr("Game is unavailable")
        case "The config file was moved": return qsTr("The config file was moved")
        case "The config was changed outside GameOpti": return qsTr("The config was changed outside GameOpti")
        case "The settings transaction could not restore every config file": return qsTr("The settings transaction could not restore every config file")
        case "Optimization backup hash verification failed": return qsTr("Optimization backup hash verification failed")
        case "The settings plan changed. Review it before applying.": return qsTr("The settings plan changed. Review it before applying.")
        case "Finish the current comparison cycle before applying another change": return qsTr("Finish the current comparison cycle before applying another change")
        case "The game is running": return qsTr("The game is running")
        case "Steam is updating the game": return qsTr("Steam is updating the game")
        case "Wait for the current measurement to finish": return qsTr("Wait for the current measurement to finish")
        case "Record a comparison to verify this settings bundle": return qsTr("Record a comparison to verify this settings bundle")
        case "Config path is outside the game or its Proton prefix": return qsTr("Config path is outside the game or its Proton prefix")
        case "Config symlinks are not modified": return qsTr("Config symlinks are not modified")
        case "Selected the most active stable contiguous frametime segment": return qsTr("Selected the most active stable contiguous frametime segment")
        case "No stable contiguous measurement window was found": return qsTr("No stable contiguous measurement window was found")
        case "Multiple equally active rendering regimes had incompatible frametimes": return qsTr("Multiple equally active rendering regimes had incompatible frametimes")
        case "A stable segment could not be selected because sample timestamps are missing": return qsTr("A stable segment could not be selected because sample timestamps are missing")
        case "A stable segment could not be selected because sample timestamps are not continuous": return qsTr("A stable segment could not be selected because sample timestamps are not continuous")
        case "The recorded session was shorter than 10 seconds": return qsTr("The recorded session was shorter than 10 seconds")
        case "Fewer than 100 performance samples were recorded": return qsTr("Fewer than 100 performance samples were recorded")
        case "The processor was also heavily loaded, so it may limit performance too.": return qsTr("The processor was also heavily loaded, so it may limit performance too.")
        case "Average FPS": return qsTr("Average FPS")
        case "1% low": return qsTr("1% low")
        case "95th percentile frametime": return qsTr("95th percentile frametime")
        case "99th percentile frametime": return qsTr("99th percentile frametime")
        case "GPU usage": return qsTr("GPU usage")
        case "VRAM usage": return qsTr("VRAM usage")
        case "Detected Unreal config and measured VRAM pressure": return qsTr("Detected Unreal config and measured VRAM pressure")
        default:
            break
        }
        match = original.match(/^Manual change detected in the game settings: (.*)\. Automatic revert is paused and the settings file was not changed\. Record a new baseline\.$/)
        if (match)
            return qsTr("Manual change detected in the game settings: %1. Automatic revert is paused and the settings file was not changed. Record a new baseline.").arg(match[1])
        match = original.match(/^99th percentile frametime was ([0-9.,]+) ms versus a ([0-9.,]+) ms average$/)
        if (match)
            return qsTr("99th percentile frametime was %1 ms versus a %2 ms average").arg(match[1]).arg(match[2])
        match = original.match(/^1% low was ([0-9.,]+) FPS versus a ([0-9.,]+) FPS average$/)
        if (match)
            return qsTr("1% low was %1 FPS versus a %2 FPS average").arg(match[1]).arg(match[2])
        match = original.match(/^Only ([0-9.,]+)% of samples belonged to the selected stable segment$/)
        if (match)
            return qsTr("Only %1% of samples belonged to the selected stable segment").arg(match[1])
        match = original.match(/^Excluded ([0-9]+) samples from other or unstable rendering regimes$/)
        if (match)
            return qsTr("Excluded %1 samples from other or unstable rendering regimes").arg(match[1])
        match = original.match(/^Manual change detected in the game settings: (.+)\. Automatic revert is paused and the settings file was not changed\. Record a new baseline\.$/)
        if (match)
            return qsTr("Manual change detected in the game settings: %1. Automatic revert is paused and the settings file was not changed. Record a new baseline.").arg(match[1])
        match = original.match(/^(CPU|GPU|RAM|VRAM) utilization was not present in the MangoHud log$/)
        if (match)
            return qsTr("%1 utilization was not present in the MangoHud log").arg(match[1])
        match = original.match(/^(.+) already limits frames in your launch configuration$/)
        if (match)
            return qsTr("%1 already limits frames in your launch configuration").arg(match[1])
        // OptiScaler (backend reasons with a variable part).
        match = original.match(/^(\S+) is not available in the (\S+) Flatpak environment \(runtime (.+)\)$/)
        if (match)
            return qsTr("%1 is not available in the %2 Flatpak environment (runtime %3)").arg(match[1]).arg(match[2]).arg(match[3])
        match = original.match(/^(\S+) is missing in the (\S+) Flatpak environment$/)
        if (match)
            return qsTr("%1 is missing in the %2 Flatpak environment").arg(match[1]).arg(match[2])
        match = original.match(/^(\S+) is available in the launcher sandbox$/)
        if (match)
            return qsTr("%1 is available in the launcher sandbox").arg(match[1])
        match = original.match(/^(\S+) is installed; restart the launcher so the running instance sees it$/)
        if (match)
            return qsTr("%1 is installed; restart the launcher so the running instance sees it").arg(match[1])
        match = original.match(/^(\S+) was installed, but the launcher sandbox still does not provide it$/)
        if (match)
            return qsTr("%1 was installed, but the launcher sandbox still does not provide it").arg(match[1])
        match = original.match(/^The launcher runtime changed \((\S+) -> (\S+)\); (\S+) was not installed\. Check again to get the matching extension$/)
        if (match)
            return qsTr("The launcher runtime changed (%1 -> %2); %3 was not installed. Check again to get the matching extension").arg(match[1]).arg(match[2]).arg(match[3])
        match = original.match(/^Installing (\S+)$/)
        if (match)
            return qsTr("Installing %1").arg(match[1])
        if (original === "Authorization was denied or cancelled; nothing was installed")
            return qsTr("Authorization was denied or cancelled; nothing was installed")
        if (original === "The Flatpak remote could not be reached; check the network connection")
            return qsTr("The Flatpak remote could not be reached; check the network connection")
        if (original === "The Flatpak remote does not provide this extension")
            return qsTr("The Flatpak remote does not provide this extension")
        if (original === "Gamescope cannot reach the game inside the UMU container of the Heroic Flatpak; GameOpti turns on Heroic's Disable UMU option for this game while Gamescope is used (Proton runs without the Steam Runtime container and UMU game fixes)")
            return qsTr("Gamescope cannot reach the game inside the UMU container of the Heroic Flatpak; GameOpti turns on Heroic's Disable UMU option for this game while Gamescope is used (Proton runs without the Steam Runtime container and UMU game fixes)")
        match = original.match(/^Could not save optimization profile: ([\s\S]+)$/)
        if (match)
            return qsTr("Could not save optimization profile. %1").arg(message(match[1]))
        match = original.match(/^Invalid Aqueous ([A-Za-z_]+)$/)
                || original.match(/^(fullscreen|vrr|hdr|keepRender|xwayland) must be boolean$/)
        if (match)
            return qsTr("Invalid value for Aqueous setting %1").arg(match[1])
        match = original.match(/^Close (\S+) first; GameOpti starts it for the measurement$/)
        if (match)
            return qsTr("Close %1 first; GameOpti starts it for the measurement").arg(match[1])
        match = original.match(/^The game did not start within (\d+) seconds after (\S+) was opened$/)
        if (match)
            return qsTr("The game did not start within %1 seconds after %2 was opened").arg(match[1]).arg(match[2])
        match = original.match(/^Checking the (\S+) Flatpak sandbox; try again in a moment$/)
        if (match)
            return qsTr("Checking the %1 Flatpak sandbox; try again in a moment").arg(match[1])
        match = original.match(/^GitHub API rate limit reached; try again in ([0-9]+) min$/)
        if (match)
            return qsTr("GitHub API rate limit reached; try again in %1 min").arg(match[1])
        match = original.match(/^Downloading the official OptiScaler release failed: (.+)$/)
        if (match)
            return qsTr("Downloading the official OptiScaler release failed: %1").arg(match[1])
        match = original.match(/^A game file or directory is not accessible: (.+)$/)
        if (match)
            return qsTr("A game file or directory is not accessible: %1").arg(match[1])
        match = original.match(/^OptiScaler operation failed: (.+)$/)
        if (match)
            return qsTr("OptiScaler operation failed: %1").arg(message(match[1]))
        match = original.match(/^Failed to refresh OptiScaler status: (.+)$/)
        if (match)
            return qsTr("Failed to refresh OptiScaler status: %1").arg(message(match[1]))
        match = original.match(/^Game category: (.+)$/)
        if (match)
            return qsTr("Game category: %1").arg(optimizationCategory(match[1]))
        match = original.match(/^Selected display: ([0-9]+)×([0-9]+) at ([0-9]+) Hz$/)
        if (match)
            return qsTr("Selected display: %1×%2 at %3 Hz").arg(match[1]).arg(match[2]).arg(match[3])

        match = original.match(/^Added (.+) to the demo library$/)
        if (match)
            return qsTr("Added %1 to the demo library").arg(match[1])
        match = original.match(/^Unknown page: (.+)$/)
        if (match)
            return qsTr("Unknown page: %1").arg(match[1])
        match = original.match(/^Analysis queued for (.+)$/)
        if (match)
            return qsTr("Analysis queued for %1").arg(match[1])
        match = original.match(/^Compression queued for (.+)$/)
        if (match)
            return qsTr("Compression queued for %1").arg(match[1])
        match = original.match(/^Automatic compression queued for (.+)$/)
        if (match)
            return qsTr("Automatic compression queued for %1").arg(match[1])
        match = original.match(/^Checking (.+) before automatic compression$/)
        if (match)
            return qsTr("Checking %1 before automatic compression").arg(match[1])
        match = original.match(/^Compression is unavailable for (.+) on (.+)$/)
        if (match)
            return qsTr("Compression is unavailable for %1 on %2").arg(match[1]).arg(match[2])
        match = original.match(/^(Fast|Balanced|Maximum|Auto) compression simulation queued for (.+)$/)
        if (match)
            return qsTr("%1 compression simulation queued for %2").arg(profile(match[1])).arg(match[2])
        match = original.match(/^Unknown setting: (.+)$/)
        if (match)
            return qsTr("Unknown setting: %1").arg(match[1])
        match = original.match(/^Demo backup for (.+) marked as restored$/)
        if (match)
            return qsTr("Demo backup for %1 marked as restored").arg(match[1])
        match = original.match(/^Demo launch requested for (.+)$/)
        if (match)
            return qsTr("Demo launch requested for %1").arg(match[1])
        match = original.match(/^Could not start Steam: (.+)$/)
        if (match)
            return qsTr("Could not start Steam: %1").arg(match[1])
        match = original.match(/^Starting (.+)$/)
        if (match)
            return qsTr("Starting %1").arg(match[1])
        match = original.match(/^Task (.+)$/)
        if (match)
            return qsTr("Task %1").arg(status(match[1]))
        match = original.match(/^(.+) completed$/)
        if (match)
            return qsTr("%1 completed").arg(taskLabel(match[1]))
        match = original.match(/^(.+) failed$/)
        if (match)
            return qsTr("%1 failed").arg(taskLabel(match[1]))
        match = original.match(/^Could not finish (.+)\. See the log for details\.$/)
        if (match)
            return qsTr("Could not finish %1. See the log for details.").arg(actionLabel(match[1]))
        match = original.match(/^The game path could not be inspected: (.+)$/)
        if (match)
            return qsTr("The game path could not be inspected: %1").arg(match[1])
        match = original.match(/^Write access could not be checked: (.+)$/)
        if (match)
            return qsTr("Write access could not be checked: %1").arg(match[1])
        match = original.match(/^Compression analysis is unavailable on (.+)\.$/)
        if (match)
            return qsTr("Compression analysis is unavailable on %1.").arg(match[1])
        match = original.match(/^Sample compression at level ([0-9]+) failed: (.+)$/)
        if (match)
            return qsTr("Sample compression at level %1 failed: %2").arg(match[1]).arg(match[2])
        match = original.match(/^Running-process detection failed: (.+)$/)
        if (match)
            return qsTr("Running-process detection failed: %1").arg(match[1])
        match = original.match(/^Filesystem detection failed: (.+)$/)
        if (match)
            return qsTr("Filesystem detection failed: %1").arg(match[1])
        match = original.match(/^Available space could not be measured: (.+)$/)
        if (match)
            return qsTr("Available space could not be measured: %1").arg(match[1])
        match = original.match(/^compsize could not be run: (.+)$/)
        if (match)
            return qsTr("compsize could not be run: %1").arg(match[1])
        match = original.match(/^compsize exited with status ([0-9]+)(.*)$/)
        if (match)
            return qsTr("compsize exited with status %1%2").arg(match[1]).arg(match[2])
        match = original.match(/^(.*); and ([0-9]+) more errors$/)
        if (match)
            return qsTr("%1; and %2 more errors").arg(match[1]).arg(match[2])
        match = original.match(/^Breaking shared extents could increase physical usage by up to ([0-9]+) bytes$/)
        if (match)
            return qsTr("Breaking shared extents could increase physical usage by up to %1 bytes")
                    .arg(match[1])
        match = original.match(/^Insufficient free space: ([0-9]+) bytes are required$/)
        if (match)
            return qsTr("Insufficient free space: %1 bytes are required").arg(match[1])
        match = original.match(/^Physical usage increased by ([0-9]+) bytes$/)
        if (match)
            return qsTr("Physical usage increased by %1 bytes").arg(match[1])
        match = original.match(/^Final verification failed: (.+)$/)
        if (match)
            return qsTr("Final verification failed: %1").arg(match[1])
        match = original.match(/^The Steam appmanifest could not be verified: (.+)$/)
        if (match)
            return qsTr("The Steam appmanifest could not be verified: %1").arg(match[1])
        return measured.text(original)
    }

    function analysisMessage(value) {
        var original = text(value)
        var match
        switch (original) {
        case "not determined": return qsTr("not determined")
        case "not detected": return qsTr("not detected")
        case "No supported existing setting matches the measured bottleneck.":
            return qsTr("No supported existing setting matches the measured bottleneck.")
        case "A baseline with FPS, frametime, CPU and GPU metrics is required":
            return qsTr("A baseline with FPS, frametime, CPU and GPU metrics is required")
        case "frame_limit": return qsTr("Possible FPS limit or VSync")
        case "gpu_thermal_limit": return qsTr("GPU temperature limit")
        case "gpu_power_limit": return qsTr("GPU power limit")
        case "vram_occupancy": return qsTr("Video memory is nearly full")
        case "diagnosis_data_missing": return qsTr("Data not collected")
        case "gpu_bottleneck_explanation": return qsTr("The graphics card averaged close to full load in the measured section.")
        case "cpu_bottleneck_explanation": return qsTr("One or a few processor cores were very busy while the graphics card had room to do more.")
        case "total_cpu_load_explanation": return qsTr("Nearly all processor capacity was in use while the graphics card had room to do more.")
        case "frame_limit_explanation": return qsTr("The game held a steady frame rate with graphics capacity to spare, which can happen with an FPS limit or VSync.")
        case "gpu_thermal_limit_explanation": return qsTr("The graphics card reported that heat was limiting its speed under load.")
        case "gpu_power_limit_explanation": return qsTr("The graphics card reported that its power limit was restricting its speed under load.")
        case "frame_pacing_problem_explanation": return qsTr("Some frames took much longer than usual, causing visible hitches during play.")
        case "pacing_with_limits_explanation": return qsTr("Some frames took much longer than usual, and the limits listed above could contribute.")
        case "vram_hitch_correlation": return qsTr("Slow frames took longer relative to typical frames when video memory was nearly full.")
        case "vram_pressure_explanation": return qsTr("Video memory may have contributed to hitches in this recording.")
        case "vram_occupancy_explanation": return qsTr("Video memory was nearly full during a recording with stutters.")
        case "ram_pressure_explanation": return qsTr("Available RAM was low and swap use grew while you played, which can contribute to hitches.")
        case "diagnosis_data_missing_explanation": return qsTr("These readings could help identify what limited performance.")
        case "reduce_gpu_settings": return qsTr("Try lowering render resolution or demanding effects such as ray tracing.")
        case "reduce_cpu_settings": return qsTr("Try lowering crowd density or view distance, then replay the same scene.")
        case "try_stable_fps_cap": return qsTr("Try a frame-rate limit the game can hold in demanding scenes.")
        case "check_background_apps": return qsTr("Close unused apps and record the same scene again.")
        case "check_frame_limit": return qsTr("Check the game's FPS limit and VSync settings if you want a higher frame rate.")
        case "check_gpu_cooling": return qsTr("Check the graphics card's cooling and airflow.")
        case "check_gpu_power": return qsTr("Check whether your power profile applies a lower graphics power limit.")
        case "repeat_same_scene": return qsTr("Replay the same scene after it has loaded and compare the hitches.")
        case "test_lower_textures": return qsTr("Try lowering texture quality one step and compare the same scene.")
        case "gpu_load_missing": return qsTr("Graphics card load")
        case "busiest_core_missing": return qsTr("Busiest processor core load")
        case "game_thread_load_missing": return qsTr("Load from individual game threads")
        case "active_frame_limit_missing": return qsTr("Active FPS limit or VSync setting")
        case "vram_eviction_missing": return qsTr("Data moved out of video memory")
        case "memory_stalls_missing": return qsTr("Time lost waiting for memory, swap activity and zram details")
        case "disk_wait_missing": return qsTr("Time lost waiting for disk reads and writes")
        case "shader_events_missing": return qsTr("When the game compiled shaders")
        case "gpu_limit_data_missing": return qsTr("GPU limit reasons under load")
        case "gpu_bottleneck": return qsTr("GPU bottleneck")
        case "cpu_bottleneck": return qsTr("CPU bottleneck")
        case "vram_pressure": return qsTr("VRAM pressure")
        case "ram_pressure": return qsTr("RAM pressure")
        case "frame_pacing_problem": return qsTr("Frame pacing problem")
        case "balanced": return qsTr("Balanced - no obvious bottleneck")
        case "insufficient_data": return qsTr("Insufficient data")
        case "Ray tracing": return qsTr("Ray tracing")
        case "Shadow quality": return qsTr("Shadow quality")
        case "Effects quality": return qsTr("Effects quality")
        case "Post-process quality": return qsTr("Post-process quality")
        case "View distance": return qsTr("View distance")
        case "Motion blur": return qsTr("Motion blur")
        case "Shadows": return qsTr("Shadows")
        case "Effects / volumetrics": return qsTr("Effects / volumetrics")
        case "Post-processing": return qsTr("Post-processing")
        case "Visual preference": return qsTr("Visual preference")
        case "Windows game using Steam compatibility layer":
            return qsTr("Windows game using Steam compatibility layer")
        case "Native Linux": return qsTr("Native Linux")
        case "filesystem signatures": return qsTr("filesystem signatures")
        case "no reliable signature": return qsTr("no reliable signature")
        case "manual override": return qsTr("manual override")
        case "executable not resolved": return qsTr("executable not resolved")
        case "resolved PE executable": return qsTr("resolved PE executable")
        case "resolved native executable": return qsTr("resolved native executable")
        case "active engine configuration": return qsTr("active engine configuration")
        case "Unity boot configuration": return qsTr("Unity boot configuration")
        case "no reliable active API setting": return qsTr("no reliable active API setting")
        case "executable header unavailable": return qsTr("executable header unavailable")
        case "FPS remained tightly clustered around one stable ceiling":
            return qsTr("FPS remained tightly clustered around one stable ceiling")
        case "The upper FPS distribution rarely exceeded that ceiling":
            return qsTr("The upper FPS distribution rarely exceeded that ceiling")
        case "Frametime remained clustered around the matching frame interval":
            return qsTr("Frametime remained clustered around the matching frame interval")
        case "GPU saturation can explain the observed ceiling without a frame limiter":
            return qsTr("GPU saturation can explain the observed ceiling without a frame limiter")
        case "GPU utilization is unavailable": return qsTr("GPU utilization is unavailable")
        case "Total CPU utilization cannot exclude a single-thread bottleneck":
            return qsTr("Total CPU utilization cannot exclude a single-thread bottleneck")
        case "CPU utilization is unavailable": return qsTr("CPU utilization is unavailable")
        case "The measured ceiling is close to the selected display refresh rate":
            return qsTr("The measured ceiling is close to the selected display refresh rate")
        case "FPS and frametime did not form a sufficiently tight stable ceiling":
            return qsTr("FPS and frametime did not form a sufficiently tight stable ceiling")
        case "FPS and frametime distribution data is incomplete":
            return qsTr("FPS and frametime distribution data is incomplete")
        case "The measured FPS also missed the configured target":
            return qsTr("The measured FPS also missed the configured target")
        case "Per-thread CPU utilization is unavailable, so CPU-bound confidence is limited":
            return qsTr("Per-thread CPU utilization is unavailable, so CPU-bound confidence is limited")
        case "CPU or GPU utilization is missing from the log":
            return qsTr("CPU or GPU utilization is missing from the log")
        case "VRAM pressure could not be calculated":
            return qsTr("VRAM pressure could not be calculated")
        case "The available metrics do not show one dominant saturated resource":
            return qsTr("The available metrics do not show one dominant saturated resource")
        case "Both sessions must contain representative comparable measurements":
            return qsTr("Both sessions must contain representative comparable measurements")
        case "GPU headroom improved while both representative sessions remained frame-limited":
            return qsTr("GPU headroom improved while both representative sessions remained frame-limited")
        case "Automatic recommends a conservative one-step test for the measured bottleneck.":
            return qsTr("Automatic recommends a conservative one-step test for the measured bottleneck.")
        case "No graphics reductions are recommended because the game appears frame-limited and the hardware has available headroom.":
            return qsTr("No graphics reductions are recommended because the game appears frame-limited and the hardware has available headroom.")
        case "No graphics reductions are recommended because the measured workload is balanced.":
            return qsTr("No graphics reductions are recommended because the measured workload is balanced.")
        case "The game installation path changed after analysis":
            return qsTr("The game installation path changed after analysis")
        case "The analyzed game path is no longer available":
            return qsTr("The analyzed game path is no longer available")
        case "The analyzed executable is no longer available":
            return qsTr("The analyzed executable is no longer available")
        case "Graphics settings changed after the saved baseline":
            return qsTr("Graphics settings changed after the saved baseline")
        case "Test the effect of this supported existing setting; the actual result must be measured":
            return qsTr("Test the effect of this supported existing setting; the actual result must be measured")
        case "Reduce the workload associated with this existing setting; the actual effect must be measured":
            return qsTr("Reduce the workload associated with this existing setting; the actual effect must be measured")
        case "Low; one existing text setting is changed and backed up":
            return qsTr("Low - one existing text setting is changed and backed up")
        case "Uses an existing game configuration value":
            return qsTr("Uses an existing game configuration value")
        case "Record a representative baseline before starting Automatic Optimization.":
            return qsTr("Record a representative baseline before starting Automatic Optimization.")
        case "No runtime optimization is necessary for the current measured target.":
            return qsTr("No runtime optimization is necessary for the current measured target.")
        case "The measured workload already meets the current target and has healthy frame pacing.":
            return qsTr("The measured workload already meets the current target and has healthy frame pacing.")
        case "Memory pressure was detected, but Automatic v1 has no safe runtime memory candidate.":
            return qsTr("Memory pressure was detected, but Automatic v1 has no safe runtime memory candidate.")
        case "A reversible runtime experiment is available. Its result must be measured before it can be kept.":
            return qsTr("A reversible runtime experiment is available. Its result must be measured before it can be kept.")
        case "No safe runtime optimization candidate is currently available.":
            return qsTr("No safe runtime optimization candidate is currently available.")
        case "Record representative performance data":
            return qsTr("Record representative performance data")
        case "Preserve the current healthy frame target":
            return qsTr("Preserve the current healthy frame target")
        case "Improve GPU-limited performance":
            return qsTr("Improve GPU-limited performance")
        case "Improve CPU-side consistency and performance":
            return qsTr("Improve CPU-side consistency and performance")
        case "Improve frame consistency": return qsTr("Improve frame consistency")
        case "Reduce measured VRAM pressure": return qsTr("Reduce measured VRAM pressure")
        case "Reduce measured RAM pressure": return qsTr("Reduce measured RAM pressure")
        case "Preserve the current balanced workload":
            return qsTr("Preserve the current balanced workload")
        case "GameMode": return qsTr("GameMode")
        case "Test whether GameMode improves CPU-side consistency or frame pacing":
            return qsTr("Test whether GameMode improves CPU-side consistency or frame pacing")
        case "Low - the per-game profile can be restored exactly":
            return qsTr("Low - the per-game profile can be restored exactly")
        case "None": return qsTr("None")
        case "The effective runner plan wrapped the measured game command with GameMode":
            return qsTr("The effective runner plan wrapped the measured game command with GameMode")
        case "The runner report belongs to a different measurement session":
            return qsTr("The runner report belongs to a different measurement session")
        case "The runner did not confirm comparison completion":
            return qsTr("The runner did not confirm comparison completion")
        case "GameMode was requested but was absent from the measured runner plan":
            return qsTr("GameMode was requested but was absent from the measured runner plan")
        case "Frame consistency improved even though average FPS was not the primary goal":
            return qsTr("Frame consistency improved even though average FPS was not the primary goal")
        case "The runtime candidate was not verified in the effective launch plan":
            return qsTr("The runtime candidate was not verified in the effective launch plan")
        case "Both measurements must be representative before the candidate is judged":
            return qsTr("Both measurements must be representative before the candidate is judged")
        case "Analyze the game and record a representative baseline first":
            return qsTr("Analyze the game and record a representative baseline first")
        case "Automatic Optimization requires a current representative baseline":
            return qsTr("Automatic Optimization requires a current representative baseline")
        case "Finish the current comparison cycle before starting Automatic Optimization":
            return qsTr("Finish the current comparison cycle before starting Automatic Optimization")
        case "The original representative baseline is unavailable":
            return qsTr("The original representative baseline is unavailable")
        case "The saved baseline changed after analysis; analyze the game again":
            return qsTr("The saved baseline changed after analysis; analyze the game again")
        case "An Automatic Optimization experiment is already active":
            return qsTr("An Automatic Optimization experiment is already active")
        case "Record and evaluate a representative comparison before keeping this optimization":
            return qsTr("Record and evaluate a representative comparison before keeping this optimization")
        case "The comparison is inconclusive; retry it or revert the optimization":
            return qsTr("The comparison is inconclusive; retry it or revert the optimization")
        }
        match = original.match(/^The stable regime continued for ([0-9.,]+) seconds$/)
        if (match) return qsTr("The stable regime continued for %1 seconds").arg(match[1])
        match = original.match(/^GPU load averaged ([0-9.,]+)%, leaving measured headroom$/)
        if (match) return qsTr("GPU load averaged %1%, leaving measured headroom").arg(match[1])
        match = original.match(/^The busiest processor core averaged ([0-9.,]+)%$/)
        if (match) return qsTr("The busiest processor core averaged %1% load").arg(match[1])
        match = original.match(/^GPU limit reported in ([0-9.,]+)% of high-load samples$/)
        if (match) return qsTr("GPU limit reported in %1% of high-load samples").arg(match[1])
        match = original.match(/^GPU clock was ([0-9.,]+)% lower with the limit active$/)
        if (match) return qsTr("GPU clock was %1% lower with the limit active").arg(match[1])
        match = original.match(/^GPU temperature averaged ([0-9.,]+) °C$/)
        if (match) return qsTr("GPU temperature averaged %1 °C").arg(match[1])
        match = original.match(/^GPU power averaged ([0-9.,]+) W$/)
        if (match) return qsTr("GPU power averaged %1 W").arg(match[1])
        match = original.match(/^VRAM use averaged ([0-9.,]+)% of detected capacity$/)
        if (match) return qsTr("VRAM use averaged %1% of detected capacity").arg(match[1])
        match = original.match(/^RAM use averaged ([0-9.,]+)% of detected capacity$/)
        if (match) return qsTr("RAM use averaged %1% of detected capacity").arg(match[1])
        match = original.match(/^Swap use grew by ([0-9.,]+) MiB$/)
        if (match) return qsTr("Swap use grew by %1 MiB").arg(match[1])
        match = original.match(/^([0-9.,]+) stutters per minute were recorded$/)
        if (match) return qsTr("%1 stutters per minute were recorded").arg(match[1])
        match = original.match(/^The busiest processor core averaged ([0-9.,]+)%, so the game waits for one thread$/)
        if (match) return qsTr("The busiest processor core averaged %1%, so the game waits for one thread").arg(match[1])
        match = original.match(/^Total CPU load averaged ([0-9.,]+)%$/)
        if (match) return qsTr("Total CPU load averaged %1%").arg(match[1])
        match = original.match(/^VRAM use reached ([0-9.,]+)% of detected capacity$/)
        if (match) return qsTr("VRAM use reached %1% of detected capacity").arg(match[1])
        match = original.match(/^RAM use reached ([0-9.,]+)% of detected capacity$/)
        if (match) return qsTr("RAM use reached %1% of detected capacity").arg(match[1])
        match = original.match(/^GPU load averaged ([0-9.,]+)% across the representative segment$/)
        if (match) return qsTr("GPU load averaged %1% across the representative segment").arg(match[1])
        match = original.match(/^CPU load averaged ([0-9.,]+)%$/)
        if (match) return qsTr("CPU load averaged %1%").arg(match[1])
        match = original.match(/^Total CPU load averaged ([0-9.,]+)% while GPU load was not saturated$/)
        if (match) return qsTr("Total CPU load averaged %1% while GPU load was not saturated").arg(match[1])
        match = original.match(/^(.+) changed by ([+-]?[0-9.,]+)%$/)
        if (match) return qsTr("%1 changed by %2%").arg(analysisMessage(match[1])).arg(match[2])
        match = original.match(/^(.+) is present in (.+)$/)
        if (match) return qsTr("%1 is present in %2").arg(match[1]).arg(match[2])
        match = original.match(/^Existing (.+) setting$/)
        if (match) return qsTr("Existing %1 setting").arg(analysisMessage(match[1]))
        return message(original)
    }

    function joinAnalysis(values, separator) {
        var translated = []
        var items = values || []
        for (var index = 0; index < items.length; ++index)
            translated.push(analysisMessage(items[index]))
        return translated.join(separator === undefined ? "; " : separator)
    }
}
