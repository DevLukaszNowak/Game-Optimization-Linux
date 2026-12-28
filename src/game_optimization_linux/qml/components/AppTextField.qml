import QtQuick
import QtQuick.Controls
import ".." as App

TextField {
    id: control

    property string leadingSymbol: ""
    property url leadingIcon: ""

    implicitHeight: App.Theme.controlHeight
    implicitWidth: 220
    leftPadding: leadingSymbol.length > 0 || leadingIcon.toString().length > 0 ? 38 : 13
    rightPadding: 13
    color: App.Theme.text
    placeholderTextColor: App.Theme.textMuted
    selectionColor: App.Theme.accent
    selectedTextColor: App.Theme.textOnAccent
    font.pixelSize: App.Theme.fontBody

    Label {
        visible: control.leadingSymbol.length > 0
        text: control.leadingSymbol
        color: App.Theme.textMuted
        font.pixelSize: 16
        anchors.left: parent.left
        anchors.leftMargin: 13
        anchors.verticalCenter: parent.verticalCenter
    }

    UiIcon {
        visible: control.leadingIcon.toString().length > 0
        source: control.leadingIcon
        width: 18
        height: 18
        sourceSize.width: 18
        sourceSize.height: 18
        anchors.left: parent.left
        anchors.leftMargin: 12
        anchors.verticalCenter: parent.verticalCenter
    }

    background: Rectangle {
        radius: App.Theme.radiusSmall
        color: App.Theme.input
        border.width: control.activeFocus ? 2 : 1
        border.color: control.activeFocus ? App.Theme.accent : App.Theme.border
        Behavior on border.color { ColorAnimation { duration: App.Theme.animationFast } }
    }
}

