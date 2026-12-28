pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

Item {
    id: tab
    property var controller
    property var gameData: ({})
    property var remasterState: ({ "status": "idle", "stage": "idle", "progress": 0, "message": "" })
    property string selectedMode: "Remaster Tekstur"
    property bool legacyLanczos: false
    property bool testMarker: false
    readonly property var filters: [qsTr("Sharp edges (CPU)"), qsTr("Lanczos (legacy)")]
    readonly property var modeLabels: [qsTr("Texture remaster"), qsTr("AI Light remaster"), qsTr("AI Max remaster")]
    readonly property bool useSectionRail: visible && width >= 820
    readonly property var scrollFlickable: remasterScroll.contentItem
    property int selectedScale: 2
    property int maxSize: 4096
    onSelectedScaleChanged: maxSize = gta && selectedScale === 2 ? 2048 : 4096
    property bool lodFilter: true
    readonly property var categoryKeys: ["faces", "characters", "vehicles", "world", "other"]
    readonly property var categoryLabels: [qsTr("Faces"), qsTr("Character skins and clothing"),
                                           qsTr("Vehicles"), qsTr("City and world"), qsTr("Other")]
    readonly property var defaultCategories: categoryKeys.slice(1)
    property var selectedCategories: defaultCategories
    readonly property bool showCategoryStats: scanned && !optionsChanged && Boolean(remasterState.categoryStats)
    property bool detailsOpen: false
    property bool reportRequested: false
    property bool diagnosticsRequested: false
    readonly property string gameId: String((gameData || {}).id || "")
    readonly property bool running: String(remasterState.status || "") === "running" || remasterState.status === "checking"
    readonly property bool ready: String(remasterState.status || "") === "ready"
    readonly property bool installed: String(remasterState.status || "") === "installed"
    readonly property bool hasPreview: ready || installed
    readonly property bool supported: Boolean(remasterState.adapter)
    readonly property bool gta: remasterState.adapter === "gta-iv"
    readonly property bool quake: remasterState.adapter === "quake" || remasterState.adapter === "librequake"
    readonly property bool showTestMarker: quake || (gta && remasterState.sample === "moon")
    readonly property bool installableSample: cyberpunk || showTestMarker
    readonly property bool scanned: remasterState.status === "scanned"
    readonly property bool batchReady: remasterState.status === "batchReady"
    readonly property bool batchInstalled: remasterState.status === "batchInstalled"
    readonly property bool optionsChanged: scanned && (selectedScale !== remasterState.scanScale
        || maxSize !== remasterState.maxSize || lodFilter !== remasterState.lodFilter
        || selectedCategories.join(",") !== (remasterState.categories || defaultCategories).join(","))
    readonly property bool cyberpunk: remasterState.adapter === "cyberpunk"
    readonly property bool canPrepare: supported && !running && !installed && !batchInstalled
                                       && Boolean(remasterState.checked) && !remasterState.blocked
                                       && (!cyberpunk || Boolean(remasterState.version))
    readonly property var modes: cyberpunk
        ? ["Remaster Tekstur", "Remaster AI Light", "Remaster AI Max"]
        : ["Remaster Tekstur"]

    readonly property rect comparisonRegion: {
        const region = remasterState.comparisonRegion
        return region && region.width > 0 && region.height > 0
            ? Qt.rect(region.x, region.y, region.width, region.height)
            : Qt.rect(0, 0, 1, 1)
    }
    readonly property real comparisonAspect: {
        const widthPixels = Number(remasterState.previewBeforeWidth || 1)
        const heightPixels = Number(remasterState.previewBeforeHeight || 1)
        return widthPixels * comparisonRegion.width / (heightPixels * comparisonRegion.height)
    }
    readonly property string beforeDimensions: dimensions(remasterState.previewBeforeWidth, remasterState.previewBeforeHeight)
    readonly property string afterDimensions: dimensions(remasterState.previewAfterWidth, remasterState.previewAfterHeight)

    function dimensions(widthPixels, heightPixels) {
        return widthPixels && heightPixels ? qsTr("%1 × %2 px").arg(widthPixels).arg(heightPixels) : ""
    }

    function refreshState() {
        const awaitingInspection = remasterState.status === "idle" || remasterState.status === "checking"
        if (controller && controller.getGraphicsRemasterState)
            remasterState = controller.getGraphicsRemasterState(gameId) || ({})
        if (awaitingInspection && gta && (scanned || batchReady || batchInstalled))
            restoreOptions()
        if (reportRequested && !running) {
            reportRequested = false
            if (batchInstalled && !remasterState.failed && remasterState.report && remasterState.report.headline)
                reportDialog.open()
        }
        if (diagnosticsRequested && !running) {
            diagnosticsRequested = false
            if (!remasterState.failed && remasterState.diagnostics && remasterState.diagnostics.text)
                diagnosticsDialog.open()
        }
    }
    function inspectGame() {
        reportRequested = false
        diagnosticsRequested = false
        reportDialog.close()
        diagnosticsDialog.close()
        comparison.close()
        detailsOpen = false
        selectedMode = "Remaster Tekstur"
        legacyLanczos = false
        refreshState()
        restoreOptions()
        if (controller && gameId)
            controller.inspectGraphicsRemaster(gameId)
    }
    function restoreOptions() {
        const hasScan = gta && (scanned || batchReady || batchInstalled)
        selectedScale = hasScan && remasterState.scanScale ? remasterState.scanScale : 2
        maxSize = hasScan && remasterState.maxSize ? remasterState.maxSize : (gta && selectedScale === 2 ? 2048 : 4096)
        lodFilter = !hasScan || remasterState.lodFilter !== false
        selectedCategories = hasScan && remasterState.categories ? remasterState.categories : defaultCategories
    }
    Component.onCompleted: inspectGame()
    onGameIdChanged: {
        testMarker = false
        inspectGame()
    }
    onControllerChanged: inspectGame()
    onRunningChanged: {
        if (running && remasterScroll && remasterScroll.contentItem)
            remasterScroll.contentItem.contentY = 0
    }

    Connections {
        target: tab.controller || null
        ignoreUnknownSignals: true
        function onGraphicsRemasterChanged(gameId) {
            if (String(gameId) === tab.gameId) tab.refreshState()
        }
    }

    RemasterReport {
        id: reportDialog
        report: tab.remasterState.report || ({})
        onClosed: if (reportButton.visible) reportButton.forceActiveFocus(Qt.TabFocusReason)
    }

    RemasterDiagnostics {
        id: diagnosticsDialog
        diagnostics: tab.remasterState.diagnostics || ({})
        onClosed: if (diagnosticsButton.visible) diagnosticsButton.forceActiveFocus(Qt.TabFocusReason)
    }

    TextureComparisonDialog {
        id: comparison
        beforeSource: visible ? tab.remasterState.previewBefore || "" : ""
        afterSource: visible ? tab.remasterState.previewAfter || "" : ""
        region: tab.comparisonRegion
        aspectRatio: tab.comparisonAspect
        beforeDimensions: tab.beforeDimensions
        afterDimensions: tab.afterDimensions
    }

    SectionNavigation {
        id: sectionNavigation
        objectName: "graphicsSubtabs"
        anchors.top: parent.top
        anchors.left: parent.left
        width: useRail ? railWidth : parent.width
        height: implicitHeight
        active: true
        useRail: tab.useSectionRail
        titles: [qsTr("Texture remaster")]
    }

    ScrollView {
        id: remasterScroll
        objectName: "graphicsScroll"
        readonly property bool railShown: tab.useSectionRail && sectionNavigation.count > 1
        anchors.top: railShown || sectionNavigation.count < 2 ? parent.top : sectionNavigation.bottom
        anchors.topMargin: railShown ? sectionNavigation.railInset : sectionNavigation.count < 2 ? 0 : 8
        anchors.left: railShown ? sectionNavigation.right : parent.left
        anchors.leftMargin: railShown ? 12 : 0
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ColumnLayout {
            width: parent.width
            spacing: 14

            SurfaceCard {
                Layout.fillWidth: true
                padding: 20
                contentItem: ColumnLayout {
                    spacing: 12

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Label {
                            objectName: "remasterTitle"
                            Layout.fillWidth: true
                            Layout.maximumWidth: implicitWidth
                            text: qsTr("Texture remaster & upscaling")
                            color: App.Theme.text
                            font.pixelSize: 20
                            font.weight: Font.Bold
                            wrapMode: Text.WordWrap
                        }
                        StatusBadge {
                            objectName: "remasterBetaBadge"
                            text: qsTr("Beta")
                            status: "not checked"
                        }
                        Item { Layout.fillWidth: true }
                    }
                    Label {
                        objectName: "remasterBetaNote"
                        Layout.fillWidth: true
                        text: qsTr("This feature is in beta. It currently works best in selected supported games, such as GTA IV.")
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }
                    AppProgressBar {
                        Layout.fillWidth: true
                        visible: tab.running || tab.ready || tab.batchReady
                        Accessible.name: qsTr("Remaster progress")
                        indeterminateMode: tab.running && !tab.remasterState.progress
                        value: Number(tab.remasterState.progress || 0) / 100
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: tab.running || Boolean(tab.remasterState.cancellable)
                        Label {
                            Layout.fillWidth: true
                            text: tab.remasterState.message || ""
                            textFormat: Text.PlainText
                            color: tab.remasterState.failed ? App.Theme.danger : App.Theme.textSecondary
                            wrapMode: Text.Wrap
                        }
                        AppButton {
                            objectName: "cancelRemaster"
                            text: qsTr("Cancel")
                            iconSource: App.UiIcons.actionCancel
                            kind: "secondary"
                            visible: Boolean(tab.remasterState.cancellable)
                            onClicked: tab.controller.cancelGraphicsRemaster(tab.gameId)
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        text: qsTr("Improve supported game textures and preview the result before installing it.")
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: Boolean(tab.remasterState.checked) && !tab.supported
                        text: qsTr("Texture remastering is available for GTA IV Complete Edition, Cyberpunk 2077, Quake and LibreQuake.")
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.supported && Boolean(tab.remasterState.edition)
                        text: tab.remasterState.edition || ""
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: 12
                        visible: tab.supported && !tab.batchInstalled && !tab.installed
                        enabled: !tab.running && !tab.installed
                        RowLayout {
                            visible: tab.cyberpunk
                            spacing: 8
                            Label { text: qsTr("Mode"); color: App.Theme.textSecondary }
                            AppComboBox {
                                id: modeBox
                                Layout.preferredWidth: 210
                                model: tab.modeLabels
                                currentIndex: Math.max(0, tab.modes.indexOf(tab.selectedMode))
                                Accessible.name: qsTr("Remaster mode")
                                onActivated: tab.selectedMode = tab.modes[currentIndex]
                            }
                        }
                        RowLayout {
                            spacing: 8
                            Label { text: qsTr("Scale"); color: App.Theme.textSecondary }
                            AppComboBox {
                                objectName: "remasterScale"
                                Layout.preferredWidth: 90
                                model: ["2×", "4×"]
                                currentIndex: tab.selectedScale === 4 ? 1 : 0
                                Accessible.name: qsTr("Texture scale")
                                onActivated: tab.selectedScale = currentIndex === 1 ? 4 : 2
                            }
                            Label {
                                visible: !tab.gta
                                text: qsTr("Limit %1 px").arg(tab.maxSize)
                                color: App.Theme.textSecondary
                            }
                        }
                        RowLayout {
                            visible: tab.gta
                            spacing: 8
                            Label { text: qsTr("Max size"); color: App.Theme.textSecondary }
                            AppComboBox {
                                objectName: "maxSizeCombo"
                                Layout.preferredWidth: 124
                                model: [qsTr("%1 px").arg(2048), qsTr("%1 px").arg(4096)]
                                currentIndex: tab.maxSize === 4096 ? 1 : 0
                                Accessible.name: qsTr("Maximum texture size")
                                onActivated: tab.maxSize = currentIndex === 1 ? 4096 : 2048
                            }
                        }
                        AppCheckBox {
                            objectName: "lodFilterCheck"
                            visible: tab.gta
                            checked: tab.lodFilter
                            palette.windowText: App.Theme.text
                            palette.text: App.Theme.text
                            text: qsTr("Near objects only (skip LOD textures)")
                            onToggled: tab.lodFilter = checked
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        visible: categoryFlow.visible
                        text: tab.showCategoryStats ? qsTr("Texture count and share of estimated time")
                                                    : qsTr("Texture categories")
                        color: App.Theme.textSecondary
                        wrapMode: Text.Wrap
                    }
                    Flow {
                        id: categoryFlow
                        objectName: "categoryFlow"
                        Layout.fillWidth: true
                        spacing: 12
                        visible: tab.gta && !tab.batchInstalled && !tab.installed
                        enabled: !tab.running
                        Repeater {
                            model: tab.categoryKeys
                            delegate: Column {
                                id: category
                                required property int index
                                required property string modelData
                                readonly property var stats: (tab.remasterState.categoryStats || {})[modelData]
                                AppCheckBox {
                                    objectName: "category_" + category.modelData
                                    text: tab.categoryLabels[category.index]
                                    checked: tab.selectedCategories.indexOf(category.modelData) >= 0
                                    palette.windowText: App.Theme.text
                                    palette.text: App.Theme.text
                                    onToggled: tab.selectedCategories = tab.categoryKeys.filter(
                                        key => key === category.modelData ? checked : tab.selectedCategories.indexOf(key) >= 0)
                                }
                                Label {
                                    visible: tab.showCategoryStats && Boolean(category.stats)
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: visible ? qsTr("%1 · %2%").arg(category.stats.textures).arg(category.stats.timeShare) : ""
                                    color: App.Theme.textSecondary
                                }
                            }
                        }
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: categoryFlow.visible && !tab.selectedCategories.length
                        text: qsTr("Select at least one texture category.")
                        color: App.Theme.warning
                        wrapMode: Text.Wrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.gta && !tab.scanned && !tab.batchReady && !tab.batchInstalled
                                 && !tab.running && !tab.installed
                        text: qsTr("Scanning and preparing the whole game takes a while. You can cancel it safely before any game files are changed.")
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.gta && !tab.installed && !tab.batchInstalled
                                 && (tab.selectedScale === 4 || (tab.batchReady && tab.remasterState.scanScale === 4))
                                 && (!tab.scanned || tab.optionsChanged || !tab.remasterState.warnings)
                        text: qsTr("4× can exhaust GTA IV’s memory and make distant textures disappear. We recommend 2×.")
                        color: App.Theme.warning
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.scanned && !tab.optionsChanged && Boolean(text)
                        text: tab.remasterState.timeEstimate || ""
                        textFormat: Text.PlainText
                        color: App.Theme.text
                        font.pixelSize: 15
                        font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.scanned && Boolean(text)
                        text: tab.optionsChanged ? qsTr("Options changed. Scan again before preparing textures.")
                                                 : tab.remasterState.warnings || ""
                        textFormat: Text.PlainText
                        color: App.Theme.warning
                        wrapMode: Text.Wrap
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        visible: tab.gta && !tab.running
                        AppButton {
                            objectName: "scanRemaster"
                            text: qsTr("Scan the full game")
                            iconSource: App.UiIcons.actionAnalyze
                            kind: tab.batchReady || batchButton.enabled ? "secondary" : "primary"
                            visible: tab.gta && !tab.batchInstalled && !tab.installed
                            enabled: tab.canPrepare && tab.selectedCategories.length > 0
                            onClicked: {
                                tab.detailsOpen = false
                                tab.controller.scanGraphicsRemaster(tab.gameId, tab.selectedScale, tab.maxSize,
                                                                    tab.lodFilter, tab.selectedCategories)
                            }
                        }
                        AppButton {
                            id: batchButton
                            objectName: "batchRemaster"
                            width: Math.min(implicitWidth, parent.width)
                            text: qsTr("Improve selected textures")
                            iconSource: App.UiIcons.actionApply
                            kind: "primary"
                            visible: tab.gta && tab.scanned
                            enabled: tab.canPrepare && !tab.optionsChanged && tab.remasterState.eligible > 0
                            onClicked: tab.controller.startGraphicsRemasterBatch(
                                tab.gameId, tab.selectedMode, tab.selectedScale, tab.maxSize, tab.lodFilter, tab.selectedCategories)
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        Layout.topMargin: 6
                        visible: tab.gta && sampleControls.visible
                        text: qsTr("Try it on one texture first")
                        color: App.Theme.text
                        font.weight: Font.DemiBold
                        wrapMode: Text.WordWrap
                    }
                    Flow {
                        id: sampleControls
                        Layout.fillWidth: true
                        spacing: 12
                        visible: tab.supported && !tab.running && !tab.installed && !tab.batchInstalled
                                 && (tab.cyberpunk || tab.quake || (tab.gta && (tab.ready || tab.remasterState.status === "idle")))
                        RowLayout {
                            visible: tab.gta
                            spacing: 8
                            Label { text: qsTr("Preview"); color: App.Theme.textSecondary }
                            AppComboBox {
                                objectName: "gtaRemasterSample"
                                readonly property var sampleIds: ["moon", "perestroika", "metal"]
                                Layout.preferredWidth: 200
                                model: [qsTr("Moon"), qsTr("Perestroika sign"), qsTr("Metal shutter")]
                                currentIndex: Math.max(0, sampleIds.indexOf(tab.remasterState.sample))
                                enabled: tab.canPrepare
                                Accessible.name: qsTr("GTA IV sample")
                                onActivated: function(index) {
                                    tab.detailsOpen = false
                                    tab.controller.selectGraphicsRemasterSample(tab.gameId, sampleIds[index])
                                }
                            }
                        }
                        RowLayout {
                            spacing: 8
                            visible: tab.selectedMode === "Remaster Tekstur"
                            Label { text: tab.gta ? qsTr("Sample filter") : qsTr("Filter"); color: App.Theme.textSecondary }
                            AppComboBox {
                                objectName: "remasterFilter"
                                Layout.preferredWidth: 232
                                model: tab.filters
                                enabled: !tab.running && !tab.installed
                                currentIndex: tab.legacyLanczos ? 1 : 0
                                Accessible.name: qsTr("Sample scaling filter")
                                onActivated: tab.legacyLanczos = currentIndex === 1
                            }
                        }
                        AppButton {
                            objectName: "prepareRemasterSample"
                            text: qsTr("Prepare sample")
                            iconSource: App.UiIcons.actionAnalyze
                            kind: tab.gta ? "secondary" : "primary"
                            enabled: tab.canPrepare
                            onClicked: tab.controller.prepareGraphicsRemasterSample(tab.gameId, tab.selectedMode, tab.selectedScale,
                                                                                   tab.maxSize, tab.selectedMode === "Remaster Tekstur" && tab.legacyLanczos,
                                                                                   tab.showTestMarker && tab.testMarker)
                        }
                        AppButton {
                            objectName: "setupWolvenKit"
                            text: qsTr("Set up WolvenKit")
                            kind: "secondary"
                            visible: tab.cyberpunk && Boolean(tab.remasterState.checked)
                                     && !tab.remasterState.version && !tab.installed
                            enabled: !tab.running
                            onClicked: tab.controller.configureGraphicsRemasterWolvenKit(tab.gameId, false)
                        }
                        AppButton {
                            text: qsTr("Set up export through Wine")
                            kind: "secondary"
                            visible: tab.cyberpunk && Boolean(tab.remasterState.version)
                                     && !tab.remasterState.windows && !tab.installed && !tab.ready
                            enabled: !tab.running
                            onClicked: tab.controller.configureGraphicsRemasterWolvenKit(tab.gameId, true)
                        }
                    }

                    Label {
                        objectName: "remasterSummary"
                        Layout.fillWidth: true
                        visible: ((tab.scanned && !tab.optionsChanged) || tab.batchReady || tab.batchInstalled) && Boolean(text)
                        text: tab.remasterState.summary || ""
                        textFormat: Text.PlainText
                        color: App.Theme.text
                        font.pixelSize: 17
                        font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }
                    Label {
                        objectName: "remasterSpace"
                        Layout.fillWidth: true
                        visible: tab.scanned && !tab.optionsChanged && Boolean(text)
                        text: tab.remasterState.space || ""
                        textFormat: Text.PlainText
                        color: App.Theme.textSecondary
                        wrapMode: Text.Wrap
                    }
                    Label {
                        objectName: "remasterSkipped"
                        Layout.fillWidth: true
                        visible: tab.scanned && !tab.optionsChanged && Boolean(text)
                        text: tab.remasterState.skipped || ""
                        textFormat: Text.PlainText
                        color: App.Theme.textSecondary
                        wrapMode: Text.Wrap
                    }
                    Label {
                        objectName: "remasterStatusMessage"
                        Layout.fillWidth: true
                        visible: !tab.running && Boolean(text)
                        text: tab.remasterState.message || ""
                        textFormat: Text.PlainText
                        color: tab.remasterState.failed ? App.Theme.danger : App.Theme.textSecondary
                        wrapMode: Text.Wrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.batchReady || tab.batchInstalled
                        text: tab.batchReady
                              ? qsTr("Close the game before installing. A new scan replaces the prepared result.")
                              : qsTr("Close the game before undoing the remaster.")
                        color: App.Theme.textSecondary
                        wrapMode: Text.Wrap
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: 8
                        visible: tab.gta && (tab.batchReady || tab.batchInstalled)
                        AppButton {
                            objectName: "installRemasterBatch"
                            text: tab.remasterState.scanScale
                                  ? qsTr("Install the full %1× remaster").arg(tab.remasterState.scanScale)
                                  : qsTr("Install the full remaster")
                            iconSource: App.UiIcons.actionInstall
                            kind: "primary"
                            visible: tab.batchReady
                            onClicked: tab.controller.installGraphicsRemasterBatch(tab.gameId)
                        }
                        AppButton {
                            id: reportButton
                            objectName: "remasterReportButton"
                            width: Math.min(implicitWidth, parent.width)
                            text: qsTr("Show the latest remaster report")
                            kind: "primary"
                            visible: tab.batchInstalled
                            onClicked: {
                                tab.reportRequested = true
                                tab.controller.showGraphicsRemasterReport(tab.gameId)
                            }
                        }
                        AppButton {
                            objectName: "restoreRemasterBatch"
                            text: qsTr("Undo the full remaster")
                            iconSource: App.UiIcons.actionRestore
                            visible: tab.batchInstalled
                            onClicked: tab.controller.rollbackGraphicsRemasterBatch(tab.gameId)
                        }
                    }

                    AppButton {
                        objectName: "remasterDetails"
                        text: (tab.detailsOpen ? "\u25BE " : "\u25B8 ") + qsTr("Advanced")
                        kind: "ghost"
                        compact: true
                        visible: (tab.gta && Boolean(tab.remasterState.checked)) || tab.showTestMarker
                        onClicked: tab.detailsOpen = !tab.detailsOpen
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: tab.detailsOpen
                        spacing: 8
                        Label {
                            Layout.fillWidth: true
                            visible: Boolean(tab.remasterState.detail)
                            text: tab.remasterState.detail || ""
                            textFormat: Text.PlainText
                            color: App.Theme.textSecondary
                            wrapMode: Text.Wrap
                        }
                        AppCheckBox {
                            objectName: "remasterTestMarker"
                            visible: tab.showTestMarker
                            enabled: tab.canPrepare
                            checked: tab.testMarker
                            palette.windowText: App.Theme.text
                            palette.text: App.Theme.text
                            text: tab.quake ? qsTr("Add a test marker to the texture")
                                            : qsTr("Add a test marker to the Moon")
                            onToggled: tab.testMarker = checked
                        }
                        AppButton {
                            id: diagnosticsButton
                            objectName: "imgDiagnosticsButton"
                            visible: tab.gta
                            text: qsTr("IMG diagnostics")
                            enabled: !tab.running && Boolean(tab.remasterState.checked)
                            toolTip: qsTr("Check archives and textures without changing game files.")
                            onClicked: {
                                const result = tab.controller.diagnoseGraphicsRemaster(
                                    tab.gameId, tab.selectedScale, tab.maxSize, tab.lodFilter, tab.selectedCategories)
                                tab.diagnosticsRequested = Boolean(result && result.success)
                            }
                        }
                    }
                }
            }
            SurfaceCard {
                Layout.fillWidth: true
                visible: tab.hasPreview
                padding: 18
                contentItem: ColumnLayout {
                    spacing: 10
                    Label {
                        objectName: "remasterPreviewTitle"
                        Layout.fillWidth: true
                        text: tab.remasterState.previewBefore && typeof tab.remasterState.legacyLanczos === "boolean"
                              ? qsTr("Sample preview · %1").arg(tab.filters[tab.remasterState.legacyLanczos ? 1 : 0])
                              : qsTr("Sample preview")
                        color: App.Theme.text
                        font.pixelSize: 17
                        font.weight: Font.Bold
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: Boolean(tab.remasterState.searchHint)
                        text: [tab.remasterState.sampleName, tab.remasterState.searchHint,
                               tab.remasterState.testMarker ? qsTr("Test marker in sample") : ""].filter(Boolean).join(" · ")
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.gta && tab.installed
                        text: qsTr("Close the game and undo the installed sample before scanning.")
                        color: App.Theme.textSecondary
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: tab.installableSample && tab.ready && Boolean(tab.remasterState.installIssue)
                        text: tab.remasterState.installIssue || ""
                        textFormat: Text.PlainText
                        color: App.Theme.warning
                        wrapMode: Text.WordWrap
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        visible: Boolean(tab.remasterState.previewBefore)
                        columns: width >= 760 ? 2 : 1
                        columnSpacing: 10
                        Repeater {
                            model: [tab.remasterState.previewBefore || "", tab.remasterState.previewAfter || ""]

                            Button {
                                id: thumbnail
                                required property int index
                                required property string modelData
                                readonly property string side: index === 0 ? qsTr("Before") : qsTr("After")
                                readonly property string dimensionsLabel: index === 0 ? tab.beforeDimensions : tab.afterDimensions
                                objectName: index === 0 ? "remasterBeforeThumbnail" : "remasterAfterThumbnail"
                                Layout.fillWidth: true
                                Layout.preferredHeight: 230
                                padding: 10
                                focusPolicy: Qt.StrongFocus
                                text: dimensionsLabel ? qsTr("%1 · %2").arg(side).arg(dimensionsLabel) : side
                                Accessible.name: qsTr("%1. Open texture comparison").arg(text)
                                onClicked: comparison.open()

                                background: Rectangle {
                                    color: thumbnail.hovered ? App.Theme.surfaceHover : App.Theme.surfaceRaised
                                    radius: App.Theme.radiusMedium
                                    border.width: thumbnail.visualFocus ? 2 : 0
                                    border.color: App.Theme.accent
                                }

                                contentItem: ColumnLayout {
                                    spacing: 6
                                    StatusBadge {
                                        objectName: thumbnail.index === 0 ? "remasterBeforeDimensions" : "remasterAfterDimensions"
                                        text: thumbnail.text
                                        status: thumbnail.index === 0 ? "not checked" : "available"
                                    }
                                    TextureRegionImage {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        source: thumbnail.modelData
                                        region: tab.comparisonRegion
                                        aspectRatio: tab.comparisonAspect
                                    }
                                }
                            }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: tab.installableSample || tab.installed
                        AppButton {
                            text: qsTr("Install sample in game")
                            iconSource: App.UiIcons.actionInstall
                            kind: "primary"
                            visible: tab.installableSample && tab.ready
                            enabled: !tab.remasterState.installIssue
                            objectName: "installRemasterSample"
                            onClicked: tab.controller.installGraphicsRemasterSample(tab.gameId)
                        }
                        AppButton {
                            text: qsTr("Undo sample")
                            iconSource: App.UiIcons.actionRestore
                            kind: "secondary"
                            enabled: tab.installed
                            objectName: "restoreRemasterSample"
                            onClicked: tab.controller.rollbackGraphicsRemasterSample(tab.gameId)
                        }
                        Item { Layout.fillWidth: true }
                    }
                }
            }
        }
    }
}
