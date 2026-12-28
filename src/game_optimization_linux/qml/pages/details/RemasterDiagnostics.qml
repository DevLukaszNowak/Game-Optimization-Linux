pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

Popup {
    id: dialog
    objectName: "imgDiagnosticsDialog"
    required property var diagnostics
    readonly property var example: diagnostics.example || ({})
    readonly property bool hasPreview: Boolean(example.before && example.after)

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? Math.min(910, parent.width - 24) : 910
    height: parent ? Math.min(740, parent.height - 24) : 680
    padding: width < 600 ? 12 : 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    onAboutToShow: {
        tabs.currentIndex = 0
        summary.contentItem.contentY = 0
        details.contentItem.contentY = 0
        copied.stop()
    }
    onOpened: tabs.itemAt(0).forceActiveFocus(Qt.TabFocusReason)

    Overlay.modal: Rectangle { color: App.Theme.modalScrim }
    background: Rectangle {
        color: App.Theme.surface
        radius: App.Theme.radiusLarge
        border.color: App.Theme.borderStrong
    }

    component Body: Label {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: App.Theme.textSecondary
        font.pixelSize: App.Theme.fontBody
    }

    Timer { id: copied; interval: 2200 }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Body {
                text: qsTr("IMG diagnostics")
                color: App.Theme.text
                font.pixelSize: 19
                font.weight: Font.DemiBold
            }
            AppButton {
                objectName: "imgDiagnosticsClose"
                compact: true
                text: qsTr("Close")
                onClicked: dialog.close()
            }
        }
        AppTabBar {
            id: tabs
            objectName: "imgDiagnosticsTabs"
            Layout.fillWidth: true
            titles: [qsTr("Summary"), qsTr("Full report")]
            Keys.onLeftPressed: selectOther()
            Keys.onRightPressed: selectOther()
            function selectOther() {
                currentIndex = 1 - currentIndex
                itemAt(currentIndex).forceActiveFocus(Qt.TabFocusReason)
            }
        }
        ScrollView {
            id: summary
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: tabs.currentIndex === 0
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            clip: true
            activeFocusOnTab: true
            Accessible.name: qsTr("IMG diagnostics summary")

            ColumnLayout {
                width: summary.availableWidth - 14
                spacing: 10
                Body {
                    objectName: "imgDiagnosticsSummary"
                    text: dialog.diagnostics.summary || ""
                    font.pixelSize: App.Theme.fontBodyLarge
                    color: App.Theme.text
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: dialog.hasPreview
                    spacing: 6
                    Body {
                        objectName: "imgDiagnosticsExampleName"
                        text: [dialog.example.name, dialog.example.dimensions].filter(Boolean).join(" · ")
                        font.pixelSize: App.Theme.fontBodyLarge
                        font.weight: Font.DemiBold
                        color: App.Theme.accent
                    }
                    Body { text: dialog.example.path || "" }
                    Body { text: dialog.example.hint || ""; color: App.Theme.text }
                    GridLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: 6
                        columns: width < 500 ? 1 : 2
                        columnSpacing: 10
                        rowSpacing: 10
                        Repeater {
                            model: 2
                            Rectangle {
                                id: tile
                                required property int index
                                readonly property string side: index === 0 ? qsTr("Before") : qsTr("After")
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.preferredHeight: Math.min(290, dialog.height * 0.4)
                                color: App.Theme.surfaceRaised
                                radius: App.Theme.radiusMedium
                                StatusBadge {
                                    id: badge
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.margins: 10
                                    text: tile.side
                                    status: tile.index === 0 ? "not checked" : "available"
                                }
                                Image {
                                    objectName: tile.index === 0 ? "imgDiagnosticsBefore" : "imgDiagnosticsAfter"
                                    anchors.top: badge.bottom
                                    anchors.bottom: parent.bottom
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.margins: 10
                                    fillMode: Image.PreserveAspectFit
                                    source: dialog.visible && dialog.hasPreview
                                            ? (tile.index === 0 ? dialog.example.before : dialog.example.after) : ""
                                    Accessible.name: qsTr("%1 · %2").arg(tile.side).arg(dialog.example.name || "")
                                }
                            }
                        }
                    }
                }
            }
        }
        ScrollView {
            id: details
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: tabs.currentIndex === 1
            contentWidth: availableWidth
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            TextArea {
                id: report
                objectName: "imgDiagnosticsText"
                text: dialog.diagnostics.text || ""
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
                readOnly: true
                selectByMouse: true
                activeFocusOnTab: true
                Accessible.name: qsTr("Full IMG diagnostics report")
                color: App.Theme.text
                selectionColor: App.Theme.accent
                selectedTextColor: App.Theme.textOnAccent
                font.pixelSize: App.Theme.fontBody
                padding: 10
                rightPadding: 20
                background: Rectangle {
                    color: App.Theme.surfaceRaised
                    radius: App.Theme.radiusMedium
                    border.color: report.activeFocus ? App.Theme.accent : App.Theme.border
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Body {
                text: copied.running ? qsTr("Report copied.") : qsTr("The full report text will be copied to the clipboard.")
                color: copied.running ? App.Theme.accent : App.Theme.textSecondary
            }
            AppButton {
                objectName: "copyImgReport"
                kind: "primary"
                text: qsTr("Copy report")
                enabled: report.length > 0
                onClicked: {
                    const position = report.cursorPosition
                    report.selectAll()
                    report.copy()
                    report.deselect()
                    report.cursorPosition = position
                    copied.restart()
                }
            }
        }
    }
}
