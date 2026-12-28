pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

Popup {
    id: dialog
    objectName: "remasterReportDialog"
    required property var report
    readonly property var example: report.example || ({})
    readonly property var rows: [[], report.files, report.textures, report.archives][tabs.currentIndex] || []

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: parent ? Math.min(900, parent.width - 24) : 900
    height: parent ? Math.min(760, parent.height - 24) : 680
    padding: width < 600 ? 12 : 22
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    onAboutToShow: {
        tabs.currentIndex = 0
        search.clear()
        summary.contentItem.contentY = 0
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
        visible: text.length > 0
        wrapMode: Text.Wrap
        color: App.Theme.textSecondary
        font.pixelSize: App.Theme.fontBody
    }

    component Heading: Body {
        color: App.Theme.text
        font.pixelSize: App.Theme.fontBodyLarge
        font.weight: Font.DemiBold
    }

    contentItem: ColumnLayout {
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            Heading {
                text: qsTr("Latest remaster report")
                font.pixelSize: 19
            }
            AppButton {
                objectName: "remasterReportClose"
                text: qsTr("Close")
                compact: true
                onClicked: dialog.close()
            }
        }
        AppTabBar {
            id: tabs
            objectName: "remasterReportTabs"
            Layout.fillWidth: true
            titles: [qsTr("Summary"), qsTr("Files"), qsTr("Textures"), qsTr("Skipped IMG")]
            onCurrentIndexChanged: search.clear()
            Keys.onLeftPressed: selectTab(-1)
            Keys.onRightPressed: selectTab(1)

            function selectTab(step) {
                currentIndex = (currentIndex + step + count) % count
                itemAt(currentIndex).forceActiveFocus(Qt.TabFocusReason)
            }
        }
        ScrollView {
            id: summary
            objectName: "remasterReportSummary"
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: tabs.currentIndex === 0
            clip: true
            contentWidth: availableWidth
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            activeFocusOnTab: true
            Accessible.name: qsTr("Remaster summary")

            ColumnLayout {
                width: summary.availableWidth - 14
                spacing: 10
                Heading {
                    objectName: "remasterReportHeadline"
                    text: dialog.report.headline || ""
                    font.pixelSize: 18
                }
                Body {
                    objectName: "remasterReportExplanation"
                    text: dialog.report.explanation || ""
                }
                Body {
                    objectName: "remasterReportCounts"
                    text: dialog.report.counts || ""
                    color: App.Theme.text
                    font.weight: Font.DemiBold
                }
                Body {
                    objectName: "remasterReportWarning"
                    text: dialog.report.warning || ""
                    color: App.Theme.danger
                }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: sample.implicitHeight + 24
                    visible: Boolean(dialog.example.name)
                    color: App.Theme.surfaceRaised
                    radius: App.Theme.radiusMedium
                    RowLayout {
                        id: sample
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 14
                        Image {
                            objectName: "remasterReportThumbnail"
                            Layout.preferredWidth: Math.min(172, sample.width * 0.32)
                            Layout.preferredHeight: 116
                            visible: Boolean(dialog.example.thumbnail)
                            source: dialog.visible ? dialog.example.thumbnail || "" : ""
                            fillMode: Image.PreserveAspectFit
                            Accessible.name: qsTr("Texture preview %1").arg(dialog.example.name || "")
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 5
                            Body {
                                text: qsTr("Check in game")
                                color: App.Theme.accent
                                font.weight: Font.DemiBold
                            }
                            Heading {
                                objectName: "remasterReportExampleName"
                                text: dialog.example.name || ""
                            }
                            Body { text: dialog.example.dimensions || "" }
                            Body { text: dialog.example.path || "" }
                            Body { text: dialog.example.hint || ""; color: App.Theme.text }
                        }
                    }
                }
                Heading {
                    visible: Boolean(dialog.report.coverage)
                    text: qsTr("What limits remaster coverage")
                }
                Body {
                    objectName: "remasterReportCoverage"
                    text: dialog.report.coverage || ""
                }
                Heading {
                    visible: Boolean(dialog.report.reasons)
                    text: qsTr("Read textures skipped during writing")
                }
                Body {
                    objectName: "remasterReportReasons"
                    text: dialog.report.reasons || ""
                }
                Heading {
                    visible: Boolean(dialog.report.archiveSummary)
                    text: qsTr("IMG archives")
                }
                Body {
                    objectName: "remasterReportArchiveSummary"
                    text: dialog.report.archiveSummary || ""
                }
                Heading {
                    visible: Boolean(dialog.report.resources)
                    text: qsTr("Other skipped resources")
                }
                Body {
                    objectName: "remasterReportResources"
                    text: dialog.report.resources || ""
                }
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: tabs.currentIndex > 0
            spacing: 10
            RowLayout {
                Layout.fillWidth: true
                AppTextField {
                    id: search
                    objectName: "remasterReportSearch"
                    Layout.fillWidth: true
                    placeholderText: qsTr("Filter by name or path")
                    Accessible.name: placeholderText
                }
                Body {
                    Layout.fillWidth: false
                    Layout.minimumWidth: implicitWidth
                    text: qsTr("%1 of %2").arg(list.count).arg(dialog.rows.length)
                }
            }
            ListView {
                id: list
                objectName: "remasterReportList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                activeFocusOnTab: true
                Accessible.name: tabs.titles[tabs.currentIndex] || ""
                ScrollBar.vertical: ScrollBar {}
                model: {
                    const query = search.text.trim().toLowerCase()
                    return query ? dialog.rows.filter(row => row.toLowerCase().includes(query)) : dialog.rows
                }
                onModelChanged: positionViewAtBeginning()
                delegate: Body {
                    id: rowLabel
                    required property string modelData
                    required property int index
                    width: list.width - 14
                    text: modelData
                    color: App.Theme.text
                    padding: 10
                    background: Rectangle {
                        color: list.activeFocus && list.currentIndex === rowLabel.index
                            ? App.Theme.accentSoft : rowLabel.index % 2 ? App.Theme.surface : App.Theme.surfaceRaised
                        radius: App.Theme.radiusSmall
                    }
                }
                Body {
                    width: list.width
                    horizontalAlignment: Text.AlignHCenter
                    visible: list.count === 0
                    text: dialog.rows.length ? qsTr("No results for this filter.") : qsTr("No entries.")
                }
            }
        }
    }
}
