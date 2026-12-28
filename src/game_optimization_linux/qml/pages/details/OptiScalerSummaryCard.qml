pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

SurfaceCard {
    id: card

    signal openRequested()
    property var controller
    property var gameData: ({})
    property var statusData: ({ "loading": true })
    property bool forceRefresh: false
    readonly property string gameId: String(gameData && gameData.id || "")
    readonly property string steamAppId: String(gameData && gameData.steamAppId || "")

    padding: 18

    function configuredLabel() {
        var mode = String(statusData.effectiveFsr4Mode || "")
        if (mode === "force_int8") return qsTr("FSR4 INT8 Experimental")
        if (mode === "normal") return qsTr("FSR 4.1.1")
        if (mode === "disabled") return qsTr("Disabled")
        return qsTr("Automatic")
    }

    readonly property string helixSrWay: String(statusData.helixSrWay || "")
    readonly property bool externalFiles: helixSrWay.length > 0
        || ["unmanaged", "conflict"].indexOf(String(statusData.snapshotState || "")) >= 0

    function stateLabel() {
        if (helixSrWay.length > 0) return "HelixSR"
        var state = String(statusData.snapshotState || "unknown")
        if (state === "unmanaged" || state === "conflict") return qsTr("External files")
        if (state === "unavailable") return qsTr("Game directory unavailable")
        if (state === "installed") return qsTr("Installed")
        if (state === "missing") return qsTr("Installation missing")
        if (state === "parked") return qsTr("Parked by DLSS Enabler")
        if (state === "displaced") return qsTr("Loader replaced by another integration")
        if (state === "inconsistent") return qsTr("Inconsistent installation")
        if (state === "corrupt") return qsTr("Damaged")
        if (state === "partial") return qsTr("Partial")
        if (state === "not_installed") return qsTr("Not installed")
        return qsTr("Unknown")
    }

    function scheduleRefresh(force) {
        forceRefresh = forceRefresh || Boolean(force)
        refreshTimer.restart()
    }

    function loadStatus() {
        if (!controller || !gameId)
            return
        var result = ({})
        if (controller.requestOptiScalerStatus)
            result = controller.requestOptiScalerStatus(gameId, forceRefresh) || ({})
        else if (controller.getOptiScalerStatus)
            result = controller.getOptiScalerStatus(gameId) || ({})
        forceRefresh = false
        if (result.success) {
            statusData = result
            if (result.loading || result.refreshing)
                refreshTimer.restart()
        }
    }

    contentItem: ColumnLayout {
        spacing: 9

        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: qsTr("Upscaling")
                color: App.Theme.text
                font.pixelSize: 18
                font.weight: Font.Bold
            }
            StatusBadge {
                visible: card.helixSrWay.length === 0
                text: card.statusData.loading ? qsTr("Detecting…") : card.stateLabel()
                status: card.helixSrWay.length > 0 || String(card.statusData.snapshotState || "") === "installed" ? "available"
                      : ["corrupt", "partial"].indexOf(String(card.statusData.snapshotState || "")) >= 0 ? "warning"
                      : "neutral"
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: 18
            rowSpacing: 4
            Label { text: qsTr("Installed"); color: App.Theme.textMuted }
            Label {
                Layout.fillWidth: true
                objectName: "upscalingInstalledValue"
                wrapMode: Text.WordWrap
                text: card.helixSrWay === "scaler" ? "HelixSR Scaler"
                      : card.helixSrWay === "fsr" ? qsTr("HelixSR FSR drop-in")
                      : card.externalFiles ? qsTr("Files not managed by GameOpti")
                      : card.statusData.installedVersion ? "OptiScaler " + String(card.statusData.installedVersion)
                      : String(card.statusData.snapshotState || "unknown") === "not_installed"
                        ? qsTr("No") : qsTr("Unknown")
                color: App.Theme.text
            }
            Label { visible: !card.externalFiles; text: qsTr("Installed FSR"); color: App.Theme.textMuted }
            Label { visible: !card.externalFiles; Layout.fillWidth: true; text: String(card.statusData.fidelityFxUpscalerVersion || qsTr("None")); color: App.Theme.text }
            Label { visible: card.statusData.snapshotState === "installed"; text: qsTr("Configured"); color: App.Theme.textMuted }
            Label { Layout.fillWidth: true; visible: card.statusData.snapshotState === "installed"; text: card.configuredLabel(); color: App.Theme.text }
        }

        Label {
            Layout.fillWidth: true
            visible: String(card.statusData.refreshError || card.statusData.operationError || "").length > 0
            text: App.I18n.message(String(card.statusData.refreshError || card.statusData.operationError || ""))
            color: App.Theme.warning
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            AppButton {
                objectName: "openOptiScalerButton"
                text: qsTr("Open upscaling")
                kind: "secondary"
                onClicked: card.openRequested()
            }
        }
    }

    Timer {
        id: refreshTimer
        interval: 35
        repeat: false
        onTriggered: card.loadStatus()
    }

    Connections {
        target: card.controller || null
        ignoreUnknownSignals: true
        function onOptiScalerStatusChanged(changedGameId, result) {
            if (String(changedGameId) === card.gameId && result && result.success)
                card.statusData = result
        }
        function onOptiScalerChanged(appId) {
            if (String(appId) === card.steamAppId)
                card.scheduleRefresh(false)
        }
    }

    onGameIdChanged: scheduleRefresh(false)
    Component.onCompleted: scheduleRefresh(false)
}
