import QtQuick
import QtQuick.Controls
import ".." as App

CheckBox {
    id: control
    spacing: 8
    padding: 4
    implicitHeight: Math.max(App.Theme.controlHeight, implicitContentHeight + topPadding + bottomPadding)

    indicator: Rectangle {
        implicitWidth: 18
        implicitHeight: 18
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: 4
        color: !control.checked ? App.Theme.input : control.enabled ? App.Theme.primaryButton : App.Theme.borderStrong
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? App.Theme.accent : App.Theme.borderStrong

        UiIcon {
            visible: control.checked
            anchors.centerIn: parent
            width: 14
            height: 14
            sourceSize.width: 14
            sourceSize.height: 14
            source: Qt.resolvedUrl("../../assets/ui-icons/action-apply.svg")
        }
    }

    contentItem: Label {
        text: control.text
        color: control.enabled ? App.Theme.text : App.Theme.textMuted
        font.pixelSize: App.Theme.fontBody
        leftPadding: control.indicator.width + control.spacing
        verticalAlignment: Text.AlignVCenter
        wrapMode: Text.WordWrap
    }
}
