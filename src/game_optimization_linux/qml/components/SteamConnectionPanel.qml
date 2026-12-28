pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".." as App

ColumnLayout {
    id: panel
    property var controller: null
    property string gameId: ""
    property var statusData: ({})
    property bool confirmationPending: false
    property string pendingAction: "apply"
    property string accountChoice: ""
    property string confirmedTarget: ""
    readonly property var accounts: statusData.accounts || []
    readonly property bool busy: statusData.busy === true
    readonly property string statusText: busy ? (statusData.operation === "restart"
        ? qsTr("Opening Steam…") : qsTr("Updating Steam Launch Options…"))
        : statusData.operationError ? String(statusData.operationError)
        : statusData.success === true ? (statusData.lastAction === "restore"
            ? qsTr("Previous Steam Launch Options restored") : qsTr("Steam Launch Options applied and verified"))
        : statusData.error ? String(statusData.error)
        : statusData.kind === "checking" ? qsTr("Checking Steam Launch Options…")
        : statusData.kind === "choose_account" ? qsTr("Choose the Steam account before applying Launch Options.")
        : statusData.kind === "other_gameopti" ? qsTr("Steam uses a different GameOpti runner. Apply to switch to this installation.")
        : statusData.kind === "lxb" ? qsTr("Steam is configured to use the GameOpti runner")
        : qsTr("No recognized GameOpti runner in Steam Launch Options")

    function refresh() {
        if (!controller || !controller.steamIntegrationStatus || !gameId) return
        const data = controller.steamIntegrationStatus(gameId) || ({})
        if (JSON.stringify(data) !== JSON.stringify(statusData))
            statusData = data
    }
    function requestApply() {
        accountChoice = ""
        confirmedTarget = accounts.length ? "" : (statusData.selectedAccount || "")
        accountPicker.currentIndex = 0
        pendingAction = "apply"
        confirmationPending = true
    }
    function requestRestore() {
        accountChoice = statusData.selectedAccount || ""
        confirmedTarget = accountChoice
        pendingAction = "restore"
        confirmationPending = true
    }
    function confirmChange() {
        if (!confirmationPending || busy || !controller || !controller.changeSteamIntegration) return
        if (pendingAction === "apply" && accounts.length && !accounts.some(a => a.id === accountChoice)) return
        if (controller.changeSteamIntegration(gameId, pendingAction, true,
                accountChoice || confirmedTarget)) {
            confirmationPending = false
            refresh()
        }
    }
    onGameIdChanged: { confirmationPending = false; accountChoice = ""; statusData = ({}); refresh() }
    Component.onCompleted: refresh()
    PanelRefreshTimer {
        view: panel
        interval: 600
        polling: panel.gameId.length > 0
        onTriggered: panel.refresh()
    }

    Label { Layout.fillWidth: true; text: qsTr("Write the command into Steam"); color: App.Theme.text; font.pixelSize: 18; font.bold: true }
    Label {
        Layout.fillWidth: true
        text: App.I18n.message(panel.statusText)
        color: panel.statusData.operationError || panel.statusData.error ? App.Theme.warning : App.Theme.textSecondary
        wrapMode: Text.WordWrap
    }
    Label {
        Layout.fillWidth: true
        visible: text.length > 0
        text: String(panel.statusData.restartError || "")
        color: App.Theme.warning
        wrapMode: Text.WordWrap
    }
    Label { Layout.fillWidth: true; text: String(panel.statusData.raw || panel.statusData.command || ""); color: App.Theme.textMuted; font.family: "monospace"; wrapMode: Text.WrapAnywhere }
    Label {
        Layout.fillWidth: true
        visible: panel.confirmationPending
        text: qsTr("GameOpti will ask Steam to close, then change only this game's Launch Options with a backup. Your arguments and wrappers stay. Running games or downloads block the change. Steam stays closed afterwards; start it again when ready. Continue?")
        color: App.Theme.warning
        wrapMode: Text.WordWrap
    }
    AppComboBox {
        id: accountPicker
        objectName: "steamConnectionAccount"
        Layout.fillWidth: true
        visible: panel.confirmationPending && panel.pendingAction === "apply" && panel.accounts.length > 0
        model: [qsTr("Choose a Steam account")].concat(panel.accounts.map(function(account) {
            return account.name || qsTr("Steam account %1").arg(account.id)
        }))
        onActivated: function(index) {
            panel.accountChoice = index > 0 ? panel.accounts[index - 1].id : ""
        }
    }
    RowLayout {
        Layout.fillWidth: true
        AppButton {
            objectName: "steamConnectionApply"
            Layout.fillWidth: true
            text: panel.confirmationPending ? qsTr("Confirm") : qsTr("Apply to Steam")
            enabled: !panel.busy && (panel.confirmationPending
                ? (panel.pendingAction !== "apply" || !panel.accounts.length
                    || panel.accounts.some(a => a.id === panel.accountChoice))
                : (panel.statusData.runnerInstalled === true && !panel.statusData.error
                    && panel.statusData.kind !== "checking"))
            onClicked: panel.confirmationPending ? panel.confirmChange() : panel.requestApply()
        }
        AppButton {
            objectName: "steamConnectionRestore"
            Layout.fillWidth: true
            text: panel.confirmationPending ? qsTr("Cancel") : qsTr("Restore")
            enabled: panel.confirmationPending || (!panel.busy && panel.statusData.canRestore === true)
            onClicked: {
                if (panel.confirmationPending) {
                    panel.confirmationPending = false
                    panel.accountChoice = ""
                } else panel.requestRestore()
            }
        }
    }
    AppButton {
        objectName: "steamConnectionRestart"
        text: qsTr("Open Steam")
        visible: panel.statusData.canRestart === true && !panel.confirmationPending
        enabled: !panel.busy
        onClicked: {
            if (panel.controller.changeSteamIntegration(panel.gameId, "restart", true))
                panel.refresh()
        }
    }
}