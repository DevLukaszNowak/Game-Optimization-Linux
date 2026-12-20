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
    readonly property var versions: plan.versions || []
    readonly property var pacmanHttp404Files: status.pacmanHttp404Files || []
    readonly property bool packageDownloadFailed: status.state === "failed" && pacmanHttp404Files.length > 0
    signal changed()
    Component.onCompleted: {
        if (controller && controller.checkAqueousInstall) controller.checkAqueousInstall()
        poll()
        if (running || packageDownloadFailed) open = true
    }

    function poll() {
        if (!controller || !controller.aqueousInstallStatus) return
        var previous = status
        status = controller.aqueousInstallStatus() || ({})
        if ((previous.state === "running" && status.state === "complete") ||
                (previous.plan || ({})).selectedId !== plan.selectedId) changed()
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
        visible: panel.versions.length > 0
        Label {
            objectName: "aqueousVersions"
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            color: App.Theme.text
            text: qsTr("Aqueous version")
        }
        AppComboBox {
            objectName: "aqueousVersionSelector"
            Accessible.name: qsTr("Aqueous version")
            Layout.preferredWidth: 260
            Layout.maximumWidth: panel.width * 0.6
            enabled: panel.versions.length > 1 && !panel.running && !panel.status.planning
            model: panel.versions.map(function(item) {
                var label = item.variant === "patch GameOpti"
                            ? qsTr("%1 + patch GameOpti").arg(item.version)
                            : String(item.version || qsTr("Unknown"))
                return item.available ? label : qsTr("%1 (unavailable)").arg(label)
            })
            currentIndex: panel.versions.findIndex(function(item) { return item.id === panel.plan.selectedId })
            onActivated: function(index) {
                var item = panel.versions[index]
                if (item && item.available && panel.controller.selectAqueousVersion(String(item.id))) panel.poll()
                currentIndex = Qt.binding(function() {
                    return panel.versions.findIndex(function(entry) { return entry.id === panel.plan.selectedId })
                })
            }
        }
    }
    AppButton {
        objectName: "aqueousUpdateButton"
        text: qsTr("Install %1 + patch GameOpti").arg(panel.plan.availableVersion || "")
        kind: "primary"
        visible: Boolean(panel.plan.canUpdate) && !panel.open
        enabled: !panel.running && !panel.status.planning
        onClicked: panel.begin()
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
        visible: !panel.status.planning && Boolean(panel.status.planError)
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
    Label {
        objectName: "aqueousPackageDownloadError"
        Layout.fillWidth: true
        visible: panel.open && panel.packageDownloadFailed
        wrapMode: Text.Wrap
        color: App.Theme.danger
        textFormat: Text.PlainText
        text: qsTr("Pacman could not download %1 (HTTP 404).").arg(panel.pacmanHttp404Files.join(", "))
    }
    Label {
        objectName: "aqueousPackageDownloadHelp"
        Layout.fillWidth: true
        visible: panel.open && panel.packageDownloadFailed
        wrapMode: Text.WordWrap
        color: App.Theme.text
        text: qsTr("Manually synchronize the package databases and fully update your Arch-based system, then retry.")
    }
    ColumnLayout { objectName: "aqueousInstallConsent"; Layout.fillWidth: true; spacing: 8
        visible: panel.open && panel.offered && !panel.running && !panel.status.planning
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
            AppButton { objectName: "aqueousInstallConfirm"; kind: "primary"
                text: {
                    var withPolkit = (panel.plan.packages || []).length > 0
                    if (panel.packageDownloadFailed)
                        return withPolkit ? qsTr("Retry installation (Polkit)") : qsTr("Retry installation")
                    return withPolkit ? qsTr("Install (Polkit)") : qsTr("Install")
                }
                enabled: consentCheck.checked
                onClicked: {
                    if (panel.controller.startAqueousInstall({consent: true, method: panel.plan.canUpdate ? "update" : panel.method})) {
                        consentCheck.checked = false
                        panel.poll()
                    }
                }
            }
            AppButton { text: qsTr("Close"); onClicked: { consentCheck.checked = false; panel.open = false } }
        }
    }
    ColumnLayout { objectName: "aqueousInstallProgress"; Layout.fillWidth: true; spacing: 6
        visible: panel.running || ((panel.status.state === "failed" || panel.status.state === "cancelled" || panel.status.state === "complete") && panel.open)
        Label { Layout.fillWidth: true; wrapMode: Text.WordWrap
            visible: !panel.packageDownloadFailed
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
