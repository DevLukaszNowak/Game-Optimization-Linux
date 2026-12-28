import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

Popup {
    id: dialog
    objectName: "remasterComparisonDialog"
    required property url beforeSource
    required property url afterSource
    required property rect region
    required property real aspectRatio
    required property string beforeDimensions
    required property string afterDimensions
    property bool fullTexture: false
    readonly property bool hasCrop: region.width < 1 || region.height < 1
    readonly property rect activeRegion: fullTexture ? Qt.rect(0, 0, 1, 1) : region
    readonly property real activeAspectRatio: fullTexture ? aspectRatio * region.height / region.width : aspectRatio

    function fitFrame() {
        zoomSlider.value = 1
        viewport.panX = 0
        viewport.panY = 0
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? Math.min(1080, parent.width - 24) : 900
    height: parent ? Math.min(760, parent.height - 24) : 650
    padding: 18
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    onAboutToShow: {
        fullTexture = false
        dividerSlider.value = 50
        fitFrame()
    }
    onOpened: dividerSlider.forceActiveFocus(Qt.TabFocusReason)

    Overlay.modal: Rectangle { color: App.Theme.modalScrim }

    background: Rectangle {
        color: App.Theme.surface
        radius: App.Theme.radiusLarge
        border.color: App.Theme.borderStrong
    }

    contentItem: ColumnLayout {
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            Label {
                Layout.fillWidth: true
                text: qsTr("Texture comparison")
                color: App.Theme.text
                font.pixelSize: 19
                font.weight: Font.Bold
                wrapMode: Text.WordWrap
            }
            AppButton {
                objectName: "remasterToggleRegion"
                text: dialog.fullTexture ? qsTr("Show crop") : qsTr("Full texture")
                visible: dialog.hasCrop
                compact: true
                onClicked: {
                    dialog.fullTexture = !dialog.fullTexture
                    dialog.fitFrame()
                }
            }
            AppButton {
                text: qsTr("Close")
                compact: true
                onClicked: dialog.close()
            }
        }

        Rectangle {
            id: viewport
            objectName: "remasterComparisonViewport"
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: App.Theme.surfaceRaised
            radius: App.Theme.radiusMedium
            clip: true
            activeFocusOnTab: true
            Accessible.role: Accessible.Pane
            Accessible.name: qsTr("Shared texture view")
            Accessible.description: qsTr("After zooming, move the view with the arrow keys.")

            property real panX: 0
            property real panY: 0
            readonly property real imageWidth: Math.min(width, height * dialog.activeAspectRatio) * zoomSlider.value
            readonly property real imageHeight: imageWidth / dialog.activeAspectRatio
            readonly property real panLimitX: Math.max(0, (imageWidth - width) / 2)
            readonly property real panLimitY: Math.max(0, (imageHeight - height) / 2)
            readonly property real imageX: (width - imageWidth) / 2 + panX
            readonly property real imageY: (height - imageHeight) / 2 + panY
            readonly property real dividerX: width * dividerSlider.value / 100

            function boundPan(x, y) {
                panX = Math.max(-panLimitX, Math.min(panLimitX, x))
                panY = Math.max(-panLimitY, Math.min(panLimitY, y))
            }

            onPanLimitXChanged: boundPan(panX, panY)
            onPanLimitYChanged: boundPan(panX, panY)
            Keys.onLeftPressed: boundPan(panX + 30, panY)
            Keys.onRightPressed: boundPan(panX - 30, panY)
            Keys.onUpPressed: boundPan(panX, panY + 30)
            Keys.onDownPressed: boundPan(panX, panY - 30)

            Repeater {
                model: [dialog.beforeSource, dialog.afterSource]

                Item {
                    id: mask
                    required property int index
                    required property url modelData
                    x: index === 0 ? 0 : viewport.dividerX
                    width: index === 0 ? viewport.dividerX : viewport.width - viewport.dividerX
                    height: viewport.height
                    clip: true

                    TextureRegionImage {
                        x: viewport.imageX - mask.x
                        y: viewport.imageY
                        width: viewport.imageWidth
                        height: viewport.imageHeight
                        source: mask.modelData
                        region: dialog.activeRegion
                        aspectRatio: dialog.activeAspectRatio
                    }
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: pressed ? Qt.ClosedHandCursor
                                     : zoomSlider.value > 1 ? Qt.OpenHandCursor : Qt.ArrowCursor

                property point startPointer
                property point startPan
                onPressed: function(event) {
                    viewport.forceActiveFocus(Qt.MouseFocusReason)
                    startPointer = Qt.point(event.x, event.y)
                    startPan = Qt.point(viewport.panX, viewport.panY)
                }
                onPositionChanged: function(event) {
                    if (pressed)
                        viewport.boundPan(startPan.x + event.x - startPointer.x,
                                          startPan.y + event.y - startPointer.y)
                }
                onWheel: function(event) {
                    const steps = event.angleDelta.y / 120
                    zoomSlider.value = Math.max(1, Math.min(8, zoomSlider.value * Math.pow(1.2, steps)))
                }
            }

            Rectangle {
                x: viewport.dividerX - width / 2
                width: 2
                height: parent.height
                color: App.Theme.accent
            }

            Rectangle {
                x: Math.max(0, Math.min(viewport.width - width, viewport.dividerX - width / 2))
                anchors.verticalCenter: parent.verticalCenter
                width: 34
                height: 34
                radius: 17
                color: App.Theme.accent

                Label {
                    anchors.centerIn: parent
                    text: "⇆"
                    color: App.Theme.textOnAccent
                    font.pixelSize: 19
                }

                MouseArea {
                    objectName: "remasterDividerHandle"
                    anchors.fill: parent
                    cursorShape: Qt.SizeHorCursor
                    onPressed: dividerSlider.forceActiveFocus(Qt.MouseFocusReason)
                    onPositionChanged: function(event) {
                        if (pressed) {
                            const local = mapToItem(viewport, event.x, event.y)
                            dividerSlider.value = Math.max(0, Math.min(100, 100 * local.x / viewport.width))
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: qsTr("Before · %1").arg(dialog.beforeDimensions)
                color: App.Theme.textSecondary
            }
            AppSlider {
                id: dividerSlider
                objectName: "remasterDividerSlider"
                Layout.fillWidth: true
                from: 0
                to: 100
                stepSize: 1
                value: 50
                Accessible.name: qsTr("Before and After slider position")
                Rectangle {
                    anchors.fill: parent
                    visible: dividerSlider.visualFocus
                    color: "transparent"
                    border.color: App.Theme.accent
                    radius: App.Theme.radiusSmall
                }
            }
            Label {
                text: qsTr("After · %1").arg(dialog.afterDimensions)
                color: App.Theme.textSecondary
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Label {
                text: qsTr("Zoom · %1×").arg(zoomSlider.value.toLocaleString(Qt.locale(), "f", 1))
                color: App.Theme.textSecondary
            }
            AppSlider {
                id: zoomSlider
                objectName: "remasterZoomSlider"
                Layout.fillWidth: true
                from: 1
                to: 8
                stepSize: 0.1
                value: 1
                Accessible.name: qsTr("Shared zoom")
                Rectangle {
                    anchors.fill: parent
                    visible: zoomSlider.visualFocus
                    color: "transparent"
                    border.color: App.Theme.accent
                    radius: App.Theme.radiusSmall
                }
            }
            AppButton {
                text: qsTr("Fit")
                compact: true
                enabled: zoomSlider.value !== 1
                onClicked: dialog.fitFrame()
            }
        }
    }
}
