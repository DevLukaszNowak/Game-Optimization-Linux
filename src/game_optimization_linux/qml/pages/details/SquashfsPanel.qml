import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

SurfaceCard {
    id: panel
    objectName: "squashfsPanel"
    property var controller
    property string gameId
    property string gamePath
    property bool enabledForFilesystem: true
    property bool allowCompression: true
    property var status: ({})
    property string pending: ""
    Layout.fillWidth: true
    padding: 18
    visible: enabledForFilesystem && Boolean(status.supported || status.error)

    function refresh() {
        status = controller && gameId && typeof controller.squashfsState === "function"
            ? controller.squashfsState(gameId) : ({})
    }
    function probe(force) {
        refresh()
        if (status.eligible && !status.busy && (force || !status.state)
            && typeof controller.runSquashfs === "function")
            controller.runSquashfs(gameId, "status")
    }
    onGameIdChanged: { pending = ""; status = ({}); Qt.callLater(probe) }
    onGamePathChanged: {
        pending = ""
        status = ({})
        Qt.callLater(probe, true)
    }
    onEnabledForFilesystemChanged: if (!enabledForFilesystem) pending = ""
    onAllowCompressionChanged: if (!allowCompression && pending === "compress") pending = ""
    onControllerChanged: Qt.callLater(probe)
    Connections {
        target: panel.controller || null
        ignoreUnknownSignals: true
        function onSquashfsChanged(key) {
            panel.refresh()
            if (key !== panel.gameId && !panel.status.busy && !panel.status.state)
                panel.probe()
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: qsTr("SquashFS with a writable layer")
            wrapMode: Text.WordWrap
            color: App.Theme.text
            font.bold: true
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: App.Theme.textSecondary
            text: qsTr("Compresses the selected game with Zstandard. The entire steamapps directory uses a writable mount so Steam can update games. Close Steam and all games before changing or remounting the library.")
        }
        Label {
            objectName: "squashfsStatus"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: App.Theme.textSecondary
            text: panel.status.busy ? qsTr("Working. Keep Steam closed.")
                : panel.status.error ? String(panel.status.error)
                : (panel.status.missing || []).length ? qsTr("Install these tools on the host: %1").arg(panel.status.missing.join(", "))
                : panel.status.state === "offline" ? qsTr("Library unavailable. Remount it before opening Steam.")
                : panel.status.state === "mounted" ? qsTr("Library mounted. Compressed game: %1. The original is retained for recovery.").arg(panel.status.target)
                : panel.status.state === "restored" ? qsTr("Regular files restored. Recovery data is retained beside steamapps.")
                : panel.status.state === "recovery" ? qsTr("An incomplete transaction needs inspection. Do not delete the recovery directory.")
                : !panel.allowCompression && panel.status.state === "plain" ? qsTr("The game directory and Steam library must be on the same supported filesystem.")
                : qsTr("Ready")
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            AppButton {
                objectName: "squashfsCompress"
                text: qsTr("Compress game")
                visible: panel.status.state === "plain"
                enabled: panel.allowCompression && !panel.status.busy && panel.status.fuseAccess !== false && !(panel.status.missing || []).length
                onClicked: panel.pending = "compress"
            }
            AppButton {
                objectName: "squashfsRestore"
                text: qsTr("Restore regular files")
                visible: panel.status.state === "mounted" || panel.status.state === "offline"
                enabled: !panel.status.busy && panel.status.fuseAccess !== false && !(panel.status.missing || []).length
                onClicked: panel.pending = "restore"
            }
            AppButton {
                objectName: "squashfsRemount"
                text: qsTr("Remount library")
                visible: panel.status.state === "offline"
                enabled: !panel.status.busy && panel.status.fuseAccess !== false && !(panel.status.missing || []).length
                onClicked: panel.controller.runSquashfs(panel.gameId, "remount")
            }
            AppButton {
                objectName: "squashfsRefresh"
                text: qsTr("Refresh status")
                enabled: !panel.status.busy
                onClicked: panel.controller.runSquashfs(panel.gameId, "status")
            }
        }
        Label {
            visible: panel.pending !== ""
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: App.Theme.text
            text: qsTr("This operation changes the entire Steam library mount. Confirm that Steam and every game are closed.")
        }
        RowLayout {
            visible: panel.pending !== ""
            AppButton {
                objectName: "squashfsConfirm"
                text: qsTr("Confirm")
                enabled: !panel.status.busy
                onClicked: {
                    const action = panel.pending
                    panel.pending = ""
                    if (panel.status.fuseAccess === false || (panel.status.missing || []).length)
                        return
                    if ((action === "compress" && panel.allowCompression && panel.status.state === "plain")
                        || (action === "restore" && ["mounted", "offline"].includes(panel.status.state)))
                        panel.controller.runSquashfs(panel.gameId, action)
                }
            }
            AppButton {
                text: qsTr("Cancel")
                onClicked: panel.pending = ""
            }
        }
    }
}
