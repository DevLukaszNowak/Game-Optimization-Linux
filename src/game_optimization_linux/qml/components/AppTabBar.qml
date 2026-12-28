pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import ".." as App

TabBar {
    id: bar

    property var titles: []
    property var tabEnabled: []
    property var disabledReasons: []
    readonly property var preferredWidths: titles.map(title => labelMetrics.advanceWidth(title) + 16)
    readonly property real preferredWidth: preferredWidths.reduce((sum, width) => sum + width, 0)

    implicitWidth: 0
    implicitHeight: 40
    padding: 3
    horizontalPadding: padding
    verticalPadding: padding
    leftInset: 0
    rightInset: 0
    topInset: 0
    bottomInset: 0
    spacing: 3

    function tabWidth(index) {
        const usableWidth = Math.max(0, availableWidth - spacing * (titles.length - 1))
        const remainingWidth = usableWidth - preferredWidth
        return remainingWidth >= 0
            ? preferredWidths[index] + remainingWidth / titles.length
            : preferredWidths[index] * usableWidth / preferredWidth
    }

    // Present the managed tab items instead of relying on their default visual parent.
    contentItem: ListView {
        model: bar.contentModel
        currentIndex: bar.currentIndex
        orientation: ListView.Horizontal
        spacing: bar.spacing
        interactive: false
    }

    FontMetrics {
        id: labelMetrics
        font.family: bar.font.family
        font.pixelSize: App.Theme.fontBody
    }

    background: Rectangle {
        radius: App.Theme.radiusSmall
        color: App.Theme.surface
        border.color: App.Theme.border
    }

    Repeater {
        model: bar.titles.length

        TabButton {
            id: button
            required property int index
            readonly property string disabledReason: enabled ? "" : (bar.disabledReasons[index] || "")

            width: bar.tabWidth(index)
            height: bar.availableHeight
            anchors.verticalCenter: parent.verticalCenter
            padding: 4
            text: bar.titles[index]
            enabled: bar.tabEnabled[index] !== false
            focusPolicy: Qt.StrongFocus
            Accessible.description: disabledReason
            ToolTip.visible: disabledReason.length > 0 && disabledHover.hovered
            ToolTip.text: disabledReason

            HoverHandler { id: disabledHover }

            contentItem: Label {
                text: button.text
                color: button.checked ? App.Theme.text : App.Theme.textSecondary
                font.family: labelMetrics.font.family
                font.pixelSize: labelMetrics.font.pixelSize
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: Math.max(10, App.Theme.fontBody - 3)
                elide: Text.ElideRight
                ToolTip.visible: button.hovered && truncated
                ToolTip.text: text
            }

            background: Rectangle {
                radius: App.Theme.radiusSmall
                color: button.checked || button.hovered ? App.Theme.surfaceHover : "transparent"
                Rectangle {
                    visible: button.checked
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: parent.width - 16
                    height: 2
                    color: App.Theme.accent
                }
                border.width: button.visualFocus ? 2 : 0
                border.color: App.Theme.accent
            }
        }
    }
}
