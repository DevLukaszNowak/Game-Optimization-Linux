pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".." as App

Rectangle {
    id: sidebar

    property bool collapsed: false
    property string currentPage: "games"
    property string appName: qsTr("Application")
    property url logoSource: ""
    property int taskCount: 0
    property int updatesPendingCount: 0
    readonly property int logoExtent: collapsed ? 42 : 54
    signal navigateRequested(string page)
    signal collapseRequested()

    implicitWidth: collapsed ? App.Theme.sidebarCollapsed : App.Theme.sidebarExpanded
    color: App.Theme.sidebar
    border.width: 0

    Behavior on implicitWidth {
        NumberAnimation { duration: App.Theme.animationNormal; easing.type: Easing.OutCubic }
    }

    readonly property var destinations: [
        { "page": "games", "label": qsTr("Games"), "icon": App.UiIcons.sidebarGames },
        { "page": "updates", "label": qsTr("Game updates"), "icon": App.UiIcons.sidebarUpdates,
          "count": Math.max(0, sidebar.updatesPendingCount) },
        { "page": "system", "label": qsTr("System"), "icon": App.UiIcons.sidebarSystem },
        { "page": "settings", "label": qsTr("Settings"), "icon": App.UiIcons.sidebarSettings },
        { "page": "help", "label": qsTr("Help"), "icon": App.UiIcons.sidebarHelp }
    ]

    function isSelected(page) {
        if (page === "games")
            return currentPage === "games" || currentPage === "game" || currentPage === "details" || currentPage === "gameDetails"
        return currentPage === page
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 10

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 64

            HoverHandler { id: brandHover }
            ToolTip.visible: brandHover.hovered
            ToolTip.text: sidebar.appName
            ToolTip.delay: 500

            RowLayout {
                anchors.fill: parent
                spacing: 11

                Rectangle {
                    Layout.preferredWidth: sidebar.logoExtent
                    Layout.preferredHeight: sidebar.logoExtent
                    Layout.alignment: Qt.AlignVCenter
                    radius: sidebar.collapsed ? 12 : 15
                    color: "#141414"
                    clip: true

                    Image {
                        objectName: "sidebarLogo"
                        anchors.fill: parent
                        anchors.margins: 2
                        sourceSize.width: 128
                        sourceSize.height: 128
                        source: String(sidebar.logoSource).length
                                ? Qt.resolvedUrl("../../assets/branding/game-optimization-linux-mark.svg") : ""
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        cache: true
                        smooth: true
                        mipmap: true
                    }
                }

                ColumnLayout {
                    visible: !sidebar.collapsed
                    Layout.fillWidth: true
                    spacing: 0

                    Label {
                        text: "GameOpti"
                        color: App.Theme.text
                        font.pixelSize: 16
                        font.weight: Font.Bold
                        Layout.fillWidth: true
                    }

                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6

            Repeater {
                model: sidebar.destinations

                delegate: Button {
                    id: navButton
                    required property var modelData
                    objectName: "sidebarNavigation-" + modelData.page

                    Layout.fillWidth: true
                    Layout.preferredHeight: 46
                    padding: 0
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    Accessible.name: modelData.label
                    ToolTip.visible: sidebar.collapsed && hovered
                    ToolTip.text: modelData.label
                    ToolTip.delay: 450
                    onClicked: sidebar.navigateRequested(modelData.page)

                    contentItem: RowLayout {
                        spacing: 12

                        UiIcon {
                            objectName: "sidebarNavigationIcon-" + navButton.modelData.page
                            Layout.leftMargin: sidebar.collapsed ? 0 : 13
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: 18
                            Layout.preferredHeight: 18
                            source: navButton.modelData.icon
                            sourceSize.width: 18
                            sourceSize.height: 18
                            // Neutral SVG variants follow the theme without shader tinting.
                            opacity: sidebar.isSelected(navButton.modelData.page) || navButton.hovered
                                     ? 1.0 : (App.Theme.dark ? 0.72 : 0.88)
                        }

                        Label {
                            visible: !sidebar.collapsed
                            Layout.fillWidth: true
                            text: navButton.modelData.label
                            color: sidebar.isSelected(navButton.modelData.page) ? App.Theme.text : App.Theme.textSecondary
                            font.pixelSize: App.Theme.fontBody
                            font.weight: sidebar.isSelected(navButton.modelData.page) ? Font.DemiBold : Font.Normal
                            elide: Text.ElideRight
                        }

                        Rectangle {
                            visible: !sidebar.collapsed
                                     && Number(navButton.modelData.count || 0) > 0
                            Layout.preferredWidth: Math.max(22, pendingCountLabel.implicitWidth + 10)
                            Layout.preferredHeight: 22
                            Layout.rightMargin: sidebar.collapsed ? 5 : 9
                            radius: 11
                            color: App.Theme.warningSoft

                            Label {
                                id: pendingCountLabel
                                anchors.centerIn: parent
                                text: String(Math.min(99, Number(navButton.modelData.count || 0)))
                                color: App.Theme.warning
                                font.pixelSize: 10
                                font.weight: Font.Bold
                            }
                        }
                    }

                    background: Rectangle {
                        radius: App.Theme.radiusMedium
                        color: sidebar.isSelected(navButton.modelData.page) || navButton.hovered
                               ? App.Theme.surfaceHover : "transparent"
                        border.width: navButton.visualFocus ? 2 : 0
                        border.color: App.Theme.accent
                        Behavior on color { ColorAnimation { duration: App.Theme.animationFast } }
                        Rectangle {
                            visible: sidebar.isSelected(navButton.modelData.page)
                            anchors.verticalCenter: parent.verticalCenter
                            width: 3
                            height: parent.height - 18
                            radius: 2
                            color: App.Theme.accent
                        }
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }

        AppButton {
            Layout.fillWidth: true
            kind: "ghost"
            iconSource: App.UiIcons.sidebarTasks
            text: (sidebar.collapsed ? "" : qsTr("Task queue")) + (sidebar.taskCount ? " (" + sidebar.taskCount + ")" : "")
            toolTip: qsTr("Task queue")
            Accessible.name: qsTr("Task queue")
            onClicked: sidebar.navigateRequested("tasks")
        }

        Button {
            id: collapseButton
            Layout.fillWidth: true
            Layout.preferredHeight: 42
            padding: 0
            focusPolicy: Qt.StrongFocus
            Accessible.name: sidebar.collapsed ? qsTr("Expand sidebar") : qsTr("Collapse sidebar")
            ToolTip.visible: hovered
            ToolTip.text: Accessible.name
            ToolTip.delay: 500
            onClicked: sidebar.collapseRequested()

            contentItem: RowLayout {
                spacing: 12

                UiIcon {
                    Layout.leftMargin: sidebar.collapsed ? 15 : 13
                    Layout.preferredWidth: 20
                    Layout.preferredHeight: 20
                    source: sidebar.collapsed ? App.UiIcons.navForward : App.UiIcons.navBack
                    sourceSize.width: 20
                    sourceSize.height: 20
                }

                Label {
                    visible: !sidebar.collapsed
                    Layout.fillWidth: true
                    text: qsTr("Collapse sidebar")
                    color: App.Theme.textSecondary
                    font.pixelSize: App.Theme.fontCaption
                }
            }

            background: Rectangle {
                radius: App.Theme.radiusSmall
                color: collapseButton.hovered ? App.Theme.surfaceHover : "transparent"
                border.width: collapseButton.visualFocus ? 2 : 0
                border.color: App.Theme.accent
            }
        }
    }

    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: App.Theme.border
    }
}
