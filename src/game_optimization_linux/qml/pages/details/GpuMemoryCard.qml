pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

SurfaceCard {
    id: card
    objectName: "gpuMemoryCard"
    readonly property real controlTextSize: App.Theme.fontBody
    font.pixelSize: controlTextSize
    property var controller
    property var gameData: ({})
    readonly property string gameId: String(gameData.id || "")
    property var statusData: ({})
    property bool priority: false
    property bool smartScope: false
    property string smartMode: "monitor"
    property string pressure: "default"
    property string region: ""
    property string api: "auto"
    property bool loaded: false
    property string loadedProfile: ""
    property bool expanded: false
    property bool dirty: false
    property int revision: 0
    property int submittedRevision: -1
    property int awaiting: 0
    property string error: ""
    property string measurementMessage: ""
    property bool sameScene: false
    property var comparison: ({})
    property bool recoveryApproved: false
    property bool boosterConsentOpen: false
    readonly property var legacyReview: statusData.legacyReview || ({})
    readonly property var system: statusData.system || ({})
    readonly property var regions: Object.keys(system.regions || ({}))
    readonly property var apiValues: ["auto", "d3d12", "d3d11", "vulkan", "opengl"]
    readonly property string blocker: String(system.blocker || "")
    readonly property var boosterInstall: system.boosterInstall || ({})
    readonly property bool needsBooster: blocker === "booster_installed" || blocker === "booster_units"
    readonly property bool automaticBooster: needsBooster && ["pacman", "copr"].indexOf(String(boosterInstall.method || "")) >= 0
    function readinessText() {
        if (!system.readiness) return ""
        var name = String((system.distribution || {}).name || qsTr("This system"))
        switch (blocker) {
        case "": return qsTr("Ready to protect this game's GPU memory.")
        case "dmem_controller": return qsTr("Not available: the running kernel (%1) has no dmem cgroup controller. %2 does not support GPU memory protection with this kernel.").arg(String(system.kernel || "-")).arg(name)
        case "driver_region": return qsTr("Not available: the GPU driver exposes no dmem memory region.")
        case "booster_installed": return qsTr("dmemcg-booster is not installed.")
        case "booster_units": return qsTr("Installed dmemcg-booster uses old service names. Update it to 0.1.3-2 or newer.")
        default: return (statusData.globalGpuMemory || {}).enabled === false ? qsTr("Turn on GPU memory protection for this PC below.")
                                                                           : qsTr("Host not prepared yet. Use Prepare host.")
        }
    }
    readonly property bool hostNeedsPrepare: ["booster_running", "delegated", "ancestors"].indexOf(blocker) >= 0
    function runtimeText() {
        if (!statusData.success) return qsTr("Checking the game…")
        if (statusData.runtimeProtectionVerified)
            return statusData.protectionOrigin === "managed_scope" ? qsTr("Game running: GPU memory protection is active.")
                                                                   : qsTr("Game running: protected by another tool (desktop or Gamescope).")
        if (statusData.runtimeState === "unprotected") return qsTr("Game running without GPU memory protection.")
        if ((statusData.gameProcesses || []).length) return qsTr("Game running: protection could not be confirmed. See Advanced for details.")
        return qsTr("The game is not running. Protection is checked while it runs.")
    }
    function smartText() {
        var smart = statusData.smartScope || ({})
        var resource = smart.resourceController || ({})
        if (smart.state === "finished" || resource.state === "finished")
            return resource.restored === false ? qsTr("Smart GPU Scope: the last session did not restore every setting. See Advanced.")
                                               : qsTr("Smart GPU Scope: the last session ended and its settings were restored.")
        if (resource.mode) return qsTr("Smart GPU Scope is running (%1).").arg(modeLabel(String(resource.mode)))
        if (smart.state === "unsupported") return qsTr("Smart GPU Scope can only observe on this system.")
        return qsTr("Smart GPU Scope starts with the game.")
    }
    function modeLabel(mode) {
        if (mode === "balanced") return qsTr("Balanced")
        if (mode === "performance") return qsTr("Performance")
        if (mode === "monitor") return qsTr("Monitor")
        return mode
    }
    function modeHint(mode) {
        if (mode === "balanced") return qsTr("When the processor stays busy, the game gets a larger share of CPU time than background programs.")
        if (mode === "performance") return qsTr("Like Balanced, but the game is preferred more strongly and earlier.")
        return qsTr("Only watches the processor load. Nothing is changed.")
    }
    function openHelp(topic) { if (controller && controller.openHelp) controller.openHelp(topic) }
    function boosterConsentText() {
        if (boosterInstall.method === "pacman")
            return qsTr("Installs dmemcg-booster from your CachyOS repositories with pacman.")
        return qsTr("Repository: COPR sachesi/personal-builds (third-party, not Fedora). Package dmemcg-booster 0.1.3-2, built from the unchanged upstream source (gitlab.steamos.cloud/holo/dmemcg-booster, tag 0.1.3). Signing key 326A 76DF 896E F609 19D8 6D6D CCF8 0CB4 41DD 5ED8. Adds /etc/yum.repos.d/gameopti-dmemcg-booster.repo limited to this package and imports the key.")
    }
    function touch() { dirty = true; revision += 1; error = "" }
    function loadEditor() {
        var p = statusData.profile || ({})
        priority = Boolean(p.priority); pressure = String(p.pressure || "default")
        smartScope = Boolean(p.smartScope)
        smartMode = String(p.smartMode || "monitor")
        api = String(p.api || "auto"); region = String(p.region || regions[0] || "")
        loaded = true; dirty = false
        loadedProfile = JSON.stringify(p)
    }
    function refresh() {
        if (!controller || !controller.gpuMemoryStatus || !gameId) return
        statusData = controller.gpuMemoryStatus(gameId) || ({})
        if (awaiting && statusData.completedOperationId >= awaiting) {
            awaiting = 0; error = String(statusData.error || "")
            if (!error && submittedRevision === revision && submittedRevision >= 0) loadEditor()
        } else if (statusData.success && (!loaded || (!dirty && loadedProfile !== JSON.stringify(statusData.profile || ({}))))) loadEditor()
    }
    function operation(started, saving) {
        if (!started) { error = qsTr("The GPU-memory operation could not be started"); return }
        submittedRevision = saving ? revision : -1
        refresh(); awaiting = Number(statusData.operationId || 0)
    }
    function reset() { priority = false; smartScope = false; smartMode = "monitor"; pressure = "default"; api = "auto"; touch() }
    function metric(value, units) { return value === undefined || value === null || !isFinite(Number(value)) ? "-" : App.I18n.decimal(Number(value).toFixed(1)) + (units ? " " + units : "") }
    function runtimeLine(p) {
        var group = (p.chain || [])[0] || ({})
        var key = region || Object.keys(p.regions || ({}))[0] || ""
        var low = (group.low || ({}))[key], current = (group.current || ({}))[key]
        return "PID " + p.pid + " · " + p.command + "\n" + p.cgroup + "\n" + key
            + " · dmem.low " + metric(low === undefined ? null : low / 1048576, "MiB")
            + " · dmem.current " + metric(current === undefined ? null : current / 1048576, "MiB")
    }
    Component.onCompleted: refresh()
    onGameIdChanged: { loaded = false; loadedProfile = ""; statusData = ({}); priority = false; smartScope = false; pressure = "default"; region = ""; api = "auto"; dirty = false; awaiting = 0; error = ""; sameScene = false; comparison = ({}); refresh() }
    PanelRefreshTimer {
        view: card
        interval: 1500
        onTriggered: card.refresh()
    }
    component SectionHeading: RowLayout {
        id: sectionHeading
        property string title: ""
        property string helpTopic: ""
        property string helpName: ""
        Layout.fillWidth: true
        Layout.topMargin: 6
        spacing: 10
        Label { Layout.fillWidth: true; text: sectionHeading.title; color: App.Theme.text; font.pixelSize: 16; font.bold: true; wrapMode: Text.WordWrap }
        AppButton { objectName: "gpuHelp-" + sectionHeading.helpTopic; compact: true; kind: "secondary"; text: qsTr("Help")
            Accessible.name: sectionHeading.helpName
            onClicked: card.openHelp(sectionHeading.helpTopic) }
    }
    contentItem: ColumnLayout {
        spacing: 10
        Label { Layout.fillWidth: true; text: qsTr("GPU optimization"); color: App.Theme.text; font.pixelSize: 20; font.bold: true; wrapMode: Text.WordWrap }

        // GPU memory protection
        SectionHeading { title: qsTr("GPU memory protection"); helpTopic: "gpu-memory"; helpName: qsTr("GPU memory protection help") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            text: qsTr("Protect the game's GPU allocations under memory pressure. This does not increase physical VRAM or reduce texture quality.") }
        Label { objectName: "gpuReadinessStatus"; Layout.fillWidth: true; wrapMode: Text.WordWrap
            visible: text.length > 0
            color: card.blocker ? App.Theme.warning : App.Theme.text
            text: card.readinessText() }
        Label { objectName: "gpuKernelWarning"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: card.system.kernelProtection === "partial" && card.blocker !== "dmem_controller"
            text: qsTr("Kernel %1 is older than 7.3: protection only affects eviction of existing allocations.").arg(String(card.system.kernel || "-")) }
        Label { objectName: "gpuLastLaunchUnprotected"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: Boolean(card.statusData.lastLaunchProtectionError)
            text: qsTr("Last launch ran without protection: %1").arg(String(card.statusData.lastLaunchProtectionError || "")) }
        AppButton { objectName: "gpuInstallBooster"; text: qsTr("Install dmemcg-booster…")
            visible: card.automaticBooster && !card.boosterConsentOpen
            enabled: !Boolean(card.statusData.busy)
            onClicked: { boosterConsentCheck.checked = false; card.boosterConsentOpen = true } }
        ColumnLayout { objectName: "gpuBoosterConsent"; Layout.fillWidth: true; spacing: 8
            visible: card.automaticBooster && card.boosterConsentOpen
            Label { objectName: "gpuBoosterConsentText"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                text: card.boosterConsentText() }
            CheckBox { id: boosterConsentCheck; objectName: "gpuBoosterConsentCheck"; Layout.fillWidth: true
                text: qsTr("I understand and want to install it") }
            RowLayout { spacing: 8
                AppButton { objectName: "gpuBoosterConsentConfirm"; kind: "primary"; text: qsTr("Install (Polkit)")
                    enabled: boosterConsentCheck.checked && !Boolean(card.statusData.busy)
                    onClicked: { card.boosterConsentOpen = false
                        card.operation(card.controller.installGpuMemoryBooster(card.gameId, {consent: true, method: String(card.boosterInstall.method)}), false) } }
                AppButton { text: qsTr("Cancel"); onClicked: card.boosterConsentOpen = false }
            }
        }
        TextArea { objectName: "gpuBoosterManual"; Layout.fillWidth: true; readOnly: true; selectByMouse: true
            wrapMode: Text.WrapAnywhere; color: App.Theme.textSecondary; background: null
            visible: card.needsBooster && !card.automaticBooster
            text: String(card.boosterInstall.detail || "") + ((card.boosterInstall.commands || []).length ? "\n\n" + card.boosterInstall.commands.join("\n") : "") }
        AppSwitch {
            objectName: "gpuMemoryGlobalSwitch"
            textPixelSize: card.controlTextSize
            Layout.fillWidth: true
            text: qsTr("GPU memory protection on this PC (Polkit)")
            checked: Boolean((card.statusData.globalGpuMemory || {}).enabled)
            enabled: !Boolean(card.statusData.busy) && Boolean(card.statusData.success) && !Boolean(card.system.legacySetup)
            onClicked: card.operation(card.controller.setGpuMemoryGlobal(card.gameId, checked), false)
        }
        Label { objectName: "gpuLegacyHint"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: !card.expanded && (Boolean(card.system.legacySetup) || card.system.setupJournalState === "review_required")
            text: qsTr("An older GameOpti setup needs a quick review first. You will find it under Advanced controls.") }
        AppButton {
            objectName: "gpuMemoryCleanupRetry"
            textPixelSize: card.controlTextSize
            text: qsTr("Retry global Off cleanup (Polkit)")
            visible: !(card.statusData.globalGpuMemory || {}).enabled
                     && ["failed", "uncertain", "waiting_for_sessions"].indexOf(String((card.statusData.globalGpuMemory || {}).cleanupState)) >= 0
            enabled: !card.statusData.busy
            onClicked: card.operation(card.controller.setGpuMemoryGlobal(card.gameId, false), false)
        }
        AppButton { objectName: "gpuPrepareHost"; textPixelSize: card.controlTextSize; text: qsTr("Prepare host (Polkit)")
            visible: card.hostNeedsPrepare && Boolean((card.statusData.globalGpuMemory || {}).enabled)
            enabled: !Boolean(card.statusData.busy) && !Boolean(card.system.legacySetup)
            onClicked: card.operation(card.controller.setupGpuMemory(card.gameId), false) }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: (card.system.gpus || []).some(g => Boolean(g.name))
            text: (card.system.gpus || []).filter(g => Boolean(g.name)).map(function(g) { return String(g.name || g.vendor || "") + " · "
                + (g.vramTotal ? App.I18n.decimal((g.vramTotal / 1073741824).toFixed(2)) + " GiB" : "-")
                + (String(g.type || "").indexOf("INTEGRATED") >= 0 ? " · " + qsTr("Shared-memory GPU") : "") }).join("\n") }
        Label { objectName: "gpuSavedProfile"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.loaded
            text: ((card.statusData.profile || {}).priority ? qsTr("Saved GameOpti protection: On") : qsTr("Saved GameOpti protection: Off"))
                + (card.dirty ? " · " + qsTr("Unsaved editor changes") : "") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: card.loaded && !card.statusData.launchSupported
            text: qsTr("This launcher cannot invoke the host scope. Use native Steam, Heroic, Lutris or a configured manual game. A launcher Flatpak needs its own supported integration; protection is not simulated.") }
        AppSwitch { objectName: "gpuPrioritySwitch"; textPixelSize: card.controlTextSize; Layout.fillWidth: true; text: qsTr("Protect this game's GPU memory"); checked: card.priority
            enabled: !card.statusData.busy && (card.statusData.ready || card.priority)
            onClicked: { card.priority = checked; card.touch() } }
        Label { objectName: "gpuRuntimeProtection"; Layout.fillWidth: true; wrapMode: Text.WordWrap
            color: card.statusData.runtimeProtectionVerified ? App.Theme.text : App.Theme.textSecondary
            text: card.runtimeText() }

        // Smart GPU Scope: CPU weight for the game scope, despite the name.
        SectionHeading { title: qsTr("Smart GPU Scope"); helpTopic: "smart-gpu-scope"; helpName: qsTr("Smart GPU Scope help") }
        Label { objectName: "smartGpuScopeDescription"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            text: qsTr("Despite its name, it does not change the graphics card. It gives the game more processor time when other programs keep the CPU busy, and restores the previous settings when the game ends.") }
        AppSwitch {
            objectName: "smartGpuScopeSwitch"
            textPixelSize: card.controlTextSize
            Layout.fillWidth: true
            text: qsTr("Give this game CPU priority")
            checked: card.smartScope
            enabled: !card.statusData.busy
            onClicked: { card.smartScope = checked; card.touch() }
        }
        Label { Layout.fillWidth: true; text: qsTr("Mode"); color: App.Theme.text; wrapMode: Text.WordWrap }
        AppComboBox {
            objectName: "smartResourceMode"
            textPixelSize: card.controlTextSize
            Layout.fillWidth: true
            Layout.maximumWidth: 360
            Accessible.name: qsTr("Smart GPU Scope mode")
            model: card.system.resourceControlAvailable ? [qsTr("Monitor"), qsTr("Balanced"), qsTr("Performance")] : [qsTr("Monitor")]
            currentIndex: Math.max(0, ["monitor", "balanced", "performance"].indexOf(card.smartMode))
            enabled: card.smartScope && !card.statusData.busy
            onActivated: function(index) { card.smartMode = ["monitor", "balanced", "performance"][index]; card.touch() }
        }
        Label { objectName: "smartModeHint"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            text: card.modeHint(card.smartMode) }
        Label { objectName: "gpuSmartStatus"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.smartScope && text.length > 0
            text: card.smartText() }

        Flow { Layout.fillWidth: true; Layout.topMargin: 6; spacing: 8
            AppButton { textPixelSize: card.controlTextSize; text: qsTr("Apply for next launch"); kind: "primary"; enabled: card.loaded && !card.statusData.busy
                onClicked: card.operation(card.controller.applyGpuMemory(card.gameId, {priority: card.priority, smartScope: card.smartScope, smartMode: card.smartMode, pressure: card.pressure, region: card.region, api: card.api}), true) }
            AppButton { textPixelSize: card.controlTextSize; text: qsTr("Reset editor to defaults"); enabled: !card.statusData.busy; onClicked: card.reset() }
        }
        AppButton { objectName: "gpuAdvancedToggle"; textPixelSize: card.controlTextSize; kind: "secondary"
            text: (card.expanded ? "▾ " : "▸ ") + qsTr("Advanced controls and measurements")
            onClicked: card.expanded = !card.expanded }

        // Advanced: legacy setup review first, then host details.
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: card.expanded && Boolean(card.system.legacySetup)
            text: qsTr("An older GameOpti setup is still recorded on this PC, so the PC-wide switch is paused. Review it below: GameOpti lists every change before it undoes anything. Please keep its record file.") }
        AppButton { objectName: "gpuLegacyReview"; text: qsTr("Review old setup (needs admin password)")
            visible: card.expanded && (Boolean(card.system.legacySetup) || card.system.setupJournalState === "review_required"); enabled: !Boolean(card.statusData.busy)
            onClicked: { card.recoveryApproved = false; card.operation(card.controller.gpuMemoryRecovery(card.gameId, {action: "review"}), false) } }
        Label { Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; color: App.Theme.warning
            visible: card.expanded && Boolean(card.legacyReview.token)
            text: String(card.legacyReview.warning || "") + "\n" + JSON.stringify(card.legacyReview, null, 2) }
        CheckBox { objectName: "gpuLegacyApproval"; Layout.fillWidth: true
            visible: card.expanded && Boolean(card.legacyReview.token)
            text: qsTr("I closed all games and Wine/Proton launchers, reviewed every listed change, and confirm that only GameOpti owns these two boosters and parent limits; no other manager depends on them.")
            checked: card.recoveryApproved; onToggled: card.recoveryApproved = checked }
        AppButton { objectName: "gpuLegacyReconcile"; text: qsTr("Back up original and reconcile to Off (Polkit)")
            visible: card.expanded && Boolean(card.legacyReview.token)
            enabled: card.recoveryApproved && !Boolean(card.statusData.busy) && !(card.legacyReview.blockers || []).length
            onClicked: card.operation(card.controller.gpuMemoryRecovery(card.gameId,
                {action: "reconcile", approved: card.recoveryApproved, token: card.legacyReview.token}), false) }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.expanded
            text: qsTr("Host boosters - system: %1 · user: %2. Running services are not proof of game protection.")
                .arg(String((card.system.systemBooster || {}).active || "unknown"))
                .arg(String((card.system.userBooster || {}).active || "unknown")) }
        Label {
            objectName: "gpuMemoryGlobalStatus"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: App.Theme.textSecondary
            visible: card.expanded
            text: qsTr("Global GPU Memory: %1 · Cleanup: %2").arg(
                (card.statusData.globalGpuMemory || {}).enabled ? qsTr("On") : qsTr("Off")).arg(
                String((card.statusData.globalGpuMemory || {}).cleanupState || "unknown"))
                + "\n" + String((card.statusData.globalGpuMemory || {}).error || "")
        }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted; visible: card.expanded
            text: qsTr("Global Off blocks new GameOpti protection and allocator changes. Cleanup waits for running sessions; games are not terminated. Per-game Off only changes this game's profile. Independent boosters are preserved. Smart remains an optional observer; global Off is not proof of an externally unprotected baseline.") }
        Label { objectName: "gpuActualProtection"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.expanded
            text: Boolean(card.statusData.runtimeProtectionVerified)
                ? qsTr("Actual game protection: verified by current process evidence (%1)").arg(String(card.statusData.protectionOrigin || "unknown"))
                : qsTr("Actual game protection: not verified. Saved profile and running boosters do not establish protection.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.expanded
            text: qsTr("Host helper: %1. Update only after closing all games; original helper is backed up. Old per-game copied wrappers must be regenerated from this application.")
                .arg(String((card.system.components || {}).rootHelper || "unknown")) }
        AppButton { text: qsTr("Update host helper (Polkit)"); enabled: !Boolean(card.statusData.busy); visible: card.expanded
            onClicked: card.operation(card.controller.gpuMemoryRecovery(card.gameId, {action: "update-helper"}), false) }
        Label { Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; color: App.Theme.textMuted
            visible: card.expanded
            text: qsTr("Running kernel: %1 · memory regions: %2").arg(String(card.system.kernel || "-")).arg(card.regions.join(", ") || "-") }
        Repeater {
            model: card.expanded ? (card.system.readiness || []) : []
            delegate: Label {
                required property var modelData
                Layout.fillWidth: true; wrapMode: Text.WordWrap
                color: modelData.ok ? App.Theme.textSecondary : App.Theme.warning
                text: (modelData.ok ? "✓ " : "✗ ") + String(modelData.detail || modelData.id)
            }
        }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.expanded
            text: card.system.ttmProtectionEvidence === "cachyos-backport-btf"
                  ? qsTr("Kernel 7.3 TTM protection: found in the running module.")
                  : qsTr("Kernel 7.3 TTM protection: not found in the running module.") }
        AppButton { textPixelSize: card.controlTextSize; text: qsTr("Restore GameOpti system setup (Polkit)"); enabled: !card.statusData.busy && Boolean(card.system.managedSetup)
            visible: card.expanded
            onClicked: card.operation(card.controller.restoreGpuMemorySystem(card.gameId), false) }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: card.expanded
            text: qsTr("Setup uses the distro's dmemcg-booster and systemd. Restore keeps installed packages and independent service settings; it removes only GameOpti's setup changes. Per-game Off does not stop system services.") }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: App.Theme.textMuted
            visible: card.expanded
            text: qsTr("GPU memory observation: %1. CPU resource policies are independent of GPU Memory ON/OFF; no FPS or VRAM reservation guarantee.").arg(String((card.statusData.smartScope || {}).state || "not_configured"))
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: App.Theme.textMuted
            visible: card.expanded
            property var resource: (card.statusData.smartScope || {}).resourceController || ({})
            text: qsTr("Resource controller: %1\nPolicies: %2\nReason: %3\nRestored: %4\nAqueous connected: %5\nLimitations: %6\nErrors: %7")
                .arg(String(resource.mode || "not running"))
                .arg(JSON.stringify(resource.activePolicies || ({})))
                .arg(String(resource.reason || "-"))
                .arg(String(resource.restored === true))
                .arg(String(resource.aqueousConnected === true))
                .arg((resource.unsupported || []).join("; "))
                .arg((resource.errors || []).concat(resource.conflicts || []).join("; "))
        }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: card.expanded && Boolean(card.statusData.observedAt)
            text: qsTr("Observation: %1 · protection is best effort, not a measured benefit").arg(Qt.formatTime(new Date(card.statusData.observedAt), "HH:mm:ss")) }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: card.expanded && card.loaded
            text: qsTr("Measured benefit: unverified until a controlled comparison. Gamescope or desktop protection can remain active in both Off and On.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: card.expanded
            text: qsTr("A private systemd scope is created before game allocations. Plasma/Gamescope may adjust foreground protection. Existing allocations are not moved: restart the game after Apply.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted; visible: card.expanded
            text: qsTr("Without a desktop foreground booster or Gamescope, protection lasts for the game session, including when unfocused.") }
        AppComboBox { textPixelSize: card.controlTextSize; Layout.fillWidth: true; model: card.regions; currentIndex: Math.max(0, card.regions.indexOf(card.region))
            visible: card.expanded
            enabled: !card.statusData.busy && card.regions.length > 1
            onActivated: function(index) { card.region = card.regions[index]; card.touch() } }
        Label { text: qsTr("Graphics API / launch path"); color: App.Theme.text; visible: card.expanded }
        AppComboBox { textPixelSize: card.controlTextSize; Layout.fillWidth: true; model: [qsTr("Automatic"), "D3D12 / vkd3d", "D3D11 / DXVK", "Vulkan", "OpenGL"]
            visible: card.expanded
            currentIndex: Math.max(0, card.apiValues.indexOf(card.api)); enabled: !card.statusData.busy
            onActivated: function(index) { card.api = card.apiValues[index]; card.touch() } }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: card.expanded
            text: qsTr("Detected: %1 · vkd3d: %2").arg(String(card.statusData.detectedApi || "-")).arg(String((card.statusData.tool || {}).version || qsTr("not established by an actual launch"))) }
        Label { text: qsTr("Memory-pressure profile (separate from protection)"); color: App.Theme.text; Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: card.expanded }
        AppComboBox { Layout.fillWidth: true
            textPixelSize: card.controlTextSize
            visible: card.expanded
            model: [qsTr("Default allocator behaviour"), qsTr("D3D12: keep UPLOAD heaps in system memory")]
            currentIndex: card.pressure === "default" ? 0 : 1; enabled: !card.statusData.busy
            onActivated: function(index) { card.pressure = index ? "upload-system-memory" : "default"; card.touch() } }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: card.pressure === "default" ? App.Theme.textMuted : App.Theme.warning
            visible: card.expanded
            text: qsTr("Optional no_upload_hvv needs verified vkd3d support and a discrete GPU with ReBAR. It can free VRAM but slow GPU access. vkd3d already reserves only part of VRAM for UPLOAD. DXVK's automatic defragmentation stays at its default. Reported-VRAM overrides are not memory savings.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: card.expanded && card.loaded && !card.statusData.pressureSupported
            text: !(card.statusData.tool || {}).noUploadHvv
                ? qsTr("UPLOAD profile unavailable: no actual Proton launch with verified 32/64-bit vkd3d support was found. Launch normally once, then refresh this page.")
                : qsTr("UPLOAD profile unavailable: a discrete GPU with a large visible VRAM BAR was not verified. Shared-memory GPUs keep the default allocator.") }
        Label { objectName: "gpuMemoryInterruptedSession"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: Boolean(card.statusData.interruptedSession)
            text: qsTr("The last game session ended unexpectedly. Its protection details are out of date and do not describe the game now.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: Boolean(card.statusData.busy || card.statusData.runtimePressureVerified || card.statusData.failedLaunch)
            text: card.statusData.busy ? qsTr("Applying GPU-memory operation…") : card.statusData.failedLaunch
                ? qsTr("Last launch returned code %1. Inspect its session log; this alone does not establish a GPU-memory fault.").arg(String((card.statusData.session || {}).exitCode))
                : qsTr("vkd3d and no_upload_hvv observed in the game · memory savings still need measurement") }
        Label { Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; color: App.Theme.textMuted
            visible: Boolean((card.statusData.gameProcesses || []).length)
            text: (card.statusData.gameProcesses || []).map(function(p) { return card.runtimeLine(p) }).join("\n") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: Boolean((card.statusData.gameProcesses || []).length)
            text: qsTr("dmem.current covers the whole cgroup, including other processes sharing it; it is not the game's private VRAM usage.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: Boolean((card.statusData.profile || {}).priority && (card.statusData.gameProcesses || []).length && !card.statusData.runtimeProtectionVerified)
            text: qsTr("Game detected, but protection was not confirmed. Inspect its cgroup and ancestor limits.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
            visible: Boolean(card.statusData.scopeMismatch)
            text: qsTr("The game is outside the managed scope. Any observed protection belongs to its current launcher or desktop integration.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: Boolean(card.error || card.statusData.error); color: App.Theme.danger
            text: card.error || String(card.statusData.error || "") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.expanded
            text: qsTr("Measure Off and On with the same scene and settings using the existing Baseline / Comparison recording below. GPU telemetry is saved alongside the recording: VRAM/GTT, DRM residency where exposed, RAM pressure and process RSS. Per-process Vulkan budget can be unavailable. Compare FPS, p95/p99 and stutters; lower VRAM alone is not proof of improvement.") }
        AppSwitch { Layout.fillWidth: true
            textPixelSize: card.controlTextSize
            visible: card.expanded
            text: qsTr("I compared the same scene, duration and graphics settings")
            checked: card.sameScene; onClicked: { card.sameScene = checked; card.comparison = ({}) } }
        AppButton { textPixelSize: card.controlTextSize; text: qsTr("Compare GPU-memory recordings"); enabled: card.sameScene && !card.statusData.busy
            visible: card.expanded
            onClicked: card.comparison = card.controller.compareGpuMemory(card.gameId, card.sameScene) }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            visible: card.expanded
            text: card.comparison.measuredImprovement ? qsTr("Measured improvement in this pair: FPS ≥ +5%, p99 ≤ −5%, p95 did not regress by more than 5%. Repeat the test; one pair is not a guarantee.")
                : card.comparison.matched ? qsTr("Comparable recordings found; the improvement criteria were not met.")
                : card.comparison.sameProtectionState ? qsTr("Both recordings show the same protection state. An unprotected-versus-protected comparison was not established.")
                : qsTr("Measured improvement unverified · recordings need actual game-process evidence of different protection or allocator settings.") }
        Repeater {
            model: ["before", "after"]
            delegate: Label {
                required property string modelData
                readonly property var sample: card.comparison[modelData] || ({})
                readonly property var memory: sample.memory || ({})
                Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
                visible: card.expanded && Boolean(sample.source)
                text: (modelData === "before" ? qsTr("Before") : qsTr("After")) + ": "
                    + card.metric(sample.fps, "FPS") + " · p95 " + card.metric(sample.p95, "ms") + " · p99 " + card.metric(sample.p99, "ms")
                    + "\n" + qsTr("Peak device VRAM / GTT: %1 / %2 MiB · process RSS sum: %3 MiB")
                        .arg(card.metric(memory.peakVramDevice === null ? null : memory.peakVramDevice / 1048576, ""))
                        .arg(card.metric(memory.peakGttDevice === null ? null : memory.peakGttDevice / 1048576, ""))
                        .arg(card.metric(memory.peakRssSum === null ? null : memory.peakRssSum / 1048576, ""))
                    + "\n" + String(sample.summaryPath || "")
                    + "\n" + qsTr("Sampled frametime spikes: %1 · RAM PSI full: %2 µs · GPU errors: %3")
                        .arg(sample.sampledHitches ? String(sample.sampledHitches.spikes) : "-")
                        .arg(memory.fullPsiTotalEnd !== undefined && memory.fullPsiTotalEnd !== null ? String(memory.fullPsiTotalEnd - memory.fullPsiTotalStart) : "-")
                        .arg(memory.kernelGpuErrors === undefined || memory.kernelGpuErrors === null ? "-" : String(memory.kernelGpuErrors.length))
            }
        }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
            visible: card.expanded
            text: qsTr("Device totals include other applications. Summed RSS can count shared pages more than once. Missing metrics are shown as -; GPU budget and inaccessible driver errors are not invented.") }
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted; visible: card.expanded
            text: qsTr("Spikes count logged samples above max(50 ms, 2× median); they are not a count of every rendered frame. RAM PSI is system-wide. Kernel errors cover the recording interval and may come from other applications.") }
    }
}
