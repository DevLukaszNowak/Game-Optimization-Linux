pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

SurfaceCard {
    id: card

    required property var controller
    property string gameId: ""
    // The optimization tab owns the analysis, settings plan and recording actions.
    property var analysis: ({})
    property var settingsPlan: ({})
    property var settingsOptions: ({})
    property bool busy: false
    signal recordRequested()
    signal importRequested()
    signal revertRequested(string changeId)
    signal failed(string message)

    readonly property var view: analysis.status === "completed" && controller && controller.getCausePlan && gameId
                                ? controller.getCausePlan(gameId) : ({})
    readonly property var bundle: view.bundle || ({})
    property var choices: ({})
    property bool includeSettings: false
    // With both parts pending, the settings card below offers the one comparison.
    readonly property bool settingsPending: Boolean(analysis.appliedChange)
                                            && analysis.appliedChange.kind === "settings_bundle"
    onGameIdChanged: { choices = ({}); includeSettings = false }

    // Manual advice is shown once per cause under one subheading; launch
    // changes, including blocked ones, stay in the main list with their reason.
    function isManual(item) { return item.kind === "advice" && !item.blocked }
    function reasons(items) {
        var seen = []
        for (var i = 0; i < items.length; ++i) {
            var why = App.I18n.message(String(items[i].why || ""))
            if (why && seen.indexOf(why) < 0) seen.push(why)
        }
        return seen.join(" · ")
    }

    function isSelected(item) { return choices[item.id] === undefined ? Boolean(item.selected) : choices[item.id] }

    function selectedIds() {
        var ids = []
        var plans = view.plans || []
        for (var i = 0; i < plans.length; ++i)
            for (var j = 0; j < plans[i].items.length; ++j) {
                var item = plans[i].items[j]
                if (item.kind === "auto" && isSelected(item)) ids.push(item.id)
            }
        return ids
    }

    function apply() {
        var result = controller.applyCausePlan(gameId, selectedIds(), view.token,
                                               includeSettings && settingsPlan.canApply && settingsPlan.canCompare ? settingsOptions : ({}))
        if (!result || !result.success)
            failed(App.I18n.message(String(result && result.error || "")))
    }

    function resultText() {
        var text = verdictText()
        if (text && (bundle.activation || ({})).imported)
            text += " " + qsTr("The comparison was imported, so GameOpti did not check that it used the launch changes.")
        return text
    }

    function verdictText() {
        switch ((bundle.comparison || ({})).reason) {
        case "average_gain": return qsTr("Launch changes kept. Average FPS rose by at least 5%.")
        case "smoother": return qsTr("Launch changes kept. The 1% lows or stutter rate improved.")
        case "regression": return qsTr("Launch changes reverted because performance regressed.")
        case "no_clear_gain": return qsTr("Launch changes reverted because the comparison showed no clear improvement.")
        case "insufficient_data": return qsTr("Launch changes reverted because the comparison could not be evaluated.")
        case "activation_unverified": return qsTr("Launch changes reverted because the comparison launch did not use them.")
        case "manual_revert": return qsTr("Launch changes reverted.")
        default: return ""
        }
    }

    visible: Boolean((view.plans || []).length) || Boolean(bundle.id)
    implicitHeight: content.implicitHeight + 40

    ColumnLayout {
        id: content
        anchors.fill: parent
        anchors.margins: 20
        spacing: 10

        Label {
            Layout.fillWidth: true
            text: qsTr("Plan by detected cause")
            font.pixelSize: 18
            font.weight: Font.Bold
            color: App.Theme.text
        }
        Repeater {
            model: card.view.plans || []
            ColumnLayout {
                id: cause
                required property var modelData
                readonly property var launchItems: cause.modelData.items.filter(function(item) { return !card.isManual(item) })
                readonly property var manualItems: cause.modelData.items.filter(function(item) { return card.isManual(item) })
                Layout.fillWidth: true
                Layout.topMargin: 4
                spacing: 8
                Label {
                    Layout.fillWidth: true
                    text: App.I18n.message(cause.modelData.title)
                    font.pixelSize: 15
                    font.bold: true
                    color: App.Theme.text
                    wrapMode: Text.WordWrap
                }
                Label {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: card.reasons(cause.modelData.items)
                    color: App.Theme.textMuted
                    wrapMode: Text.WordWrap
                }
                Repeater {
                    model: cause.launchItems
                    RowLayout {
                        id: row
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 10
                        AppSwitch {
                            objectName: "causeItem_" + row.modelData.id
                            visible: row.modelData.kind === "auto" && !card.view.pending
                            Layout.alignment: Qt.AlignTop
                            Accessible.name: App.I18n.message(row.modelData.title)
                            checked: card.isSelected(row.modelData)
                            onToggled: {
                                var next = Object.assign({}, card.choices)
                                next[row.modelData.id] = checked
                                card.choices = next
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Label {
                                Layout.fillWidth: true
                                text: App.I18n.message(row.modelData.title)
                                      + (row.modelData.value && row.modelData.kind === "auto" ? qsTr(" (%1 FPS)").arg(row.modelData.value) : "")
                                color: App.Theme.text
                                wrapMode: Text.WordWrap
                            }
                            Label {
                                Layout.fillWidth: true
                                text: App.I18n.message(row.modelData.effect)
                                color: App.Theme.textSecondary
                                wrapMode: Text.WordWrap
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: text.length > 0
                                text: row.modelData.blocked ? App.I18n.message(row.modelData.blocked) : ""
                                color: App.Theme.textMuted
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
                Label {
                    Layout.fillWidth: true
                    Layout.topMargin: cause.launchItems.length ? 4 : 0
                    visible: cause.manualItems.length > 0
                    text: qsTr("You can also try")
                    color: App.Theme.text
                    font.bold: true
                    wrapMode: Text.WordWrap
                }
                Repeater {
                    model: cause.manualItems
                    ColumnLayout {
                        id: advice
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            Layout.fillWidth: true
                            text: "• " + App.I18n.message(advice.modelData.title)
                            color: App.Theme.text
                            wrapMode: Text.WordWrap
                        }
                        Label {
                            Layout.fillWidth: true
                            Layout.leftMargin: 12
                            text: App.I18n.message(advice.modelData.effect)
                            color: App.Theme.textSecondary
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }
        }
        RowLayout {
            visible: Boolean(card.view.canApply) && Boolean(card.settingsPlan.canApply && card.settingsPlan.canCompare)
            AppSwitch {
                objectName: "causeIncludeSettings"
                checked: card.includeSettings
                onToggled: card.includeSettings = checked
            }
            Label {
                Layout.fillWidth: true
                text: qsTr("Also apply the settings plan and measure both together")
                color: App.Theme.text
                wrapMode: Text.WordWrap
            }
        }
        Label {
            Layout.fillWidth: true
            visible: Boolean(card.view.blockedReason) && !card.view.pending
            text: App.I18n.message(String(card.view.blockedReason || ""))
            color: App.Theme.textSecondary
            wrapMode: Text.WordWrap
        }
        AppButton {
            objectName: "applyCausePlan"
            visible: !card.view.pending
            enabled: Boolean(card.view.canApply) && !card.busy && card.selectedIds().length > 0
            text: qsTr("Apply launch changes")
            kind: "primary"
            onClicked: card.apply()
        }
        Label {
            Layout.fillWidth: true
            visible: Boolean(card.view.pending) && !card.settingsPending
            text: card.analysis.settingsBundleError ? App.I18n.message(String(card.analysis.settingsBundleError))
                  : card.analysis.settingsBundleWaiting ? qsTr("Comparison saved. Close the game to finish verification.")
                  : qsTr("Record one comparison in the same scene and with the same resolution and frame cap, after shader warm-up.")
            color: App.Theme.textSecondary
            wrapMode: Text.WordWrap
        }
        Label {
            Layout.fillWidth: true
            visible: !card.view.pending && text.length > 0
            text: card.resultText()
            color: App.Theme.textSecondary
            wrapMode: Text.WordWrap
        }
        RowLayout {
            enabled: !card.busy
            AppButton {
                objectName: "recordCauseComparison"
                visible: Boolean(card.view.pending) && !card.settingsPending
                enabled: !card.analysis.settingsBundleWaiting && !card.analysis.settingsBundleError
                text: qsTr("Record comparison")
                kind: "primary"
                onClicked: card.recordRequested()
            }
            AppButton {
                objectName: "importCauseComparison"
                visible: Boolean(card.view.pending) && !card.settingsPending
                enabled: !card.analysis.settingsBundleWaiting && !card.analysis.settingsBundleError
                text: qsTr("Import comparison")
                kind: "secondary"
                onClicked: card.importRequested()
            }
            AppButton {
                objectName: "revertCausePlan"
                visible: card.bundle.state === "applied" || card.bundle.state === "kept"
                text: qsTr("Revert launch changes")
                kind: "secondary"
                onClicked: card.revertRequested(String(card.bundle.id))
            }
        }
    }
}
