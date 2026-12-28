import QtQuick
import QtQuick.Controls
import ".." as App

Control {
    id: control

    property string status: text
    property string text: qsTr("Unknown")
    readonly property string themeStatus: status.toLowerCase() === "danger" ? "error" : status
    readonly property color toneColor: App.Theme.statusColor(themeStatus)
    readonly property bool highlighted: toneColor === App.Theme.warning || toneColor === App.Theme.danger

    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: 26
    leftPadding: 9
    rightPadding: 9

    contentItem: Label {
        text: App.I18n.status(control.text)
        color: App.Theme.textSecondary
        font.pixelSize: App.Theme.fontCaption
        font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }

    background: Rectangle {
        radius: App.Theme.radiusSmall
        color: control.highlighted ? App.Theme.statusSurface(control.themeStatus) : "transparent"
        border.width: 1
        border.color: control.highlighted ? control.toneColor : App.Theme.border
    }
}
