pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import ".." as App

Pane {
    id: navigation

    property bool useRail: false
    property bool active: true
    property var titles: []
    property var railTitles: titles
    property int currentIndex: 0

    readonly property int count: currentTitles.length
    readonly property int railWidth: 232
    readonly property int railInset: 4
    readonly property var currentTitles: useRail ? railTitles : titles
    readonly property var requestedWidths: currentTitles.map(title => labelMetrics.advanceWidth(title) + 16)
    readonly property real requestedWidth: requestedWidths.reduce((sum, width) => sum + width, 0)
    readonly property int itemHeight: useRail ? 46 : 34

    padding: useRail ? railInset : 3
    spacing: 3
    visible: active && count > 1
    implicitHeight: visible ? 2 * padding + (useRail ? count * itemHeight + Math.max(0, count - 1) * spacing : itemHeight) : 0

    function sectionWidth(index) {
        if (useRail) return availableWidth
        const space = Math.max(0, availableWidth - spacing * (count - 1))
        const remaining = space - requestedWidth
        return remaining >= 0 ? requestedWidths[index] + remaining / count
                              : requestedWidths[index] * space / requestedWidth
    }

    FontMetrics {
        id: labelMetrics
        font.pixelSize: App.Theme.fontBody
    }

    background: Rectangle {
        radius: App.Theme.radiusSmall
        color: App.Theme.surface
        border.color: App.Theme.border
    }

    contentItem: Item {

        Repeater {
            id: sections
            model: navigation.active ? navigation.currentTitles : []

            delegate: TabButton {
                id: destination
                required property int index
                required property string modelData

                x: navigation.useRail ? 0 : navigation.horizontalOffset(index)
                y: navigation.useRail ? index * (navigation.itemHeight + navigation.spacing) : 0
                width: navigation.sectionWidth(index)
                height: navigation.itemHeight
                focusPolicy: Qt.StrongFocus
                text: modelData
                checked: navigation.currentIndex === index
                leftPadding: navigation.useRail ? 10 : 4
                rightPadding: leftPadding
                padding: 4

                onClicked: navigation.currentIndex = index
                Keys.onUpPressed: if (navigation.useRail) navigation.focusSection(index - 1)
                Keys.onDownPressed: if (navigation.useRail) navigation.focusSection(index + 1)
                Keys.onLeftPressed: if (!navigation.useRail) navigation.focusSection(index - 1)
                Keys.onRightPressed: if (!navigation.useRail) navigation.focusSection(index + 1)

                contentItem: Label {
                    text: destination.text
                    color: destination.checked ? App.Theme.text : App.Theme.textSecondary
                    font.pixelSize: App.Theme.fontBody
                    font.weight: destination.checked && navigation.useRail ? Font.DemiBold : Font.Normal
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: navigation.useRail ? Text.AlignLeft : Text.AlignHCenter
                    wrapMode: navigation.useRail ? Text.WordWrap : Text.NoWrap
                    maximumLineCount: navigation.useRail ? 2 : 1
                    fontSizeMode: navigation.useRail ? Text.FixedSize : Text.HorizontalFit
                    minimumPixelSize: Math.max(10, App.Theme.fontBody - 3)
                    elide: Text.ElideRight
                    ToolTip.visible: destination.hovered && truncated
                    ToolTip.text: text
                }

                background: Rectangle {
                    color: destination.checked || destination.hovered ? App.Theme.surfaceHover : "transparent"
                    radius: App.Theme.radiusSmall
                    Rectangle {
                        visible: destination.checked
                        width: navigation.useRail ? 2 : parent.width - 16
                        height: navigation.useRail ? parent.height - 16 : 2
                        x: navigation.useRail ? 0 : 8
                        y: navigation.useRail ? 8 : parent.height - height
                        color: App.Theme.accent
                    }
                    border.width: destination.visualFocus ? 2 : 0
                    border.color: App.Theme.accent
                }
            }
        }
    }

    function horizontalOffset(index) {
        let offset = index * spacing
        for (let i = 0; i < index; ++i)
            offset += sectionWidth(i)
        return offset
    }

    function focusSection(index) {
        sections.itemAt(Math.max(0, Math.min(count - 1, index))).forceActiveFocus(Qt.TabFocusReason)
    }
}
