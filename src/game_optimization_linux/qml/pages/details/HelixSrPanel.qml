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
    readonly property var methods: game.reportedWays || ways
    readonly property var methodErrors: statusData.methodErrors || ({})
    readonly property bool scalerBuildAvailable: methods.indexOf("scaler") >= 0
                                                && statusData.scalerPackageAvailable !== false
    readonly property string installBlockReason: {
        if (running) return qsTr("Wait for the current HelixSR task to finish.")
        if (checking) return qsTr("Checking this game's HelixSR installation…")
        if (blockers.length > 0) return blockers.map(reason => App.I18n.message(reason)).join("\n")
        if (statusData.gameError || statusData.error) return String(statusData.gameError || statusData.error)
        if (!executable) return qsTr("Choose the EXE that starts the game.")
        if (statusData.backup && statusData.backup.directory && statusData.backup.directory !== statusData.executableDir)
            return qsTr("The saved backup belongs to a different executable folder.")
        if (setupSection.optionalSelected) return qsTr("Build the selected components before applying them to this game.")
        if (ways.indexOf(way) < 0)
            return methodErrors[way] ? App.I18n.message(methodErrors[way]) : qsTr("Choose an available HelixSR method.")
        return ""
    }
    readonly property var executableCandidates: statusData.executableCandidates || []
    readonly property string executable: String(statusData.executable || "")
    readonly property bool checking: statusData.checking === true
    property string way: ""
    property string fgInstallChoice: ""
    readonly property bool modernFgKnown: ["complete", "incomplete"].indexOf(game.fg_bundle_state) >= 0
                                          || ["complete", "incomplete"].indexOf(game.fg_files_state) >= 0
                                          || game.fg_configured === true

    function frameGenerationPreference() {
        if (way !== "scaler") return ""
        if (fgInstallChoice) return fgInstallChoice
        return installed === "scaler" ? "" : "off"
    }

    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

    function refresh(force) {
        if (!controller || !controller.helixSrStatus || !gameId) return
        var previous = String(job.state || "")
        statusData = controller.helixSrStatus(gameId, Boolean(force)) || ({})
        if (previous === "running" && job.state !== "running") {
            if (job.action === "install" && job.state === "complete")
                fgInstallChoice = ""
            statusData = controller.helixSrStatus(gameId, true) || ({})
        }
        if (methods.indexOf(way) < 0)
            way = methods.indexOf(installed) >= 0 ? installed : String(game.recommended || methods[0] || "")
    }
    function start(action, values) {
        var options = values || ({})
        if (executable && ["install", "remove", "rollback", "frame-generation", "settings"].indexOf(action) >= 0)
            options.executable = executable
        if (!controller || !controller.startHelixSrAction(gameId, action, options))
            errorMessage = qsTr("Another HelixSR task is still running")
        else
            errorMessage = ""
        refresh(false)
    }
    function retrySetup() {
        start("setup", Object.assign({}, panel.job.setupOptions))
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
                     "select-executable": qsTr("Selecting the game executable"),
                     install: qsTr("Installing HelixSR"), remove: qsTr("Removing HelixSR"),
                     rollback: qsTr("Going back to the previous version"),
                     "frame-generation": qsTr("Changing frame generation"), settings: qsTr("Saving settings")}
        var name = names[action] || action
        if (job.state === "running" && job.total)
            return qsTr("%1: %2% (%3 of %4 MiB)").arg(name).arg((100 * Number(job.progress || 0)).toFixed(0)).arg(mib(job.received)).arg(mib(job.total))
        if (job.state === "running") return name + "…"
        if (job.state === "cancelled") return qsTr("%1: cancelled").arg(name)
        if (job.state === "failed") return qsTr("%1 failed: %2").arg(name).arg(App.I18n.message(job.error))
        if (job.state === "complete") return qsTr("%1: done").arg(name)
        return ""
    }

    Component.onCompleted: refresh(true)
    onExecutableChanged: fgInstallChoice = ""
    onGameIdChanged: { statusData = ({}); way = ""; fgInstallChoice = ""; errorMessage = ""; refresh(true) }
    Timer { interval: panel.running ? 700 : 2500; repeat: true; running: panel.visible; onTriggered: panel.refresh(false) }

    FileDialog { id: importDialog; title: qsTr("Select the official HelixSR ZIP"); nameFilters: ["HelixSR (HelixSR-*.zip)"]
        onAccepted: panel.start("import", {acceptLicense: true, path: selectedFile.toString()}) }
    FileDialog {
        id: executableDialog
        objectName: "helixSrExecutableDialog"
        title: qsTr("Choose the game executable")
        nameFilters: [qsTr("Windows executables (*.exe *.EXE)")]
        options: FileDialog.DontUseNativeDialog
        onAccepted: panel.start("select-executable", {path: selectedFile.toString()})
    }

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
                    text: qsTr("Runs NVIDIA's DLSS and AMD's FSR 4 networks as compute shaders on cards without official support.") }
                Label { objectName: "helixSrGpu"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                    text: [panel.gpu.gpu && panel.gpu.gpu !== "Unknown" ? App.I18n.cardName(panel.gpu.gpu) : "",
                           App.I18n.message(panel.gpu.detail || "")].filter(Boolean).join(" · ") }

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

                ColumnLayout {
                    id: modelInfo
                    property bool expanded: false
                    Layout.fillWidth: true
                    visible: panel.statusData.downloaded === true
                    AppButton { text: modelInfo.expanded ? qsTr("Hide model descriptions") : qsTr("Models and frame generation")
                        onClicked: modelInfo.expanded = !modelInfo.expanded }
                    AppButton { text: qsTr("HelixSR help")
                        visible: Boolean(panel.controller && panel.controller.openHelp)
                        onClicked: panel.controller.openHelp("helixsr") }
                    Label { visible: modelInfo.expanded; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                        text: qsTr("HLX DLSS (Model E) scales the rendered image with NVIDIA's Model E on GPU compute shaders. Build it locally before using Scaler.") }
                    Label { visible: modelInfo.expanded; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                        text: qsTr("Preset K is a sharper optional HLX DLSS model. It requires a separate build and can take more GPU time per frame.") }
                    Label { visible: modelInfo.expanded; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                        text: qsTr("HLX FSR 4 uses a smaller AMD model. HLX FSR 4 Full uses the full model and needs a supported GPU. The official package supplies both. Pick the model in Scaler's menu.") }
                    Label { visible: modelInfo.expanded; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
                        text: qsTr("HelixSR-FG adds interpolated frames in compatible DX12 games with DLSS Frame Generation. The package includes its provider. Enable it for the game separately.") }
                }

                // Per-game install.
                ColumnLayout { objectName: "helixSrGame"; Layout.fillWidth: true; spacing: 8
                    visible: Boolean(panel.statusData.downloaded && panel.statusData.game)
                             || Boolean(panel.release.network_ready || panel.release.hlx_ready)
                    Label { objectName: "helixSrFilesState"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.text
                        text: panel.installed
                            ? qsTr("Game files installed: %1 (HelixSR %2)").arg(panel.installed === "scaler" ? "HelixSR Scaler" : qsTr("FSR drop-in")).arg(String(panel.game.version || "-"))
                            : panel.release.network_ready
                              ? qsTr("Not installed in this game. HelixSR %1 is ready.").arg(String(panel.release.version || ""))
                              : panel.ways.indexOf("fsr") >= 0
                                ? qsTr("FSR drop-in is ready for compatible games.")
                                : qsTr("Choose a HelixSR method for this game.") }
                    Label {
                        objectName: "helixSrRuntimeState"
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        visible: Boolean(panel.installed)
                        color: App.Theme.textSecondary
                        text: panel.installed === "fsr"
                              ? qsTr("In-game operation unverified. Select AMD FSR in the game and check this session in HLX_FSR.log or OptiScaler.log next to the replacement DLL.")
                              : qsTr("In-game operation unverified. Check the selected upscaler in HelixSR Scaler's menu (Insert).")
                    }
                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Game executable")
                        description: panel.executable || qsTr("Choose the EXE that starts the game.")
                        RowLayout {
                            AppComboBox {
                                objectName: "helixSrExecutable"
                                Layout.preferredWidth: 220
                                model: panel.executableCandidates
                                currentIndex: panel.executableCandidates.indexOf(panel.executable)
                                enabled: count > 1 && !panel.running && !panel.checking
                                onActivated: function(index) {
                                    panel.start("select-executable", {path: panel.executableCandidates[index]})
                                }
                            }
                            AppButton {
                                objectName: "helixSrBrowseExe"
                                text: qsTr("Browse…")
                                enabled: Boolean(panel.statusData.gameRootUrl) && !panel.running && !panel.checking
                                onClicked: {
                                    executableDialog.currentFolder = panel.statusData.gameRootUrl
                                    executableDialog.open()
                                }
                            }
                        }
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("Way")
                        description: panel.way === "fsr" ? qsTr("Replaces only the game's FSR 3.1 file with HLX FSR 4. Pick AMD FSR in the game.")
                                                         : qsTr("HelixSR Scaler uses the game's DLSS, FSR or XeSS setting as input. Press Insert to choose the upscaler in Scaler.")
                        AppComboBox { objectName: "helixSrWay"; Layout.preferredWidth: 220
                            model: panel.methods.map(function(w) { return w === "fsr" ? qsTr("FSR drop-in") : "HelixSR Scaler" })
                            currentIndex: panel.methods.indexOf(panel.way)
                            enabled: panel.methods.length > 1 && !panel.running && !panel.checking
                            onActivated: function(index) { panel.way = panel.methods[index] } }
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: panel.way === "fsr" && panel.scalerBuildAvailable
                        wrapMode: Text.WordWrap
                        color: App.Theme.textSecondary
                        text: qsTr("HLX DLSS, Preset K and native Vulkan shaders are available through HelixSR Scaler.")
                    }
                    AppButton {
                        objectName: "helixSrChooseScaler"
                        text: qsTr("Choose HelixSR Scaler")
                        visible: panel.way === "fsr" && panel.scalerBuildAvailable
                        enabled: !panel.running && !panel.checking
                        onClicked: panel.way = "scaler"
                    }
                    ColumnLayout {
                        id: setupSection
                        objectName: "helixSrSetup"
                        Layout.fillWidth: true
                        spacing: 8
                        readonly property bool forScaler: panel.way === "scaler" && panel.scalerBuildAvailable
                        readonly property bool needsNetwork: panel.release.network_ready === false
                            && (forScaler || panel.way === "fsr" && panel.release.hlx_ready == null)
                        readonly property bool needsDropIn: panel.way === "fsr" && panel.release.hlx_ready === false
                        readonly property bool canAddPreset: forScaler && panel.release.k_available === true && panel.release.k_ready !== true
                        readonly property bool canAddVulkan: forScaler && panel.release.vulkan_available === true && panel.release.vulkan_ready !== true
                        readonly property bool canBuildFg: forScaler && panel.release.fg_available === true && panel.release.fg_ready !== true
                        readonly property bool optionalSelected: canAddPreset && presetK.checked
                            || canAddVulkan && vulkanKernels.checked || canBuildFg && buildFg.checked
                        readonly property bool buildSelected: needsNetwork || needsDropIn || optionalSelected
                        visible: needsNetwork || needsDropIn || canAddPreset || canAddVulkan || canBuildFg
                        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.text
                            text: setupSection.needsNetwork
                                  ? qsTr("HelixSR %1 is downloaded. Its setup builds HLX DLSS on this PC.").arg(String(panel.release.version || ""))
                                  : setupSection.needsDropIn
                                    ? qsTr("Build the FSR drop-in before applying it to the game.")
                                    : qsTr("Optional build components") }
                        Label { objectName: "helixSrSetupDownloads"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                            color: App.Theme.textSecondary
                            text: "• " + [qsTr("NVIDIA's DLSS DLL from NVIDIA's GitHub, under NVIDIA's license; what is built from it stays on this PC and must not be shared"),
                                          qsTr("Microsoft's DirectX Shader Compiler, run through Proton or Wine"),
                                          qsTr("a portable Python with numpy, only if the system has none")].join("\n• ") }
                        CheckBox { id: presetK; objectName: "helixSrPresetK"; visible: setupSection.canAddPreset
                            Layout.fillWidth: true; text: qsTr("Build Preset K") }
                        CheckBox { id: vulkanKernels; objectName: "helixSrVulkan"; visible: setupSection.canAddVulkan
                            Layout.fillWidth: true; text: qsTr("Build native Vulkan shaders for HLX DLSS") }
                        CheckBox { id: buildFg; objectName: "helixSrBuildFg"; visible: setupSection.canBuildFg
                            Layout.fillWidth: true; text: qsTr("Build the release's optional frame generation files") }
                        CheckBox { id: setupConsent; objectName: "helixSrSetupConsent"; Layout.fillWidth: true
                            text: qsTr("I agree to these downloads and to NVIDIA's and AMD's licenses") }
                        AppButton { objectName: "helixSrSetupButton"; kind: "primary"
                            text: setupSection.needsDropIn ? qsTr("Build FSR drop-in")
                                  : setupSection.needsNetwork ? qsTr("Build HelixSR Scaler")
                                  : qsTr("Build selected components")
                            enabled: setupConsent.checked && setupSection.buildSelected && !panel.running
                            onClicked: panel.start("setup", {consent: true, presetK: setupSection.canAddPreset && presetK.checked,
                                    vulkan: setupSection.canAddVulkan && vulkanKernels.checked,
                                    buildFg: setupSection.canBuildFg && buildFg.checked}) }
                        Label {
                            objectName: "helixSrBuildBlockReason"
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            color: App.Theme.textSecondary
                            visible: !panel.running && (!setupSection.buildSelected || !setupConsent.checked)
                            text: setupSection.buildSelected ? qsTr("Confirm the downloads and licenses to enable building.")
                                  : qsTr("Select a component to build.")
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: panel.way === "scaler" && panel.ways.indexOf("scaler") >= 0 && !setupSection.visible
                        wrapMode: Text.WordWrap
                        color: App.Theme.textSecondary
                        text: qsTr("HelixSR Scaler is built and ready to apply to this game.")
                    }
                    TextField { Layout.fillWidth: true; readOnly: true; selectByMouse: true
                        visible: text.length > 0
                        text: String(panel.game.launch_options || "")
                        Accessible.name: qsTr("Steam launch options for HelixSR") }
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: panel.installed === "scaler" && panel.way === "scaler" && panel.modernFgKnown
                        SettingRow { Layout.fillWidth: true; title: qsTr("HelixSR-FG files")
                            Label { objectName: "helixSrFgFilesState"
                                color: panel.game.fg_files_state === "incomplete" ? App.Theme.warning : App.Theme.text
                                text: panel.game.fg_files_state === "complete" ? qsTr("Installed")
                                      : panel.game.fg_files_state === "incomplete" ? qsTr("Incomplete. Reinstall HelixSR Scaler with HelixSR-FG.")
                                      : qsTr("Not installed")
                                Layout.preferredWidth: 260; wrapMode: Text.WordWrap
                            }
                        }
                        SettingRow { Layout.fillWidth: true; title: qsTr("HelixSR-FG configuration")
                            Label { objectName: "helixSrFgConfiguration"; color: App.Theme.text
                                text: panel.game.fg_configured ? qsTr("Selected in OptiScaler") : qsTr("Not selected in OptiScaler")
                            }
                        }
                        Label { objectName: "helixSrFgRuntime"; Layout.fillWidth: true; wrapMode: Text.WordWrap
                            color: App.Theme.textMuted
                            text: qsTr("Check Current DLSSG state in the game. It must show ON to confirm frame generation is active.")
                        }
                    }
                    Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.warning
                        visible: panel.way === "scaler" && panel.game.fg_bundle_state === "incomplete"
                        text: qsTr("This HelixSR release has incomplete frame generation files.")
                    }
                    SettingRow { Layout.fillWidth: true; title: qsTr("HelixSR frame generation")
                        description: qsTr("2x up to 6x, for games with DLSS Frame Generation. AMD FSR and Intel XeSS frame generation stay in HelixSR Scaler's menu.")
                        visible: panel.installed === "scaler" && panel.way === "scaler"
                                 && panel.game.fg_possible !== false
                                 && (panel.modernFgKnown ? panel.game.fg_files_state === "complete"
                                     : panel.game.fg_installed !== false || panel.release.fg_ready === true)
                        AppSwitch { objectName: "helixSrFrameGeneration"
                            checked: panel.game.frame_generation === "on"
                            enabled: !panel.running && !panel.checking
                            onToggled: if (panel.installed === "scaler") panel.start("frame-generation", {enabled: checked}) }
                    }
                    CheckBox { id: helixFg; objectName: "helixSrInstallWithFg"
                        visible: panel.way === "scaler" && panel.game.fg_possible === true
                                 && (panel.modernFgKnown
                                     ? panel.game.fg_bundle_state === "complete" || panel.game.fg_custom_installed === true
                                       || panel.game.fg_configured === true
                                     : panel.installed !== "scaler" || panel.game.fg_bundled === true)
                        checked: panel.fgInstallChoice ? panel.fgInstallChoice === "on"
                                 : panel.game.fg_custom_installed === true || panel.game.fg_configured === true
                        enabled: !panel.running && !panel.checking
                        text: qsTr("Include HelixSR-FG when installing")
                        onClicked: panel.fgInstallChoice = checked ? "on" : "off"
                    }
                    Label {
                        objectName: "helixSrBlockers"
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        color: App.Theme.warning
                        visible: Boolean(panel.installBlockReason)
                        text: panel.installBlockReason
                    }
                    Flow { Layout.fillWidth: true; spacing: 8
                        AppButton { objectName: "helixSrInstallButton"; kind: "primary"
                            text: panel.installed && panel.installed !== panel.way
                                  ? (panel.way === "scaler" ? qsTr("Apply HelixSR Scaler") : qsTr("Apply FSR drop-in"))
                                  : panel.installed ? qsTr("Update / reinstall") : qsTr("Install HelixSR")
                            enabled: !panel.installBlockReason
                            onClicked: panel.start("install", {way: panel.way,
                                frameGeneration: panel.frameGenerationPreference()}) }
                        AppButton { objectName: "helixSrRemoveButton"
                            text: panel.installed ? qsTr("Remove HelixSR") : qsTr("Restore game files")
                            visible: Boolean(panel.installed || panel.statusData.backup && panel.statusData.backup.directory)
                            enabled: !panel.running; onClicked: panel.start("remove", {}) }
                        AppButton { text: qsTr("Go back to the previous version"); visible: Boolean(panel.installed) && Boolean(panel.game.previous)
                            enabled: !panel.running; onClicked: panel.start("rollback", {}) }
                    }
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
                    Label {
                        objectName: "helixSrSetupDiagnostic"
                        readonly property var diagnostic: panel.job.diagnostics || ({})
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        visible: panel.job.state === "failed" && Boolean(diagnostic.stage)
                        color: App.Theme.warning
                        text: qsTr("Stage: %1 · shaders: %2 · DXC: %3").arg(String(diagnostic.stage || "setup"))
                              .arg(String((diagnostic.shaders || []).join(", ") || diagnostic.shader || qsTr("unknown")))
                              .arg(String((diagnostic.dxc || {}).selectedDxc || qsTr("unknown")))
                    }
                    AppButton { objectName: "helixSrRetrySetup"; text: qsTr("Retry setup")
                        visible: (panel.job.state === "failed" || panel.job.state === "cancelled")
                                 && panel.job.action === "setup" && Boolean(panel.job.setupOptions)
                        enabled: !panel.running; onClicked: panel.retrySetup() }
                    AppProgressBar { objectName: "helixSrProgress"; Layout.fillWidth: true; visible: panel.running
                        indeterminateMode: panel.job.progress === undefined; value: Number(panel.job.progress || 0) }
                    TextArea { Layout.fillWidth: true; readOnly: true; selectByMouse: true; wrapMode: Text.WrapAnywhere; background: null
                        color: App.Theme.textMuted; font.pixelSize: App.Theme.fontCaption
                        visible: text.length > 0; text: String(panel.job.logTail || "").split("\n").map(line => App.I18n.message(line)).join("\n") }
                    AppButton { objectName: "helixSrCancel"; text: qsTr("Cancel"); visible: panel.running && ["download", "setup"].indexOf(String(panel.job.action)) >= 0
                        onClicked: panel.controller.cancelHelixSrAction() }
                }
            }
        }
    }
}
