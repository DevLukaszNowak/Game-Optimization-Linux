pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

SurfaceCard {
    id: section
    signal integrationRequested()
    signal advancedRequested()
    property var controller
    property var gameData: ({})
    property bool canShowAdvanced: false
    readonly property bool detailsOpen: canShowAdvanced && advanced
    readonly property var commonIds: ["wayland", "disable_hdr", "prefer_sdl", "proton_log"]
    readonly property var commonEntries: entries.filter(entry => commonIds.indexOf(entry.id) >= 0)
    readonly property var advancedEntries: detailsOpen
        ? entries.filter(entry => category(entry) === categoryIndex && commonIds.indexOf(entry.id) < 0)
        : []
    readonly property string gameId: String(gameData && gameData.id || "")
    property var entries: []
    property var states: ({})
    property var savedStates: ({})
    property var information: ({})
    property var previewData: ({})
    property int categoryIndex: 0
    property bool advanced: false
    property bool dirty: false
    property bool previewed: false
    property string errorMessage: ""
    readonly property int bodySize: 13
    readonly property int captionSize: 12
    readonly property var categories: [qsTr("Display and input"), qsTr("Latency"), qsTr("Diagnostics"), qsTr("Compatibility")]
    padding: 14
    readonly property bool canSave: dirty && previewed && !(previewData.conflicts || []).length && !(previewData.unsupported || []).length

    function labelFor(id, fallback) {
        var labels = {
            "wayland": qsTr("Native Wayland"), "disable_hdr": qsTr("Disable HDR reporting"),
            "prefer_sdl": qsTr("Prefer SDL controller input"), "low_latency": qsTr("Low Latency Layer"),
            "latency_reflex": qsTr("Expose Reflex through the layer"), "no_ntsync": qsTr("Disable ntsync"),
            "use_wined3d": qsTr("Use WineD3D"), "proton_log": qsTr("Proton logging"),
            "no_esync": qsTr("Disable esync"), "no_fsync": qsTr("Disable fsync"),
            "disable_nvapi": qsTr("Disable NVAPI"), "hide_nvidia_gpu": qsTr("Hide NVIDIA GPU"),
            "large_address_aware": qsTr("Force large-address awareness"), "old_gl_string": qsTr("Use old OpenGL string"),
            "steam_deck_spoof": qsTr("Steam Deck spoof"), "fsr4_upgrade": qsTr("FSR 4 upgrade"),
            "rdna3_wmma_workaround": qsTr("RDNA3 WMMA workaround")
        }
        return labels[id] || fallback
    }
    function descriptionFor(id) {
        var help = {
            "wayland": qsTr("Requires a Wayland session and winewayland in the selected runner. Keep Default with Gamescope. Some overlays and launchers may need XWayland."),
            "disable_hdr": qsTr("Workaround for incorrect HDR detection in DXVK/DXGI. Default keeps automatic detection. Configure HDR in the display, compositor and game; this switch cannot add HDR support."),
            "prefer_sdl": qsTr("Use the runner's SDL controller path instead of HIDRAW/Steam Input. Mappings, vibration and special controller features may change. Use for input compatibility."),
            "low_latency": qsTr("Requires the bundled Vulkan layer for the game's architecture and a game using Anti-Lag 2 or Reflex. Enable that option in the game. Layer loading alone does not prove lower latency."),
            "latency_reflex": qsTr("Select Reflex instead of Anti-Lag 2 in Low Latency Layer. Requires the layer, compatible DXVK-NVAPI and game support. No GPU identity spoofing is applied; the game may not expose Reflex."),
            "no_ntsync": qsTr("Synchronization workaround for runners supporting ntsync. Default lets the runner choose. Disabling fsync or esync alone does not disable ntsync; the kernel and /dev/ntsync must also support it."),
            "use_wined3d": qsTr("OpenGL fallback for Direct3D 9/10/11 instead of DXVK. Does not replace the Direct3D 12 renderer. Vulkan layers and external Vulkan frame generation cannot process this path."),
            "proton_log": qsTr("Write steam-APPID.log for the next launch. Logging can reduce performance and logs may contain personal paths. Turn it back to Default after diagnosis."),
            "no_esync": qsTr("Disable esync for compatibility testing. Newer runners may prefer ntsync or fsync, so this override may not affect the chosen path."),
            "no_fsync": qsTr("Disable fsync for compatibility testing. Default keeps the runner's selection; newer runners may use ntsync instead."),
            "disable_nvapi": qsTr("Disable NVAPI for compatibility testing. Conflicts with Reflex through NVAPI and can remove DLSS or other NVIDIA features."),
            "hide_nvidia_gpu": qsTr("Hide NVIDIA identity to work around a game's vendor-specific path. Can hide DLSS/Reflex. Not a general performance setting."),
            "large_address_aware": qsTr("Legacy 32-bit compatibility option. Many Proton versions already enable large-address awareness. Keep Default unless diagnosing a specific game."),
            "old_gl_string": qsTr("Legacy OpenGL version-string workaround for old games. Relevant to WineD3D/OpenGL, not DXVK or Direct3D 12."),
            "steam_deck_spoof": qsTr("Existing experimental override: exposes SteamDeck=1 and can alter a game's interface or graphics choices. Does not turn this computer into a Steam Deck."),
            "fsr4_upgrade": qsTr("Existing experimental profile option. Requires an independently verified runner, upscaler, driver and GPU combination. Configure working upscalers on their dedicated page."),
            "rdna3_wmma_workaround": qsTr("Existing experimental DXIL-SPIRV option. Use only with a documented RDNA3 shader issue and matching components. Other DXIL_SPIRV_CONFIG tokens are preserved.")
        }
        return help[id] || ""
    }
    function category(entry) {
        if (entry.category === "display") return 0
        if (entry.category === "latency") return 1
        if (entry.category === "debug") return 2
        return 3
    }
    function supported(id) { return String(((information.capabilities || {}).support || {})[id] || "unknown") }
    function supportLabel(id) {
        var state = supported(id)
        return state === "present" ? qsTr("Runner support found") : state === "unsupported" ? qsTr("Not found in selected runner") : qsTr("Support not confirmed")
    }
    function conflictText(id) {
        var messages = {
            "wayland_gamescope": qsTr("Native Wine Wayland conflicts with the managed Gamescope path. Keep Wayland at Default or change Gamescope in Optimization."),
            "reflex_requires_layer": qsTr("Reflex mode requires Low Latency Layer to be Enabled."),
            "layer_requires_vulkan": qsTr("Low Latency Layer needs Vulkan. Return WineD3D to Default before enabling it."),
            "reflex_requires_nvapi": qsTr("Reflex mode conflicts with Disable NVAPI."),
            "external_layer_veto": qsTr("The launch environment disables Low Latency Layer. Review DISABLE_LOW_LATENCY_LAYER in the launcher; GameOpti preserves that setting."),
            "latency_stack": qsTr("Another latency layer or external frame generator is selected. Test one latency path at a time before enabling this layer.")
        }
        return messages[id] || id
    }
    function accept(result, replaceDraft) {
        information = result
        entries = result.entries ? Array.from(result.entries) : []
        if (replaceDraft) {
            states = Object.assign({}, result.states || {})
            savedStates = Object.assign({}, result.states || {})
            dirty = false; previewed = false; previewData = ({})
        }
        errorMessage = ""
    }
    function load(force) {
        if (!controller || !controller.getProtonTweaks || !gameId) return
        var result = controller.getProtonTweaks(gameId) || ({})
        if (result.success) accept(result, Boolean(force) || !dirty)
        else errorMessage = String(result.error || qsTr("Proton Tweaks are unavailable"))
    }
    function setState(id, state) {
        var next = Object.assign({}, states)
        if (state === "default") delete next[id]
        else next[id] = state
        states = next; dirty = true; previewed = false; previewData = ({})
    }
    function reset(all) {
        var next = Object.assign({}, states)
        for (var i=0; i<entries.length; i++)
            if (all || (category(entries[i]) === categoryIndex && commonIds.indexOf(entries[i].id) < 0)) delete next[entries[i].id]
        states = next; dirty = true; previewed = false; previewData = ({})
    }
    function preview() {
        if (!controller || !controller.previewProtonTweaks) return
        var result = controller.previewProtonTweaks(gameId, {"states": states}) || ({})
        if (result.success) { previewData=result; previewed=true; errorMessage="" }
        else errorMessage=String(result.error || qsTr("Could not preview changes"))
    }
    function save() {
        if (!previewed) { preview(); return }
        var result=controller.saveProtonTweaks(gameId, {"states":states}) || ({})
        if (result.success) accept(result, true)
        else errorMessage=result.error === "Resolve the marked conflicts before applying" ? qsTr("Resolve the marked conflicts before applying") : String(result.error || qsTr("Could not save Proton Tweaks"))
    }
    function environmentText() {
        var env=previewed ? previewData.environment || {} : information.environment || {}
        return Object.keys(env).sort().map(function(key) { return key+"="+env[key] }).join("\n") || qsTr("No GameOpti overrides")
    }

    component TweakControl: ColumnLayout {
        id: field
        required property var entry
        readonly property string tweakId: String(entry.id)
        property bool showHelp: false
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                text: section.labelFor(field.tweakId, field.entry.label)
                color: App.Theme.text
                font.pixelSize: section.bodySize
                font.weight: Font.DemiBold
                wrapMode: Text.WordWrap
                ToolTip.visible: labelHover.hovered
                ToolTip.text: section.descriptionFor(field.tweakId)
                HoverHandler { id: labelHover }
            }
            AppComboBox {
                objectName: "tweak-" + field.tweakId
                Layout.preferredWidth: 146
                Layout.minimumWidth: 146
                textPixelSize: section.bodySize
                model: field.entry.disabledValue === null
                       ? [qsTr("Default"), qsTr("Enabled")]
                       : [qsTr("Default"), qsTr("Enabled"), qsTr("Disabled")]
                currentIndex: section.states[field.tweakId] === "enabled" ? 1
                              : section.states[field.tweakId] === "disabled" ? 2 : 0
                Accessible.name: section.labelFor(field.tweakId, field.entry.label)
                onActivated: function(index) { section.setState(field.tweakId, ["default", "enabled", "disabled"][index]) }
            }
        }

        Label {
            Layout.fillWidth: true
            visible: field.showHelp
            text: section.descriptionFor(field.tweakId)
            color: App.Theme.textSecondary
            font.pixelSize: section.captionSize
            wrapMode: Text.WordWrap
        }
        Label {
            Layout.fillWidth: true
            visible: field.showHelp
            text: section.supportLabel(field.tweakId) + " · " + String(field.entry.environmentKey)
            color: section.supported(field.tweakId) === "present" ? App.Theme.textSecondary : App.Theme.warning
            font.pixelSize: section.captionSize
            wrapMode: Text.Wrap
        }
    }

    contentItem: ColumnLayout {
        spacing: 9

        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: qsTr("Proton Tweaks")
                color: App.Theme.text
                font.pixelSize: App.Theme.fontTitle
                font.bold: true
            }
            AppButton {
                objectName: "protonTweaksToggle"
                compact: true
                kind: "ghost"
                text: section.detailsOpen ? qsTr("Hide advanced") : qsTr("Advanced Proton")
                onClicked: {
                    if (section.canShowAdvanced)
                        section.advanced = !section.advanced
                    else {
                        section.advanced = true
                        section.advancedRequested()
                    }
                }
            }
        }

        GridLayout {
            objectName: "commonProtonTweaks"
            Layout.fillWidth: true
            columns: section.availableWidth >= 650 ? 2 : 1
            uniformCellWidths: true
            columnSpacing: 18
            rowSpacing: 7

            Repeater {
                model: section.commonEntries
                delegate: TweakControl {
                    required property var modelData
                    entry: modelData
                }
            }
        }

        Loader {
            Layout.fillWidth: true
            active: section.detailsOpen
            visible: active
            sourceComponent: ColumnLayout {
                spacing: 10

                Label { Layout.fillWidth: true; text: qsTr("Default keeps the settings from Proton and your launcher."); color: App.Theme.textSecondary; font.pixelSize: section.captionSize; wrapMode: Text.WordWrap }

                Label {
                    Layout.fillWidth: true
                    text: ((section.information.capabilities || {}).runner || qsTr("Selected runner unknown"))
                          + " · " + ((section.information.capabilities || {}).boundary === "flatpak" ? qsTr("Launcher Flatpak") : qsTr("Host / Steam runtime"))
                    color: App.Theme.text
                    font.pixelSize: section.bodySize
                    wrapMode: Text.Wrap
                }
                Label {
                    Layout.fillWidth: true
                    text: (section.information.activation || {}).state === "active"
                          ? qsTr("Launch integration configured · runtime not verified")
                          : qsTr("Launch integration needs attention. Use Overview → Launch integration before testing.")
                    color: (section.information.activation || {}).state === "active" ? App.Theme.textSecondary : App.Theme.warning
                    font.pixelSize: section.captionSize
                    wrapMode: Text.WordWrap
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    AppButton { text: qsTr("Refresh"); kind: "secondary"; compact: true; onClicked: section.load(false) }
                    AppButton { text: qsTr("Launch integration"); kind: "ghost"; compact: true; onClicked: section.integrationRequested() }
                    AppButton { text: qsTr("Proton Tweaks help"); kind: "ghost"; compact: true; onClicked: if (section.controller && section.controller.openHelp) section.controller.openHelp("proton-tweaks") }
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 6
                    Repeater {
                        model: section.categories
                        delegate: AppButton {
                            required property int index
                            required property string modelData
                            text: modelData
                            compact: true
                            kind: section.categoryIndex === index ? "primary" : "secondary"
                            onClicked: section.categoryIndex = index
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    visible: section.categoryIndex === 1
                    text: qsTr("Game architecture: %1 · layer binaries: %2").arg(((section.information.capabilities || {}).components || {}).gameArchitecture || qsTr("Unknown")).arg((((section.information.capabilities || {}).components || {}).lowLatencyArchitectures || []).join(" / ") || qsTr("Unknown"))
                    color: App.Theme.textSecondary
                    font.pixelSize: section.captionSize
                    wrapMode: Text.WordWrap
                }

                Repeater {
                    model: section.advancedEntries
                    delegate: TweakControl {
                        required property var modelData
                        entry: modelData
                        showHelp: true
                    }
                }

            ColumnLayout { Layout.fillWidth:true; visible:section.categoryIndex===2; spacing:6
                Label { Layout.fillWidth:true; text:qsTr("Proton log folder: %1").arg(section.information.logDirectory || "-"); color:App.Theme.textMuted; font.pixelSize:section.captionSize; wrapMode:Text.WrapAnywhere }
                AppButton { text:qsTr("Open log folder"); kind:"secondary"; textPixelSize:section.bodySize; onClicked:if(section.controller && section.controller.openProtonLogs) section.controller.openProtonLogs(section.gameId) }
            }
            Flow { Layout.fillWidth:true; spacing:8
                AppButton { text:qsTr("Reset this section"); kind:"ghost"; textPixelSize:section.bodySize; onClicked:section.reset(false) }
                AppButton { text:qsTr("Reset all tweaks"); kind:"ghost"; textPixelSize:section.bodySize; onClicked:section.reset(true) }
            }
            }
        }

            SurfaceCard {
                Layout.fillWidth:true; padding:12; visible: section.previewed || section.detailsOpen
                contentItem:ColumnLayout {
                    spacing:8
                    Label { Layout.fillWidth:true; text:section.previewed ? qsTr("Changes for the next launch") : qsTr("Saved GameOpti overrides"); color:App.Theme.text; font.bold:true; font.pixelSize:section.bodySize }
                    Repeater { model:section.previewData.changes || []
                        Label { required property var modelData; Layout.fillWidth:true; text:modelData.key+": "+(modelData.before===null ? qsTr("Default") : modelData.before)+" → "+(modelData.after===null ? qsTr("Default (remove override)") : modelData.after); color:App.Theme.textSecondary; font.family:"monospace"; font.pixelSize:section.captionSize; wrapMode:Text.WrapAnywhere }
                    }
                    Label { objectName:"tweaksEnvironment"; Layout.fillWidth:true; text:section.environmentText(); color:App.Theme.textMuted; font.family:"monospace"; font.pixelSize:section.captionSize; wrapMode:Text.WrapAnywhere }
                    Repeater { model:Object.keys(section.information.inheritedEnvironment || {})
                        Label { required property string modelData; Layout.fillWidth:true; text:qsTr("Launcher setting: %1=%2. Default preserves it.").arg(modelData).arg(section.information.inheritedEnvironment[modelData]); color:App.Theme.textSecondary; font.pixelSize:section.captionSize; wrapMode:Text.WrapAnywhere }
                    }
                    Repeater { model:section.previewData.conflicts || []
                        Label { required property string modelData; Layout.fillWidth:true; text:section.conflictText(modelData); color:App.Theme.warning; font.pixelSize:section.bodySize; wrapMode:Text.WordWrap }
                    }
                    Label { Layout.fillWidth:true; visible:(section.previewData.unsupported || []).length>0; text:qsTr("These overrides are not supported by the selected runner: %1").arg((section.previewData.unsupported || []).join(", ")); color:App.Theme.warning; font.pixelSize:section.bodySize; wrapMode:Text.WordWrap }
                    Label { Layout.fillWidth:true; text:qsTr("Applying saves configuration; it does not verify runtime operation or a performance benefit. Heroic/Lutris also need Apply to launcher in Overview."); color:App.Theme.textMuted; font.pixelSize:section.captionSize; wrapMode:Text.WordWrap }
                }
            }
            Label { Layout.fillWidth:true; visible:section.errorMessage.length>0; text:section.errorMessage; color:App.Theme.danger; wrapMode:Text.WordWrap; font.pixelSize:section.bodySize }
            Flow { Layout.fillWidth:true; visible: section.dirty; spacing:8
                AppButton { objectName:"previewTweaks"; compact: true; text:qsTr("Review Proton changes"); kind:"secondary"; textPixelSize:section.bodySize; enabled:section.dirty; onClicked:section.preview() }
                AppButton { objectName:"applyTweaks"; compact: true; text:qsTr("Save Proton changes"); textPixelSize:section.bodySize; enabled:section.canSave; onClicked:section.save() }
            }
    }
    function loadVisible() {
        if (visible && entries.length === 0)
            load(false)
    }
    Connections {
        target: section.controller || null
        ignoreUnknownSignals: true
        function onProtonTweaksChanged(key) {
            if (String(key) === String(section.information.appId || ""))
                section.load(false)
        }
    }
    onGameIdChanged: {
        dirty = false
        previewed = false
        advanced = false
        entries = []
        states = ({})
        savedStates = ({})
        information = ({})
        previewData = ({})
        errorMessage = ""
        Qt.callLater(section.loadVisible)
    }
    onControllerChanged: Qt.callLater(section.loadVisible)
    onVisibleChanged: Qt.callLater(section.loadVisible)
    Component.onCompleted: Qt.callLater(section.loadVisible)
}
