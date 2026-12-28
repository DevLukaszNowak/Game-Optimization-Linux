pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

ColumnLayout {
    id: history
    objectName: "frametimeHistory"
    property var controller
    property string gameId
    property bool opened: false
    // False where the history is a whole section: always open, without the toggle.
    property bool collapsible: true
    property var sessions: []
    property var traces: []
    property string firstId: ""
    property string secondId: ""
    property string historyRequest: ""
    property string chartRequest: ""
    property string errorMessage: ""
    property bool loading: false
    readonly property bool canCompare: firstId !== "" && secondId !== "" && firstId !== secondId
    Layout.fillWidth: true
    spacing: 10

    function requestId() { return String(Date.now()) + "-" + String(Math.random()) }

    function refresh() {
        if (!opened || !gameId || !controller || !controller.requestFrametimeHistory) return
        historyRequest = requestId()
        errorMessage = ""
        loading = controller.requestFrametimeHistory(gameId, historyRequest, "", "")
    }

    function compare() {
        if (!canCompare || !controller || !controller.requestFrametimeHistory) return
        chartRequest = requestId()
        traces = []
        loading = controller.requestFrametimeHistory(gameId, chartRequest, firstId, secondId)
    }

    function selectSession(which, index) {
        const newId = sessions[index] ? sessions[index].id : ""
        if (which === 0) firstId = newId
        else secondId = newId
        traces = []
        chartRequest = ""
        loading = false
        errorMessage = ""
        refreshChart.restart()
    }

    onGameIdChanged: {
        sessions = []
        traces = []
        firstId = ""
        secondId = ""
        historyRequest = ""
        chartRequest = ""
        loading = false
        errorMessage = ""
        if (opened) refresh()
    }
    // New recordings may have appeared since the section was last shown.
    onVisibleChanged: if (visible && !collapsible) refresh()
    Component.onCompleted: if (!collapsible && !historyRequest) refresh()
    Timer { id: refreshChart; interval: 80; onTriggered: history.compare() }

    Connections {
        target: history.controller || null
        ignoreUnknownSignals: true
        function onFrametimeHistoryReady(key, request, result) {
            if (key !== history.gameId || !history.opened) return
            if (request === history.historyRequest) {
                history.loading = false
                if (result.error) {
                    history.errorMessage = result.error
                    return
                }
                history.sessions = result.sessions || []
                const ids = history.sessions.map(row => row.id)
                if (!ids.includes(history.firstId)) history.firstId = ids[1] || ids[0] || ""
                if (!ids.includes(history.secondId)) history.secondId = ids[0] || ""
                if (history.canCompare) history.compare()
                else history.traces = []
            } else if (request === history.chartRequest) {
                history.loading = false
                history.errorMessage = String(result.error || "")
                history.traces = result.traces || []
            }
        }
    }

    AppButton {
        objectName: "frametimeHistoryToggle"
        visible: history.collapsible
        text: qsTr("Compare saved frametime sessions")
        onClicked: {
            history.opened = !history.opened
            if (history.opened) history.refresh()
        }
    }

    SurfaceCard {
        Layout.fillWidth: true
        visible: history.opened
        padding: 14
        contentItem: ColumnLayout {
            spacing: 12

            Label {
                text: qsTr("Frametime comparison")
                color: App.Theme.text
                font.bold: true
                font.pixelSize: App.Theme.fontBodyLarge
            }

            GridLayout {
                Layout.fillWidth: true
                columns: history.width >= 680 ? 2 : 1
                columnSpacing: 12
                rowSpacing: 8
                visible: history.sessions.length > 0

                Repeater {
                    model: [qsTr("Session A"), qsTr("Session B")]
                    delegate: ColumnLayout {
                        id: select
                        required property string modelData
                        required property int index
                        Layout.fillWidth: true
                        Label { text: select.modelData; color: App.Theme.textSecondary }
                        AppComboBox {
                            objectName: select.index === 0 ? "frametimeFirstSession" : "frametimeSecondSession"
                            Layout.fillWidth: true
                            Accessible.name: select.modelData
                            model: history.sessions.map(function(row) {
                                const date = new Date(row.recordedAt).toLocaleString(Qt.locale(), Locale.ShortFormat)
                                return row.filename ? qsTr("%1 · %2").arg(date).arg(row.filename)
                                    : qsTr("%1 · Imported CSV").arg(date) + " · " + row.id.slice(-5)
                            })
                            currentIndex: history.sessions.findIndex(row => row.id === (select.index === 0 ? history.firstId : history.secondId))
                            optionEnabled: function(index) { return index >= 0 && index < history.sessions.length }
                            onActivated: function(i) { history.selectSession(select.index, i) }
                        }
                    }
                }
            }

            Label {
                visible: !history.loading && (!history.canCompare || history.errorMessage !== "")
                Layout.fillWidth: true
                color: App.Theme.textSecondary
                wrapMode: Text.WordWrap
                text: history.errorMessage ? qsTr(history.errorMessage)
                    : history.sessions.length < 2 ? qsTr("Record or import two sessions for this game.")
                    : qsTr("Select two different sessions.")
            }
            Label {
                visible: history.loading
                text: qsTr("Reading saved sessions…")
                color: App.Theme.textSecondary
            }

            FrametimeChart {
                visible: history.traces.length === 2
                traces: history.traces
            }

            Label {
                visible: history.traces.length === 2
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: App.Theme.textSecondary
                text: qsTr("VerseHUD records every frame. MangoHud CSV files contain periodic samples.")
                    + (history.traces.some(row => row.sampleCount > row.points.length)
                       ? " " + qsTr("Dense sections are reduced with their lowest and highest samples retained.") : "")
            }


            AppButton {
                text: qsTr("Refresh saved sessions")
                enabled: !history.loading
                onClicked: history.refresh()
            }
        }
    }
}
