pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

// The settings GameOpti can really read and write for this game. Several chosen
// values are written together by the page's "Apply selected" button.
ColumnLayout {
    id: panel

    // The optimization tab owns the profile, the analysis and the selection.
    required property var host
    readonly property var analysis: host.gameAnalysis
    readonly property var settings: analysis.settingsAnalysis || ({})
    readonly property var plan: host.settingsPlan
    readonly property bool completed: analysis.status === "completed"
    readonly property bool running: analysis.status === "running"
    readonly property bool unsupported: host.settingsUnsupported
    readonly property var editable: completed && !unsupported
        ? (settings.detected || []).filter(item => item.modifiable && item.adapter !== "generic") : []
    readonly property bool nothingToEdit: completed && !unsupported && editable.length === 0
    readonly property var recommended: {
        var result = ({})
        var changes = plan.changes || []
        for (var i = 0; i < changes.length; ++i)
            result[[(changes[i].filesToModify || [])[0], changes[i].configSection, changes[i].configKey].join("\n")] = String(changes[i].proposedValue)
        return result
    }
    readonly property bool pendingTest: Boolean(analysis.appliedChange && analysis.appliedChange.state === "applied")
    readonly property bool severalFiles: editable.some(item => item.file !== editable[0].file)
    readonly property var goalValues: ["best_quality", "maximum_performance"]

    spacing: 14

    // Game menu words for the raw values stored in the settings file.
    function valueLabel(value) {
        switch (String(value).toLowerCase()) {
        case "off": case "false": return qsTr("Off")
        case "on": case "true": return qsTr("On")
        case "low": return qsTr("Low")
        case "medium": return qsTr("Medium")
        case "high": return qsTr("High")
        case "ultra": return qsTr("Ultra")
        }
        return String(value)
    }
    function proposedFor(item) { return recommended[[item.file, item.section, item.key].join("\n")] || "" }
    function selectRecommended() {
        var next = ({})
        for (var i = 0; i < editable.length; ++i) {
            var value = proposedFor(editable[i])
            if (value.length > 0) next[editable[i].instanceId] = value
        }
        host.settingSelection = next
    }

    component Note: Label {
        Layout.fillWidth: true
        color: App.Theme.textSecondary
        wrapMode: Text.WordWrap
    }
    component Title: Label {
        Layout.fillWidth: true
        color: App.Theme.text
        font.pixelSize: App.Theme.fontTitle
        font.bold: true
        wrapMode: Text.WordWrap
    }

    SurfaceCard {
        objectName: "settingsUnsupportedCard"
        visible: panel.unsupported
        Layout.fillWidth: true
        padding: 20
        contentItem: ColumnLayout {
            Note {
                objectName: "settingsUnsupportedMessage"
                color: App.Theme.text
                text: qsTr("This game does not support automatic settings optimization (there is no supported settings file — change the settings in the game menu).")
            }
        }
    }

    SurfaceCard {
        objectName: "settingsAnalyzeCard"
        visible: !panel.unsupported && (!panel.completed || panel.nothingToEdit)
        Layout.fillWidth: true
        padding: 20
        contentItem: ColumnLayout {
            spacing: 10
            Title { text: qsTr("Game settings") }
            Note {
                text: panel.analysis.status === "failed" ? App.I18n.message(String(panel.analysis.error || qsTr("Game analysis failed")))
                      : panel.nothingToEdit && panel.settings.status === "unavailable" ? qsTr("No settings file was found. Start the game once, close it and analyze again.")
                      : panel.nothingToEdit && panel.settings.status === "invalid" ? qsTr("The settings file could not be read. Change a setting in the game menu, close the game and analyze again.")
                      : panel.nothingToEdit ? qsTr("No setting in this file can be changed safely. Change settings in the game menu.")
                      : qsTr("Analyze the game to read its settings file. Nothing is changed and FPS is not measured.")
                color: panel.analysis.status === "failed" ? App.Theme.danger : App.Theme.textSecondary
            }
            AppButton {
                objectName: "analyzeGameOptimizationButton"
                text: panel.running ? qsTr("Analyzing…") : panel.nothingToEdit ? qsTr("Re-analyze") : qsTr("Analyze Game")
                kind: "primary"
                busy: panel.running
                enabled: !panel.running
                onClicked: panel.host.analyzeGame()
            }
        }
    }

    SurfaceCard {
        objectName: "settingsGoalCard"
        visible: !panel.unsupported
        Layout.fillWidth: true
        padding: 20
        contentItem: ColumnLayout {
            spacing: 10
            SettingRow {
                Layout.fillWidth: true
                title: qsTr("Analysis goal")
                description: qsTr("Decides which changes are recommended.")
                AppComboBox {
                    objectName: "analysisGoal"
                    Layout.preferredWidth: 230
                    model: [qsTr("Quality"), qsTr("Performance")]
                    currentIndex: panel.host.settingsGoal === "performance" ? 1 : 0
                    Accessible.name: qsTr("Analysis goal")
                    onActivated: function(index) { panel.host.choosePreset(panel.goalValues[index]) }
                }
            }
            SettingRow {
                Layout.fillWidth: true
                title: qsTr("Target FPS")
                description: qsTr("Empty lets the analysis goal decide.")
                AppTextField {
                    objectName: "optimizationTargetFps"
                    Layout.preferredWidth: 230
                    text: panel.host.targetFpsMode === "manual" ? String(panel.host.targetFps) : ""
                    readonly property int automaticTarget: Number(panel.plan.defaultTarget || 0)
                    placeholderText: automaticTarget > 0 ? qsTr("Automatic (%1)").arg(automaticTarget) : qsTr("Automatic")
                    validator: IntValidator { bottom: 15; top: 1000 }
                    Accessible.name: qsTr("Target FPS")
                    onTextEdited: {
                        if (text === "") { panel.host.useAutomaticFps(); return }
                        if (!acceptableInput) return
                        // Read first: switching the mode re-evaluates the field's text binding.
                        const typed = Number(text)
                        panel.host.targetFps = typed
                        panel.host.targetFpsMode = "manual"
                        panel.host.changed("fps")
                    }
                }
            }
            SettingRow {
                Layout.fillWidth: true
                visible: panel.host.displays.length > 1
                title: qsTr("Reference monitor")
                description: qsTr("Sets the screen size and refresh rate used for recommendations and Gamescope defaults.")
                AppComboBox {
                    objectName: "optimizationReferenceMonitor"
                    Layout.preferredWidth: 230
                    model: panel.host.displayLabels
                    currentIndex: panel.host.indexOf(panel.host.displayValues, panel.host.targetDisplayId, 0)
                    Accessible.name: qsTr("Reference monitor")
                    onActivated: function(index) {
                        panel.host.targetDisplayId = panel.host.displayValues[index]
                        panel.host.applyDisplayDefaults()
                        panel.host.changed("display")
                    }
                }
            }
            AppCheckBox {
                objectName: "includeVisualPreferences"
                visible: panel.completed && panel.editable.length > 0
                text: qsTr("Include visual preferences")
                checked: panel.host.settingsPreferences
                onToggled: panel.host.settingsPreferences = checked
            }
        }
    }

    SurfaceCard {
        objectName: "settingsListCard"
        visible: panel.completed && panel.editable.length > 0
        Layout.fillWidth: true
        padding: 20
        contentItem: ColumnLayout {
            spacing: 10
            Title { text: qsTr("Settings in this game") }
            Note { text: qsTr("Tick the settings to change and choose their values. A backup is made before the file is written.") }
            Note {
                readonly property var reasons: panel.analysis.staleReasons || []
                visible: reasons.length > 0
                color: App.Theme.warning
                text: qsTr("Saved analysis requires refresh: %1").arg(App.I18n.joinAnalysis(reasons, "; "))
            }
            Note { visible: text.length > 0; text: panel.host.settingsPlanMessage() }
            Note {
                visible: Boolean(panel.plan.throughputOnly)
                color: App.Theme.warning
                text: qsTr("Graphics changes may improve FPS but are unlikely to fix these stutters. Repeat the same scene after shader warm-up.")
            }
            Note {
                visible: Number(panel.plan.suggestedCap || 0) > 0
                text: qsTr("Try a %1 FPS limit in the game menu or use Gamescope FPS limit if Gamescope is enabled.").arg(panel.plan.suggestedCap || 0)
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                AppButton {
                    objectName: "selectRecommendedSettings"
                    compact: true
                    kind: "secondary"
                    visible: Object.keys(panel.recommended).length > 0
                    enabled: !panel.pendingTest
                    text: qsTr("Select recommended")
                    onClicked: panel.selectRecommended()
                }
                AppButton {
                    compact: true
                    kind: "secondary"
                    visible: panel.host.selectedCount > 0
                    text: qsTr("Clear selection")
                    onClicked: panel.host.settingSelection = ({})
                }
                AppButton {
                    objectName: "reanalyzeSettingsButton"
                    compact: true
                    kind: "secondary"
                    text: panel.running ? qsTr("Analyzing…") : qsTr("Re-analyze")
                    enabled: !panel.running
                    onClicked: panel.host.analyzeGame()
                }
            }

            Repeater {
                model: panel.editable
                ColumnLayout {
                    id: row
                    required property var modelData
                    readonly property string proposed: panel.proposedFor(modelData)
                    readonly property var choices: modelData.alternativeValues || []
                    readonly property string chosen: panel.host.settingSelection[modelData.instanceId]
                                                     || proposed || String(modelData.suggestedValue || choices[0] || "")
                    readonly property bool ticked: panel.host.settingSelection[modelData.instanceId] !== undefined
                    function store(value, selected) {
                        var next = Object.assign({}, panel.host.settingSelection)
                        if (selected) next[modelData.instanceId] = value
                        else delete next[modelData.instanceId]
                        panel.host.settingSelection = next
                    }
                    Layout.fillWidth: true
                    spacing: 6

                    Divider { Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 12
                        AppCheckBox {
                            objectName: "settingCheck_" + row.modelData.id
                            enabled: !panel.pendingTest && row.choices.length > 0
                            checked: row.ticked
                            Accessible.name: row.modelData.label
                            onToggled: row.store(row.chosen, checked)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 2
                            Label {
                                Layout.fillWidth: true
                                text: App.I18n.analysisMessage(row.modelData.label || row.modelData.key || "")
                                color: App.Theme.text
                                font.weight: Font.DemiBold
                                wrapMode: Text.WordWrap
                            }
                            Note {
                                text: qsTr("Now: %1").arg(panel.valueLabel(row.modelData.value))
                                      + (row.proposed ? "  ·  " + qsTr("Recommended: %1").arg(panel.valueLabel(row.proposed)) : "")
                                font.pixelSize: App.Theme.fontCaption
                            }
                            Note {
                                visible: panel.severalFiles
                                text: String(row.modelData.file || "")
                                color: App.Theme.textMuted
                                font.pixelSize: App.Theme.fontCaption
                                wrapMode: Text.WrapAnywhere
                            }
                            Note {
                                visible: text.length > 0
                                text: row.modelData.visualCost ? qsTr("Effect on the image: %1").arg(row.modelData.visualCost) : ""
                                color: App.Theme.textMuted
                                font.pixelSize: App.Theme.fontCaption
                            }
                        }
                        AppComboBox {
                            objectName: "settingValue_" + row.modelData.id
                            Layout.preferredWidth: 170
                            enabled: !panel.pendingTest
                            model: row.choices.map(choice => panel.valueLabel(choice))
                            currentIndex: Math.max(0, row.choices.indexOf(row.chosen))
                            Accessible.name: row.modelData.label
                            onActivated: function(index) { row.store(String(row.choices[index]), true) }
                        }
                    }
                }
            }
        }
    }

    // Changes GameOpti cannot write itself, such as the upscaler choice.
    SurfaceCard {
        visible: levers.count > 0 && !panel.unsupported && panel.completed
        Layout.fillWidth: true
        padding: 20
        contentItem: ColumnLayout {
            spacing: 6
            Title { text: qsTr("Change these in the game menu") }
            Repeater {
                id: levers
                model: panel.plan.manualLevers || []
                Note {
                    required property var modelData
                    text: String(modelData.automaticReason || "")
                }
            }
        }
    }

    // An applied settings change: its comparison, result and revert.
    SurfaceCard {
        visible: !panel.unsupported && (panel.host.bundleApplied || panel.host.settingsBundle.state === "kept"
                                        || Boolean(panel.analysis.settingsBundleError)
                                        || panel.host.settingsBundleResult().length > 0)
        Layout.fillWidth: true
        padding: 20
        contentItem: ColumnLayout {
            spacing: 10
            Title { text: qsTr("Last settings change") }
            Repeater {
                model: panel.host.settingsBundle.settings || []
                LabeledValue {
                    required property var modelData
                    Layout.fillWidth: true
                    label: String(modelData.settingLabel || "")
                    value: qsTr("%1 → %2").arg(modelData.currentValue).arg(modelData.proposedValue)
                }
            }
            Note {
                visible: panel.host.bundleApplied
                text: panel.analysis.settingsBundleWaiting
                      ? qsTr("Comparison saved. Close the game to finish verification.")
                      : qsTr("Record one comparison in the same scene and with the same resolution and frame cap, after shader warm-up.")
            }
            Note {
                visible: text.length > 0
                text: panel.analysis.settingsBundleError
                      ? qsTr("Settings verification could not finish. %1").arg(App.I18n.message(String(panel.analysis.settingsBundleError)))
                      : panel.host.settingsBundleResult()
                color: panel.analysis.settingsBundleError ? App.Theme.danger : App.Theme.text
            }
            Repeater {
                model: panel.host.settingsBundle.comparison ? [
                    [qsTr("Average FPS"), "averageFps"],
                    [qsTr("1% low FPS"), "onePercentLowFps"],
                    [qsTr("Stutters per minute"), "stuttersPerMinute"]
                ] : []
                LabeledValue {
                    id: metricRow
                    required property var modelData
                    Layout.fillWidth: true
                    label: modelData[0]
                    function formatMetric(metrics) {
                        var metric = (metrics || ({}))[modelData[1]]
                        return metric === undefined || metric === null ? qsTr("Unknown") : App.I18n.decimal(Number(metric).toFixed(1))
                    }
                    value: qsTr("%1 → %2").arg(metricRow.formatMetric(panel.host.settingsBundle.comparison.before))
                                          .arg(metricRow.formatMetric(panel.host.settingsBundle.comparison.after))
                }
            }
            Flow {
                objectName: "settingsBundleActions"
                Layout.fillWidth: true
                spacing: 8
                enabled: !panel.host.measurementActive() && panel.host.baselineStatus() !== "processing"
                AppButton {
                    visible: panel.host.bundleApplied
                    text: qsTr("Record comparison")
                    enabled: !panel.analysis.settingsBundleWaiting && !panel.analysis.settingsBundleError
                    kind: "primary"
                    onClicked: panel.host.recordComparison()
                }
                AppButton {
                    visible: panel.host.bundleApplied
                    text: qsTr("Import comparison")
                    enabled: !panel.analysis.settingsBundleWaiting && !panel.analysis.settingsBundleError
                    kind: "secondary"
                    onClicked: panel.host.importComparison()
                }
                AppButton {
                    objectName: "revertSettingsButton"
                    visible: panel.host.bundleApplied
                             || (panel.host.settingsBundle.state === "kept" && !panel.host.pendingOptimizationTest())
                    text: qsTr("Revert settings bundle")
                    kind: "secondary"
                    onClicked: panel.host.revertActiveChange(panel.host.bundleApplied ? "" : panel.host.settingsBundle.id)
                }
            }
        }
    }

    // A single-setting test left over from an earlier version.
    SurfaceCard {
        visible: panel.pendingTest && Boolean(panel.analysis.appliedChange.config_adapter)
        Layout.fillWidth: true
        padding: 20
        selected: true
        contentItem: ColumnLayout {
            spacing: 8
            Title { text: qsTr("Pending optimization test"); color: App.Theme.warning }
            Note {
                color: App.Theme.text
                text: qsTr("%1: %2 -> %3").arg(App.I18n.analysisMessage(panel.host.activeChangeValue("setting_label")
                                                                      || panel.host.activeChangeValue("config_key")))
                      .arg(panel.host.activeChangeValue("current_value"))
                      .arg(panel.host.activeChangeValue("proposed_value"))
            }
            Note { text: qsTr("The config change was applied and verified. Record a representative comparison before keeping it.") }
            Note {
                visible: String((panel.analysis.comparison || ({})).outcome || "") === "insufficient_data"
                color: App.Theme.warning
                text: qsTr("Comparison measurement was recorded but was not representative enough. The original baseline is unchanged.")
            }
            Flow {
                Layout.fillWidth: true
                spacing: 8
                readonly property string outcome: String((panel.analysis.comparison || ({})).outcome || "")
                AppButton {
                    text: parent.outcome === "insufficient_data" ? qsTr("Record comparison again") : qsTr("Record comparison")
                    kind: "primary"
                    onClicked: panel.host.recordComparison(parent.outcome === "insufficient_data")
                }
                AppButton {
                    visible: parent.outcome.length > 0 && parent.outcome !== "insufficient_data"
                    text: qsTr("Keep change")
                    onClicked: panel.host.keepActiveChange()
                }
                AppButton {
                    text: qsTr("Revert now")
                    kind: (panel.analysis.comparison || ({})).recommendRevert ? "danger" : "secondary"
                    onClicked: panel.host.revertActiveChange()
                }
            }
        }
    }
}
