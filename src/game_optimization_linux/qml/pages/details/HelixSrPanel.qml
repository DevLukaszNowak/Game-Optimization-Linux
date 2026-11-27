pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import "../../components"
import "../.." as App

// Per-game HelixSR through the official release's own installer bridge.
ScrollView {
    id: panel
    objectName: "helixSrPanel"
    property var controller
    property var gameData: ({})
    readonly property var scrollFlickable: contentItem
    readonly property string gameId: String(gameData && gameData.id || "")
    property var statusData: ({})
    property string errorMessage: ""
    readonly property var job: statusData.job || ({})
    readonly property bool running: job.state === "running"
    readonly property var release: statusData.release || ({})
    readonly property var game: statusData.game || ({})
    readonly property var gpu: statusData.gpu || ({})
    readonly property string installed: String(game.installed || "")
    readonly property var blockers: statusData.blockers || []
    readonly property var settingsValues: (statusData.settings || {}).values || ({})
    readonly property var ways: game.ways || []
    property string way: ""

    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    function refresh(force) {
        if (!controller || !controller.helixSrStatus || !gameId) return
        var previous = String(job.state || "")
        statusData = controller.helixSrStatus(gameId, Boolean(force)) || ({})
        if (!way || ways.indexOf(way) < 0) way = installed || String(game.recommended || ways[0] || "")
        if (previous === "running" && job.state !== "running") controller.helixSrStatus(gameId, true)
    }
    function start(action, values) {
        if (!controller || !controller.startHelixSrAction(gameId, action, values || ({})))
            errorMessage = qsTr("Another HelixSR task is still running")
        else
            errorMessage = ""
        refresh(false)
    }
    function setting(key, value) {
        var values = {}
        values[key] = value
        start("settings", {values: values})
    }
    function gpuText() {
        switch (String(gpu.level || "")) {
        case "tested": return qsTr("Tested by HelixSR")
        case "expected": return qsTr("Expected to work")
        case "may_work": return qsTr("May work")
        case "experimental": return qsTr("Experimental")
        case "not_needed": return qsTr("Not needed")
        default: return qsTr("Not listed")
        }
    }
    function mib(bytes) { return (Number(bytes || 0) / 1048576).toFixed(0) }
    function jobText() {
        var action = String(job.action || "")
        var names = {download: qsTr("Downloading HelixSR"), "import": qsTr("Importing HelixSR"), setup: qsTr("Building HelixSR on this PC"),
                     install: qsTr("Installing HelixSR"), remove: qsTr("Removing HelixSR"),
                     rollback: qsTr("Going back to the previous version"),
                     "frame-generation": qsTr("Changing frame generation"), settings: qsTr("Saving settings")}
        var name = names[action] || action
        if (job.state === "running" && job.total)
            return qsTr("%1: %2% (%3 of %4 MiB)").arg(name).arg((100 * Number(job.progress || 0)).toFixed(0)).arg(mib(job.received)).arg(mib(job.total))
        if (job.state === "running") return name + "…"
        if (job.state === "cancelled") return qsTr("%1: cancelled").arg(name)
        if (job.state === "failed") return qsTr("%1 failed: %2").arg(name).arg(String(job.error || ""))
        if (job.state === "complete") return qsTr("%1: done").arg(name)
        return ""
    }

    Component.onCompleted: refresh(true)
    onGameIdChanged: { statusData = ({}); way = ""; errorMessage = ""; refresh(true) }
    Timer { interval: panel.running ? 700 : 2500; repeat: true; running: panel.visible; onTriggered: panel.refresh(false) }

    FileDialog { id: importDialog; title: qsTr("Select the official HelixSR ZIP"); nameFilters: ["HelixSR (HelixSR-*.zip)"]
        onAccepted: panel.start("import", {acceptLicense: true, path: selectedFile.toString()}) }

    ColumnLayout {
        width: panel.availableWidth
        spacing: 14

        SurfaceCard {
            objectName: "helixSrCard"
            Layout.fillWidth: true
            padding: 18
            contentItem: ColumnLayout {
                spacing: 10
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: "HelixSR"; color: App.Theme.text; font.pixelSize: 20; font.bold: true }
                    StatusBadge { objectName: "helixSrGpuBadge"; text: panel.gpuText()
                        status: panel.gpu.level === "tested" || panel.gpu.level === "expected" ? "ready" : "warning" }
                }
                Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                    text: qsTr("Runs NVIDIA's DLSS and AMD's FSR 4 networks as ordinary compute shaders on cards without official support. Pick DLSS in the game; Insert opens HelixSR Scaler's menu with HLX DLSS, Preset K, HLX FSR 4 and HLX FSR 4 Full.") }
                Label { objectName: "helixSrGpu"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                    text: String(panel.gpu.gpu || "") + " · " + String(panel.gpu.detail || "") }

                // Not downloaded yet: license first.
                ColumnLayout { objectName: "helixSrDownload"; Layout.fillWidth: true; spacing: 8
                    visible: panel.statusData.success === true && !panel.statusData.downloaded
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.text
                        text: qsTr("HelixSR is freeware under the HelixSR Freeware License, without source code. GameOpti downloads the official release from GitHub, checks its SHA-256 digest and keeps it unmodified. HelixSR Scaler, its OptiScaler-based part, is GPL-3.0.") }
                    TextArea { Layout.fillWidth: true; readOnly: true; selectByMouse: true; background: null
                        color: App.Theme.textMuted; text: String(panel.statusData.licenseUrl || "") }
                    CheckBox { id: licenseCheck; objectName: "helixSrLicenseCheck"; Layout.fillWidth: true
                        text: qsTr("I accept the HelixSR Freeware License") }
                    Flow { Layout.fillWidth: true; spacing: 8
                        AppButton { objectName: "helixSrDownloadButton"; kind: "primary"; text: qsTr("Download HelixSR")
                            enabled: licenseCheck.checked && !panel.running
                            onClicked: panel.start("download", {acceptLicense: true}) }
                        AppButton { objectName: "helixSrImportButton"; text: qsTr("Import downloaded ZIP…")
                            enabled: licenseCheck.checked && !panel.running
                            onClicked: importDialog.open() }
                    }
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
                        text: qsTr("Import takes the HelixSR-<version>.zip from the HelixSR release page; GameOpti checks it against the release's SHA-256 before using it.") }
                }

                // Downloaded, network not built yet.
                ColumnLayout { objectName: "helixSrSetup"; Layout.fillWidth: true; spacing: 8
                    visible: Boolean(panel.statusData.downloaded) && panel.release.network_ready === false
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.text
                        text: qsTr("HelixSR %1 is downloaded. Its setup builds the networks on this PC once:").arg(String(panel.release.version || "")) }
                    Label { objectName: "helixSrSetupDownloads"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                        text: "• " + [qsTr("NVIDIA's DLSS DLL from NVIDIA's GitHub, under NVIDIA's license; what is built from it stays on this PC and must not be shared"),
                                      qsTr("AMD's driver package, to build HLX FSR 4 from AMD's FSR 4 file"),
                                      qsTr("Microsoft's DirectX Shader Compiler, run through Proton or Wine"),
                                      qsTr("a portable Python with numpy, only if the system has none")].join("\n• ") }
                    CheckBox { id: presetK; Layout.fillWidth: true; text: qsTr("Also build Preset K (sharper, about 2.5x the cost; takes many minutes)") }
                    CheckBox { id: vulkanKernels; Layout.fillWidth: true; text: qsTr("Also build HLX DLSS's Vulkan kernels (for Vulkan games; slow)") }
                    CheckBox { id: setupConsent; objectName: "helixSrSetupConsent"; Layout.fillWidth: true
                        text: qsTr("I agree to these downloads and to NVIDIA's and AMD's licenses") }
                    AppButton { objectName: "helixSrSetupButton"; kind: "primary"; text: qsTr("Build HelixSR")
                        enabled: setupConsent.checked && !panel.running
                        onClicked: panel.start("setup", {consent: true, presetK: presetK.checked, vulkan: vulkanKernels.checked}) }
                }

                // Per-game install.
                ColumnLayout { objectName: "helixSrGame"; Layout.fillWidth: true; spacing: 8
                    visible: panel.release.network_ready === true
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.text
                        text: panel.installed
                            ? qsTr("Installed in this game: %1 (HelixSR %2)").arg(panel.installed === "scaler" ? "HelixSR Scaler" : qsTr("FSR drop-in")).arg(String(panel.game.version || "-"))
                            : qsTr("Not installed in this game. HelixSR %1 is ready.").arg(String(panel.release.version || "")) }
                    Label { objectName: "helixSrBlockers"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
                        visible: panel.blockers.length > 0
                        text: panel.blockers.join("\n") }
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.danger
                        visible: Boolean(panel.statusData.gameError || panel.statusData.error)
                        text: String(panel.statusData.gameError || panel.statusData.error || "") }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Way")
                        description: panel.way === "fsr" ? qsTr("Replaces only the game's FSR 3.1 file with HLX FSR 4. Pick AMD FSR in the game.")
                                                         : qsTr("HelixSR Scaler takes over the game's DLSS, FSR or XeSS option. Pick DLSS in the game.")
                        AppComboBox { objectName: "helixSrWay"; Layout.preferredWidth: 220
                            model: panel.ways.map(function(w) { return w === "fsr" ? qsTr("FSR drop-in") : "HelixSR Scaler" })
                            currentIndex: Math.max(0, panel.ways.indexOf(panel.way))
                            enabled: panel.ways.length > 1 && !panel.running
                            onActivated: function(index) { panel.way = panel.ways[index] } }
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("HelixSR frame generation")
                        description: qsTr("2x up to 6x, for games with DLSS Frame Generation. AMD FSR and Intel XeSS frame generation stay in HelixSR Scaler's menu.")
                        visible: panel.way === "scaler" && panel.game.fg_possible !== false
                        AppSwitch { objectName: "helixSrFrameGeneration"
                            checked: panel.game.frame_generation === "on"
                            enabled: !panel.running
                            onToggled: if (panel.installed === "scaler") panel.start("frame-generation", {enabled: checked}) }
                    }
                    Flow { Layout.fillWidth: true; spacing: 8
                        AppButton { objectName: "helixSrInstallButton"; kind: "primary"
                            text: panel.installed ? qsTr("Update / reinstall") : qsTr("Install HelixSR")
                            enabled: !panel.running && panel.blockers.length === 0 && panel.ways.length > 0
                            onClicked: panel.start("install", {way: panel.way,
                                frameGeneration: panel.way === "scaler" ? (helixFg.checked ? "on" : "off") : ""}) }
                        AppButton { objectName: "helixSrRemoveButton"; text: qsTr("Remove HelixSR"); visible: Boolean(panel.installed)
                            enabled: !panel.running; onClicked: panel.start("remove", {}) }
                        AppButton { text: qsTr("Go back to the previous version"); visible: Boolean(panel.installed) && Boolean(panel.game.previous)
                            enabled: !panel.running; onClicked: panel.start("rollback", {}) }
                    }
                    CheckBox { id: helixFg; visible: !panel.installed && panel.way === "scaler" && panel.game.fg_possible !== false
                        text: qsTr("Turn on HelixSR frame generation when installing") }
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textMuted
                        text: qsTr("Before the first install GameOpti keeps its own copy of every game file HelixSR may replace, and puts back any that is missing after removal.") }
                }

                // Settings of the installed way.
                ColumnLayout { objectName: "helixSrSettings"; Layout.fillWidth: true; spacing: 6
                    visible: Boolean(panel.installed) && Boolean(panel.statusData.settings)
                    Label { text: qsTr("Settings"); color: App.Theme.text; font.bold: true }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Wave size"); description: qsTr("Leave on auto unless the picture is broken.")
                        AppComboBox { readonly property string key: panel.installed === "scaler" ? "HelixSR.WaveSize" : "Compatibility.WaveSize"
                            readonly property var values: panel.installed === "scaler" ? ["auto", "64", "32"] : ["auto", "default", "64", "32"]
                            Layout.preferredWidth: 220; model: values
                            currentIndex: Math.max(0, values.indexOf(String(panel.settingsValues[key] || "auto")))
                            enabled: !panel.running; onActivated: function(index) { panel.setting(key, values[index]) } }
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Frame generation quality"); visible: panel.installed === "scaler"
                        description: qsTr("Best keeps NVIDIA's full frame generation; fast and fastest trade quality for speed.")
                        AppComboBox { readonly property var values: ["off", "fast", "fastest"]
                            Layout.preferredWidth: 220; model: [qsTr("Best"), qsTr("Fast"), qsTr("Fastest")]
                            currentIndex: Math.max(0, values.indexOf(String(panel.settingsValues["HelixSR.QuickFlow"] || "off")))
                            enabled: !panel.running; onActivated: function(index) { panel.setting("HelixSR.QuickFlow", values[index]) } }
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Sharpening"); visible: panel.installed === "fsr"
                        AppComboBox { readonly property var values: ["off", "nvidia", "rcas"]
                            Layout.preferredWidth: 220; model: [qsTr("Off"), "NVIDIA", "RCAS"]
                            currentIndex: Math.max(0, values.indexOf(String(panel.settingsValues["Sharpening.Sharpener"] || "off")))
                            enabled: !panel.running; onActivated: function(index) { panel.setting("Sharpening.Sharpener", values[index]) } }
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Sharpness"); visible: panel.installed === "fsr"
                        AppSlider { Layout.preferredWidth: 220; from: 0; to: 1; stepSize: 0.05
                            value: Number(panel.settingsValues["Sharpening.Sharpness"] || 0)
                            enabled: !panel.running; onMoved: panel.setting("Sharpening.Sharpness", value.toFixed(2)) }
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Use the game's sharpening slider"); visible: panel.installed === "fsr"
                        AppSwitch { checked: String(panel.settingsValues["Sharpening.UseGameSlider"] || "") === "true"
                            enabled: !panel.running; onToggled: panel.setting("Sharpening.UseGameSlider", checked ? "true" : "false") }
                    }
                    Label { Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; color: App.Theme.textMuted
                        text: qsTr("Settings file: %1").arg(String((panel.statusData.settings || {}).path || "")) }
                }

                // Task progress.
                ColumnLayout { objectName: "helixSrJob"; Layout.fillWidth: true; spacing: 6
                    visible: Boolean(panel.jobText()) || Boolean(panel.errorMessage)
                    Label { objectName: "helixSrJobText"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                        color: panel.job.state === "failed" || panel.errorMessage ? App.Theme.danger : App.Theme.text
                        text: panel.errorMessage || panel.jobText() }
                    AppProgressBar { objectName: "helixSrProgress"; Layout.fillWidth: true; visible: panel.running
                        indeterminateMode: panel.job.progress === undefined; value: Number(panel.job.progress || 0) }
                    TextArea { Layout.fillWidth: true; readOnly: true; selectByMouse: true; wrapMode: Text.WrapAnywhere; background: null
                        color: App.Theme.textMuted; font.pixelSize: App.Theme.fontCaption
                        visible: text.length > 0; text: String(panel.job.logTail || "") }
                    AppButton { objectName: "helixSrCancel"; text: qsTr("Cancel"); visible: panel.running && ["download", "setup"].indexOf(String(panel.job.action)) >= 0
                        onClicked: panel.controller.cancelHelixSrAction() }
                }
            }
        }
    }
}
