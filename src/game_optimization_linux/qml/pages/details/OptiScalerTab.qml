pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

Item {
    id: tab
    signal toastRequested(string message, string tone)
    readonly property var scrollFlickable: optiScalerScroll.contentItem
    property var controller
    property var gameData: ({})

    ScrollView {
        id: optiScalerScroll
        anchors.fill: parent
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ColumnLayout {
            width: parent.width
            spacing: 14

            OptiScalerSection {
                objectName: "optiScalerPageContent"
                Layout.fillWidth: true
                controller: tab.controller
                gameData: tab.gameData
            }

            Item { Layout.preferredHeight: 4 }
        }
    }
}
