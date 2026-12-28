pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import ".." as App

Item {
    id: page

    property var controller
    property var settingsData: controller && controller.settings ? controller.settings : ({})
    signal toastRequested(string message, string tone)

    function setting(keys, fallback) {
        var source = settingsData || {}
        for (var i = 0; i < keys.length; ++i) {
            var candidate = source[keys[i]]
            if (candidate !== undefined && candidate !== null && candidate !== "")
                return candidate
        }
        return fallback
    }

    function save(key, value) {
        if (controller && controller.saveSetting)
            return controller.saveSetting(key, value)
        return false
    }

    function languageIndex(value) {
        var normalized = String(value || "en").toLowerCase().replace("-", "_")
        if (normalized === "pl" || normalized === "pl_pl" || normalized === "polski" || normalized === "polish")
            return 1
        if (normalized === "es" || normalized === "es_es" || normalized === "español" || normalized === "espanol" || normalized === "spanish")
            return 2
        return 0
    }

    function indexOfValue(modelValues, value, fallback) {
        var target = String(value).toLowerCase()
        for (var i = 0; i < modelValues.length; ++i) {
            if (String(modelValues[i]).toLowerCase() === target)
                return i
        }
        return fallback
    }

    readonly property var libraryDirectories: setting(["libraryDirectories", "library_directories"], []) || []
    readonly property var steamInstallationDirectories: setting(["steamInstallationDirectories", "steam_installation_directories"], []) || []
    readonly property var ignoredSteamLibraries: setting(["ignoredSteamLibraries", "ignored_steam_libraries"], []) || []
    readonly property string automaticCompressionMode: String(
                                                           setting(
                                                               ["automaticCompressionMode",
                                                                "automatic_compression_mode"],
                                                               "Off"))
    readonly property bool automaticCompressionEnabled: Boolean(
                                                            automaticCompressionMode !== "Off")

    ScrollView {
        id: scroll
        anchors.fill: parent
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: ScrollBar.AsNeeded

        ColumnLayout {
            width: scroll.availableWidth
            spacing: App.Theme.spacingLarge

            Item { Layout.preferredHeight: App.Theme.contentPadding - 4 }

            PageHeader {
                Layout.fillWidth: true
                Layout.leftMargin: App.Theme.contentPadding
                Layout.rightMargin: App.Theme.contentPadding
                title: qsTr("Settings")
                subtitle: qsTr("Preferences are stored locally and restored at startup")
            }

            SurfaceCard {
                Layout.fillWidth: true
                Layout.leftMargin: App.Theme.contentPadding
                Layout.rightMargin: App.Theme.contentPadding
                padding: 20

                contentItem: ColumnLayout {
                    spacing: 4

                    Label {
                        text: qsTr("General")
                        color: App.Theme.text
                        font.pixelSize: 17
                        font.weight: Font.Bold
                    }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Language")
                        description: qsTr("Change the interface language immediately")

                        AppComboBox {
                            property var codes: ["en", "pl", "es"]
                            Layout.preferredWidth: 170
                            model: ["English", "Polski", "Español"]
                            currentIndex: page.languageIndex(page.setting(["language"], "en"))
                            onActivated: function(index) {
                                var code = codes[index]
                                // translationManager is an application context property.
                                // qmllint disable unqualified
                                if (page.save("language", code)
                                        && translationManager
                                        && translationManager.setLanguage)
                                    translationManager.setLanguage(code)
                                // qmllint enable unqualified
                            }
                        }
                    }

                    Divider { Layout.fillWidth: true }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Logging level")
                        description: qsTr("Controls how much diagnostic information is recorded")

                        AppComboBox {
                            property var values: ["DEBUG", "INFO", "WARNING", "ERROR"]
                            Layout.preferredWidth: 140
                            model: [qsTr("Detailed"), qsTr("Normal"), qsTr("Warnings"), qsTr("Errors only")]
                            currentIndex: page.indexOfValue(values, page.setting(["logLevel", "log_level"], "INFO"), 1)
                            onActivated: function(index) { page.save("logLevel", values[index]) }
                        }
                    }

                    Divider { Layout.fillWidth: true }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Hidden Updates history")
                        description: qsTr("Allow previously dismissed update events to appear again")

                        AppButton {
                            text: qsTr("Clear hidden history")
                            kind: "secondary"
                            onClicked: {
                                if (page.controller
                                        && page.controller.clearHiddenUpdatesHistory)
                                    page.controller.clearHiddenUpdatesHistory()
                            }
                        }
                    }

                    Divider { Layout.fillWidth: true }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("After launching a game")
                        description: qsTr("Choose what the GameOpti window should do")
                        AppComboBox {
                            property var values: ["Minimize", "Stay open", "Close launcher"]
                            property var labels: [qsTr("Minimize"), qsTr("Stay open"), qsTr("Close launcher")]
                            Layout.preferredWidth: 170
                            model: labels
                            currentIndex: page.indexOfValue(values, page.setting(["postLaunchBehavior", "post_launch_behavior"], "Minimize"), 0)
                            onActivated: function(index) { page.save("postLaunchBehavior", values[index]) }
                        }
                    }
                }
            }

            SurfaceCard {
                Layout.fillWidth: true
                Layout.leftMargin: App.Theme.contentPadding
                Layout.rightMargin: App.Theme.contentPadding
                padding: 20

                contentItem: ColumnLayout {
                    spacing: 4

                    Label {
                        text: qsTr("Appearance")
                        color: App.Theme.text
                        font.pixelSize: 17
                        font.weight: Font.Bold
                    }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Color mode")
                        description: qsTr("Follow the desktop or choose a fixed light or dark palette")

                        RowLayout {
                            spacing: 8

                            Repeater {
                                model: [
                                    { "label": qsTr("System"), "value": "system", "symbol": "◐" },
                                    { "label": qsTr("Dark"), "value": "dark", "symbol": "●" },
                                    { "label": qsTr("Light"), "value": "light", "symbol": "○" }
                                ]

                                delegate: Button {
                                    id: themeButton
                                    required property var modelData
                                    property bool active: String(page.setting(["themeMode", "theme"], "system")) === modelData.value
                                    implicitWidth: 84
                                    implicitHeight: 42
                                    focusPolicy: Qt.StrongFocus
                                    onClicked: page.save("themeMode", modelData.value)

                                    contentItem: RowLayout {
                                        spacing: 6
                                        Label {
                                            text: themeButton.modelData.symbol
                                            color: themeButton.active ? App.Theme.accent : App.Theme.textMuted
                                            font.pixelSize: 14
                                        }
                                        Label {
                                            text: themeButton.modelData.label
                                            color: themeButton.active ? App.Theme.text : App.Theme.textSecondary
                                            font.pixelSize: App.Theme.fontCaption
                                            font.weight: themeButton.active ? Font.DemiBold : Font.Normal
                                        }
                                    }

                                    background: Rectangle {
                                        radius: App.Theme.radiusSmall
                                        color: themeButton.active ? App.Theme.accentSoft
                                                                  : themeButton.hovered ? App.Theme.surfaceHover : App.Theme.input
                                        border.width: themeButton.visualFocus || themeButton.active ? 2 : 1
                                        border.color: themeButton.active || themeButton.visualFocus ? App.Theme.accent : App.Theme.border
                                    }
                                }
                            }
                        }
                    }
                }
            }

            SurfaceCard {
                Layout.fillWidth: true
                Layout.leftMargin: App.Theme.contentPadding
                Layout.rightMargin: App.Theme.contentPadding
                padding: 20

                contentItem: ColumnLayout {
                    spacing: 10

                    Label {
                        text: qsTr("Storage locations")
                        color: App.Theme.text
                        font.pixelSize: 17
                        font.weight: Font.Bold
                    }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Steam discovery")
                        description: page.controller && page.controller.demoMode
                                     ? qsTr("Demo data is active because GAME_OPTIMIZATION_DEMO=1")
                                     : qsTr("Standard and Flatpak locations are scanned read-only")

                        Label {
                            text: page.controller && page.controller.isScanning
                                  ? qsTr("Scanning")
                                  : page.controller && page.controller.steamFound
                                    ? qsTr("Steam detected") : qsTr("Not detected")
                            color: App.Theme.textSecondary
                        }
                    }

                    Divider { Layout.fillWidth: true }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Show Steam tools and runtimes")
                        description: qsTr("Include Proton, Steam Linux Runtime, SDKs, and dedicated servers on Games")

                        AppSwitch {
                            checked: Boolean(page.setting(["showSteamToolsAndRuntimes", "show_steam_tools_and_runtimes"], false))
                            onToggled: page.save("showSteamToolsAndRuntimes", checked)
                        }
                    }

                    Divider { Layout.fillWidth: true }

                    Label {
                        text: qsTr("Additional Steam locations")
                        color: App.Theme.text
                        font.pixelSize: App.Theme.fontBody
                        font.weight: Font.DemiBold
                    }

                    Label {
                        Layout.fillWidth: true
                        text: qsTr("Optional Steam roots are read during the next library refresh. No files are modified.")
                        color: App.Theme.textMuted
                        font.pixelSize: App.Theme.fontCaption
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        model: page.steamInstallationDirectories

                        delegate: Rectangle {
                            id: steamDirectoryRow
                            required property int index
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredHeight: 42
                            radius: App.Theme.radiusSmall
                            color: App.Theme.input
                            border.width: 1
                            border.color: App.Theme.border

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 5
                                spacing: 8

                                Label {
                                    Layout.fillWidth: true
                                    text: String(steamDirectoryRow.modelData)
                                    color: App.Theme.textSecondary
                                    font.pixelSize: App.Theme.fontCaption
                                    font.family: "monospace"
                                    elide: Text.ElideMiddle
                                }

                                IconButton {
                                    iconSource: App.UiIcons.actionRemove
                                    danger: true
                                    toolTip: qsTr("Remove additional Steam location")
                                    onClicked: {
                                        var updated = []
                                        for (var i = 0; i < page.steamInstallationDirectories.length; ++i) {
                                            if (i !== steamDirectoryRow.index)
                                                updated.push(String(page.steamInstallationDirectories[i]))
                                        }
                                        page.save("steamInstallationDirectories", updated)
                                    }
                                }
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8

                        AppTextField {
                            id: newSteamDirectoryField
                            Layout.fillWidth: true
                            placeholderText: qsTr("/home/user/.steam/steam")
                            font.family: "monospace"
                            onAccepted: addSteamDirectoryButton.clicked()
                        }

                        AppButton {
                            id: addSteamDirectoryButton
                            text: qsTr("Add Steam location")
                            iconText: "+"
                            enabled: newSteamDirectoryField.text.trim().length > 0
                            onClicked: {
                                var updated = []
                                for (var i = 0; i < page.steamInstallationDirectories.length; ++i)
                                    updated.push(String(page.steamInstallationDirectories[i]))
                                updated.push(newSteamDirectoryField.text.trim())
                                page.save("steamInstallationDirectories", updated)
                                newSteamDirectoryField.clear()
                            }
                        }
                    }

                    Label {
                        visible: page.ignoredSteamLibraries.length > 0
                        text: qsTr("Libraries forgotten in GameOpti")
                        color: App.Theme.text
                        font.pixelSize: App.Theme.fontBody
                        font.weight: Font.DemiBold
                    }

                    Label {
                        Layout.fillWidth: true
                        visible: page.ignoredSteamLibraries.length > 0
                        text: qsTr("These paths remain untouched in Steam and can be restored at any time.")
                        color: App.Theme.textMuted
                        font.pixelSize: App.Theme.fontCaption
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        model: page.ignoredSteamLibraries

                        delegate: Rectangle {
                            id: ignoredLibraryRow
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredHeight: 42
                            radius: App.Theme.radiusSmall
                            color: App.Theme.input
                            border.width: 1
                            border.color: App.Theme.border

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 5
                                spacing: 8

                                Label {
                                    Layout.fillWidth: true
                                    text: String(ignoredLibraryRow.modelData)
                                    color: App.Theme.textSecondary
                                    font.pixelSize: App.Theme.fontCaption
                                    font.family: "monospace"
                                    elide: Text.ElideMiddle
                                }

                                AppButton {
                                    compact: true
                                    text: qsTr("Restore")
                                    iconSource: App.UiIcons.actionRestore
                                    onClicked: {
                                        if (page.controller
                                                && page.controller.restoreIgnoredLibrary)
                                            page.controller.restoreIgnoredLibrary(
                                                String(ignoredLibraryRow.modelData))
                                    }
                                }
                            }
                        }
                    }

                    Divider { Layout.fillWidth: true }

                    Label {
                        text: qsTr("Game library directories")
                        color: App.Theme.text
                        font.pixelSize: App.Theme.fontBody
                        font.weight: Font.DemiBold
                    }

                    Label {
                        Layout.fillWidth: true
                        text: qsTr("Only immediate child folders are checked for local games. Home and filesystem roots are rejected.")
                        color: App.Theme.textMuted
                        font.pixelSize: App.Theme.fontCaption
                        wrapMode: Text.WordWrap
                    }

                    Repeater {
                        model: page.libraryDirectories

                        delegate: Rectangle {
                            id: libraryRow
                            required property int index
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredHeight: 42
                            radius: App.Theme.radiusSmall
                            color: App.Theme.input
                            border.width: 1
                            border.color: App.Theme.border

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                anchors.rightMargin: 5
                                spacing: 8

                                Label {
                                    Layout.fillWidth: true
                                    text: String(libraryRow.modelData)
                                    color: App.Theme.textSecondary
                                    font.pixelSize: App.Theme.fontCaption
                                    font.family: "monospace"
                                    elide: Text.ElideMiddle
                                }

                                IconButton {
                                    iconSource: App.UiIcons.actionRemove
                                    danger: true
                                    toolTip: qsTr("Remove library directory")
                                    onClicked: {
                                        var updated = []
                                        for (var i = 0; i < page.libraryDirectories.length; ++i) {
                                            if (i !== libraryRow.index)
                                                updated.push(String(page.libraryDirectories[i]))
                                        }
                                        page.save("libraryDirectories", updated)
                                    }
                                }
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8

                        AppTextField {
                            id: newLibraryField
                            Layout.fillWidth: true
                            placeholderText: qsTr("/home/user/Games")
                            font.family: "monospace"
                            onAccepted: addLibraryButton.clicked()
                        }

                        AppButton {
                            id: addLibraryButton
                            text: qsTr("Add")
                            iconText: "+"
                            enabled: newLibraryField.text.trim().length > 0
                            onClicked: {
                                var updated = []
                                for (var i = 0; i < page.libraryDirectories.length; ++i)
                                    updated.push(String(page.libraryDirectories[i]))
                                updated.push(newLibraryField.text.trim())
                                page.save("libraryDirectories", updated)
                                newLibraryField.clear()
                            }
                        }

                        AppButton {
                            text: qsTr("Rescan")
                            iconSource: App.UiIcons.actionScan
                            enabled: page.libraryDirectories.length > 0
                            onClicked: {
                                if (page.controller && page.controller.requestLibraryScan)
                                    page.controller.requestLibraryScan(
                                        "settings_local_rescan", "", "manual")
                            }
                        }
                    }
                }
            }

            SurfaceCard {
                Layout.fillWidth: true
                Layout.leftMargin: App.Theme.contentPadding
                Layout.rightMargin: App.Theme.contentPadding
                padding: 20

                contentItem: ColumnLayout {
                    spacing: 4

                    Label {
                        text: qsTr("Compression")
                        color: App.Theme.text
                        font.pixelSize: 17
                        font.weight: Font.Bold
                    }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Default compression profile")
                        description: qsTr("Preselected mode when opening the Compression tab")

                        AppComboBox {
                            property var values: ["Fast", "Balanced", "Maximum", "Auto"]
                            property var labels: [qsTr("Fast"), qsTr("Balanced"), qsTr("Maximum"), qsTr("Auto")]
                            Layout.preferredWidth: 200
                            model: labels
                            currentIndex: page.indexOfValue(values, page.setting(["defaultCompressionProfile", "default_compression_profile"], "Auto"), 3)
                            onActivated: function(index) { page.save("defaultCompressionProfile", values[index]) }
                        }
                    }

                    ColumnLayout {
                        id: toolsPanel
                        objectName: "compressionToolsPanel"
                        Layout.fillWidth: true
                        spacing: 6
                        property var status: ({})

                        function readStatus() {
                            if (page.controller && typeof page.controller.compressionToolsState === "function")
                                status = page.controller.compressionToolsState()
                        }

                        function refresh() {
                            if (page.controller && typeof page.controller.refreshCompressionTools === "function")
                                page.controller.refreshCompressionTools()
                        }

                        Component.onCompleted: if (visible) refresh()
                        onVisibleChanged: if (visible) refresh()
                        Connections {
                            target: page.controller || null
                            ignoreUnknownSignals: true
                            function onCompressionToolsChanged() { toolsPanel.readStatus() }
                        }

                        property bool expanded: false
                        readonly property bool compsizeMissing: (status.rows || []).some(
                            row => row.name === "compsize" && row.source === "missing")

                        Label {
                            objectName: "compsizeNotice"
                            Layout.fillWidth: true
                            visible: toolsPanel.compsizeMissing
                            text: qsTr("Optional compsize is missing. Compression works, but the exact saving cannot be measured.")
                            color: App.Theme.warning
                            wrapMode: Text.Wrap
                        }
                        AppButton {
                            objectName: "compressionToolsToggle"
                            Layout.topMargin: 8
                            compact: true
                            kind: "ghost"
                            text: (toolsPanel.expanded ? "\u25BE " : "\u25B8 ") + qsTr("Tool check")
                            onClicked: toolsPanel.expanded = !toolsPanel.expanded
                        }
                        ColumnLayout {
                            objectName: "compressionToolsDetails"
                            visible: toolsPanel.expanded
                            Layout.fillWidth: true
                            spacing: 8

                            Label {
                                Layout.fillWidth: true
                                visible: toolsPanel.status.busy || Boolean(toolsPanel.status.error)
                                text: toolsPanel.status.busy ? qsTr("Checking compression tools…")
                                    : String(toolsPanel.status.error || "")
                                color: App.Theme.textSecondary
                                wrapMode: Text.Wrap
                            }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: page.width >= 700 ? 3 : 2
                                columnSpacing: 16
                                rowSpacing: 10
                                uniformCellWidths: true
                                Repeater {
                                    model: toolsPanel.status.rows || []
                                    delegate: LabeledValue {
                                        id: toolRow
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Layout.alignment: Qt.AlignTop
                                        wrap: true
                                        label: modelData.name
                                        value: modelData.source === "bundled" ? qsTr("Included in Flatpak")
                                            : modelData.source === "host" ? qsTr("Detected on host")
                                            : modelData.package ? qsTr("Missing on host · %1").arg(modelData.package)
                                            : qsTr("Missing on host")
                                        HoverHandler { id: toolHover }
                                        ToolTip.visible: toolHover.hovered && Boolean(toolRow.modelData.path)
                                        ToolTip.text: String(toolRow.modelData.path || "")
                                    }
                                }
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: toolsPanel.status.fuseAccess === false
                                text: qsTr("The host user cannot access /dev/fuse.")
                                color: App.Theme.textSecondary
                                wrapMode: Text.Wrap
                            }
                            Label {
                                visible: installTools.text !== ""
                                Layout.fillWidth: true
                                text: qsTr("Run on the host to install missing tools")
                                wrapMode: Text.Wrap
                                color: App.Theme.textSecondary
                            }
                            TextEdit {
                                id: installTools
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: toolsPanel.status.install || ""
                                textFormat: TextEdit.PlainText
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                color: App.Theme.text
                                font.family: "monospace"
                                Accessible.name: qsTr("Install command")
                            }
                            RowLayout {
                                AppButton {
                                    visible: installTools.text !== ""
                                    text: qsTr("Copy install command")
                                    onClicked: {
                                        installTools.selectAll()
                                        installTools.copy()
                                        installTools.deselect()
                                    }
                                }
                                AppButton {
                                    text: qsTr("Refresh tool check")
                                    enabled: !toolsPanel.status.busy
                                    onClicked: toolsPanel.refresh()
                                }
                            }
                        }
                    }
                }
            }

            SurfaceCard {
                Layout.fillWidth: true
                Layout.leftMargin: App.Theme.contentPadding
                Layout.rightMargin: App.Theme.contentPadding
                padding: 20

                contentItem: ColumnLayout {
                    spacing: 4

                    RowLayout {
                        Layout.fillWidth: true
                        Label {
                            Layout.fillWidth: true
                            text: qsTr("Automatic Btrfs compression")
                            color: App.Theme.text
                            font.pixelSize: 17
                            font.weight: Font.Bold
                        }
                    }

                    Label {
                        Layout.fillWidth: true
                        text: qsTr("Off is the safe default. When enabled, GameOpti may queue compression only while the application is open and only after every Btrfs safety check succeeds.")
                        color: App.Theme.textSecondary
                        font.pixelSize: App.Theme.fontCaption
                        wrapMode: Text.WordWrap
                    }

                    SettingRow {
                        Layout.fillWidth: true
                        title: qsTr("Automatic compression")
                        description: qsTr("Choose which locally detected Steam events may trigger the guarded workflow")

                        AppComboBox {
                            property var values: [
                                "Off",
                                "After new game installation",
                                "After game update",
                                "After installation and update"
                            ]
                            property var labels: [
                                qsTr("Off"),
                                qsTr("After new game installation"),
                                qsTr("After game update"),
                                qsTr("After installation and update")
                            ]
                            Layout.preferredWidth: 240
                            model: labels
                            currentIndex: page.indexOfValue(
                                              values,
                                              page.automaticCompressionMode,
                                              0)
                            onActivated: function(index) {
                                page.save("automaticCompressionMode", values[index])
                            }
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        enabled: page.automaticCompressionEnabled
                        spacing: 4

                        Divider { Layout.fillWidth: true }

                        SettingRow {
                            Layout.fillWidth: true
                            title: qsTr("Automatic profile")
                            description: qsTr("Auto compares measured levels; Balanced is the predictable fixed choice")

                            AppComboBox {
                                property var values: ["Fast", "Balanced", "Maximum", "Auto"]
                                property var labels: [qsTr("Fast"), qsTr("Balanced"), qsTr("Maximum"), qsTr("Auto")]
                                Layout.preferredWidth: 170
                                model: labels
                                currentIndex: page.indexOfValue(
                                                  values,
                                                  page.setting(
                                                      ["automaticCompressionProfile",
                                                       "automatic_compression_profile"],
                                                      "Auto"),
                                                  3)
                                onActivated: function(index) {
                                    page.save("automaticCompressionProfile", values[index])
                                }
                            }
                        }

                        Divider { Layout.fillWidth: true }

                        SettingRow {
                            Layout.fillWidth: true
                            title: qsTr("Safety delay")
                            description: qsTr("Wait after Steam becomes stable before starting analysis or compression")

                            RowLayout {
                                AppTextField {
                                    id: automaticDelayField
                                    Layout.preferredWidth: 110
                                    text: String(page.setting(
                                                     ["automaticCompressionDelaySeconds",
                                                      "automatic_compression_delay_seconds"],
                                                     300))
                                    horizontalAlignment: Text.AlignRight
                                    inputMethodHints: Qt.ImhDigitsOnly
                                    validator: IntValidator { bottom: 0; top: 86400 }
                                    onEditingFinished: {
                                        if (acceptableInput)
                                            page.save("automaticCompressionDelaySeconds",
                                                      Number(text))
                                    }
                                }
                                Label {
                                    text: qsTr("s")
                                    color: App.Theme.textSecondary
                                }
                            }
                        }

                        Divider { Layout.fillWidth: true }

                        SettingRow {
                            Layout.fillWidth: true
                            title: qsTr("Minimum free space")
                            description: qsTr("Do not start if the Btrfs filesystem has less free space")

                            RowLayout {
                                AppTextField {
                                    id: minimumFreeSpaceField
                                    Layout.preferredWidth: 110
                                    text: String(page.setting(
                                                     ["automaticCompressionMinFreeGb",
                                                      "automatic_compression_min_free_gb"],
                                                     10))
                                    horizontalAlignment: Text.AlignRight
                                    inputMethodHints: Qt.ImhFormattedNumbersOnly
                                    validator: DoubleValidator {
                                        bottom: 0
                                        top: 1000000
                                        decimals: 1
                                        notation: DoubleValidator.StandardNotation
                                    }
                                    onEditingFinished: {
                                        if (acceptableInput)
                                            page.save("automaticCompressionMinFreeGb",
                                                      Number(text))
                                    }
                                }
                                Label {
                                    text: qsTr("GiB")
                                    color: App.Theme.textSecondary
                                }
                            }
                        }

                        Divider { Layout.fillWidth: true }

                        SettingRow {
                            Layout.fillWidth: true
                            title: qsTr("Completion notifications")
                            description: qsTr("Notify after automatic compression succeeds, fails, or is blocked")

                            AppSwitch {
                                checked: Boolean(page.setting(
                                                     ["automaticCompressionNotify",
                                                      "automatic_compression_notify"],
                                                     true))
                                onToggled: page.save("automaticCompressionNotify", checked)
                            }
                        }
                    }

                    Rectangle {
                        visible: page.automaticCompressionEnabled
                        Layout.fillWidth: true
                        Layout.preferredHeight: automaticSafetyText.implicitHeight + 24
                        radius: App.Theme.radiusMedium
                        color: App.Theme.warningSoft

                        Label {
                            id: automaticSafetyText
                            anchors.fill: parent
                            anchors.margins: 12
                            text: qsTr("Automatic mode never bypasses safeguards: unavailable libraries, running or updating games, insufficient space, shared extents, and unknown shared-extent state all block writes.")
                            color: App.Theme.warning
                            font.pixelSize: App.Theme.fontCaption
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }

            // The informational "Safety" card was removed at the owner's request.
            // Operation safeguards live in the backend and are unchanged.
            // "Experimental features" is not shown: nothing reads experimental_features
            // (the stored value is preserved).

            Item { Layout.preferredHeight: App.Theme.contentPadding }
        }
    }
}
