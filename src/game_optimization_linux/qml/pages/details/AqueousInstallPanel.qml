pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

ColumnLayout {
    id: panel
    objectName: "aqueousInstallPanel"
    spacing: 8
    property var controller
    property bool open: false
    property bool installed: false
    property var status: ({})
    readonly property var plan: status.plan || ({})
    readonly property string method: String(plan.method || "")
    readonly property bool running: status.state === "running"
    readonly property bool offered: method === "pacman-repo" || method === "source"
    signal changed()
    Component.onCompleted: {
        if (controller && controller.checkAqueousInstall) controller.checkAqueousInstall()
        poll()
        if (running) open = true
    }

    function poll() {
        if (!controller || !controller.aqueousInstallStatus) return
        var previous = String(status.state || "")
        status = controller.aqueousInstallStatus() || ({})
        if (previous === "running" && status.state === "complete") changed()
    }
    function begin() {
        open = true
        if (controller && controller.checkAqueousInstall) controller.checkAqueousInstall()
        poll()
    }
    function phaseText(phase) {
        switch (String(phase || "")) {
        case "plan": return qsTr("Checking the system")
        case "system": return qsTr("Installing from the Seafoam Labs repository")
        case "dependencies": return qsTr("Installing build packages")
        case "zig": return qsTr("Downloading Zig")
        case "wayland-protocols": return qsTr("Building wayland-protocols")
        case "source": return qsTr("Downloading the Aqueous source")
        case "wlroots": return qsTr("Building wlroots")
        case "compositor": return qsTr("Building Aqueous")
        case "install": return qsTr("Installing")
        case "verify": return qsTr("Checking that Aqueous starts")
        default: return String(phase || "")
        }
    }
    function list(items) { return (items || []).map(function(item) { return "• " + item }).join("\n") }

    Timer { interval: 500; repeat: true; running: panel.running || Boolean(panel.status.planning)
        onTriggered: panel.poll() }

    RowLayout {
        Layout.fillWidth: true
        visible: Boolean(panel.plan.availableVersion) && !panel.status.planning
        Label {
            objectName: "aqueousVersions"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: App.Theme.text
            text: qsTr("Active: %1 → Available: %2").arg(panel.plan.version || "—").arg(panel.plan.availableVersion || "—")
        }
        AppButton {
            objectName: "aqueousUpdateButton"
            text: qsTr("Update")
            kind: "primary"
            visible: Boolean(panel.plan.canUpdate)
            enabled: !panel.running && !panel.status.planning
            onClicked: {
                panel.open = true
                panel.controller.startAqueousInstall({consent: true, method: "update"})
                panel.poll()
            }
        }
        Label {
            objectName: "aqueousCurrent"
            color: App.Theme.textSecondary
            visible: panel.plan.current === true && !panel.running && panel.status.state !== "failed"
            text: qsTr("Up to date")
        }
    }
    Label {
        Layout.fillWidth: true
        wrapMode: Text.WrapAnywhere
        color: App.Theme.danger
        visible: Boolean(panel.plan.probeError) && !panel.running
        text: String(panel.plan.probeError || "")
    }

    AppButton { objectName: "aqueousInstallButton"; text: panel.installed ? qsTr("Manage Aqueous…") : qsTr("Install Aqueous…")
        visible: !panel.open && !panel.running
        onClicked: panel.begin() }
    Label { Layout.fillWidth: true; color: App.Theme.textSecondary; wrapMode: Text.WordWrap
        visible: panel.open && Boolean(panel.status.planning)
        text: qsTr("Checking how Aqueous can be installed on this system…") }
    Label { objectName: "aqueousInstallError"; Layout.fillWidth: true; color: App.Theme.danger; wrapMode: Text.WordWrap
        visible: panel.open && !panel.status.planning && Boolean(panel.status.planError)
        text: String(panel.status.planError || "") }
    Label { objectName: "aqueousInstallReason"; Layout.fillWidth: true; wrapMode: Text.WordWrap
        visible: panel.open && !panel.status.planning && !panel.running && panel.method.length > 0
        color: panel.method === "unsupported" ? App.Theme.warning : App.Theme.textSecondary
        text: String(panel.plan.reason || "") }
    TextArea { Layout.fillWidth: true; readOnly: true; selectByMouse: true; wrapMode: Text.WrapAnywhere; background: null
        color: App.Theme.textSecondary
        visible: panel.open && panel.method === "unsupported" && Boolean(panel.plan.link)
        text: String(panel.plan.link || "") }
    AppButton { objectName: "aqueousRemoveButton"; text: qsTr("Remove the GameOpti build of Aqueous")
        visible: panel.open && !panel.running && !panel.status.planning && panel.method === "installed" && Boolean(panel.plan.removable)
        onClicked: { if (panel.controller.removeAqueous()) { panel.poll(); panel.changed() } } }
    ColumnLayout { objectName: "aqueousInstallConsent"; Layout.fillWidth: true; spacing: 8
        visible: panel.open && panel.offered && !panel.plan.canUpdate && !panel.running && !panel.status.planning
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.textSecondary
            text: qsTr("Steps:") + "\n" + panel.list(panel.plan.steps) }
        Label { objectName: "aqueousInstallChanges"; Layout.fillWidth: true; wrapMode: Text.WordWrap; color: App.Theme.text
            text: qsTr("Changes to your system:") + "\n" + panel.list(panel.plan.changes) }
        TextArea { Layout.fillWidth: true; readOnly: true; selectByMouse: true; wrapMode: Text.Wrap; background: null
            color: App.Theme.textMuted; font.pixelSize: App.Theme.fontCaption
            visible: (panel.plan.packages || []).length > 0
            text: qsTr("Packages: %1").arg((panel.plan.packages || []).join(" ")) }
        CheckBox { id: consentCheck; objectName: "aqueousInstallConsentCheck"; Layout.fillWidth: true
            text: qsTr("I reviewed these changes and want to install Aqueous") }
        RowLayout { spacing: 8
            AppButton { objectName: "aqueousInstallConfirm"; kind: "primary"; text: qsTr("Install (Polkit)")
                enabled: consentCheck.checked
                onClicked: { if (panel.controller.startAqueousInstall({consent: true, method: panel.method})) panel.poll() } }
            AppButton { text: qsTr("Close"); onClicked: { consentCheck.checked = false; panel.open = false } }
        }
    }
    ColumnLayout { objectName: "aqueousInstallProgress"; Layout.fillWidth: true; spacing: 6
        visible: panel.running || ((panel.status.state === "failed" || panel.status.state === "cancelled" || panel.status.state === "complete") && panel.open)
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap
            color: panel.status.state === "failed" ? App.Theme.danger : App.Theme.text
            text: panel.running ? panel.phaseText(panel.status.phase)
                : panel.status.state === "complete" ? qsTr("Aqueous is installed.")
                : panel.status.state === "cancelled" ? qsTr("Installation cancelled.")
                : qsTr("Installation failed: %1").arg(String(panel.status.error || "")) }
        ProgressBar { Layout.fillWidth: true; indeterminate: true; visible: panel.running }
        TextArea { Layout.fillWidth: true; readOnly: true; selectByMouse: true; wrapMode: Text.WrapAnywhere; background: null
            color: App.Theme.textMuted; font.pixelSize: App.Theme.fontCaption
            visible: text.length > 0
            text: String(panel.status.logTail || "") }
        Label { Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; color: App.Theme.textMuted
            visible: panel.status.state === "failed" && Boolean(panel.status.logPath)
            text: qsTr("Full log: %1").arg(String(panel.status.logPath || "")) }
        AppButton { text: qsTr("Cancel installation"); visible: panel.running
            onClicked: panel.controller.cancelAqueousInstall() }
    }
}
