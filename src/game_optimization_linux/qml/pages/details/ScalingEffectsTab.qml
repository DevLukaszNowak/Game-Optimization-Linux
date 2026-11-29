pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import "../../components"

Item {
    id: tab
    property var controller
    property var gameData: ({})
    property var frameGenerationDraft: ({})
    signal toastRequested(string message, string tone)
    // All loaded panels expose this contract; Loader types its item as QObject.
    // qmllint disable missing-property
    readonly property var scrollFlickable: content.item ? content.item.scrollFlickable : null
    // qmllint enable missing-property

    ColumnLayout {
        anchors.fill: parent
        spacing: 12

        AppTabBar {
            id: methods
            objectName: "scalingMethodsBar"
            Layout.fillWidth: true
            titles: ["OptiScaler / FSR", "HelixSR", "DLSS Enabler", qsTr("Frame generation"), qsTr("Post-processing")]
        }

        Loader {
            id: content
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: [optiScaler, helixSr, dlssEnabler, frameGeneration, postProcessing][methods.currentIndex] || optiScaler
        }
    }

    Component {
        id: helixSr
        HelixSrPanel {
            controller: tab.controller
            gameData: tab.gameData
        }
    }

    Component {
        id: dlssEnabler
        DlssEnablerPanel {
            controller: tab.controller
            gameData: tab.gameData
        }
    }

    Component {
        id: optiScaler
        OptiScalerTab {
            controller: tab.controller
            gameData: tab.gameData
            onToastRequested: function(message, tone) { tab.toastRequested(message, tone) }
        }
    }

    Component {
        id: postProcessing
        PostProcessingPanel {
            controller: tab.controller
            gameData: tab.gameData
        }
    }

    Component {
        id: frameGeneration
        FrameGenerationPanel {
            controller: tab.controller
            gameData: tab.gameData
            retainedDraft: tab.frameGenerationDraft
            onDraftChanged: function(draft) { tab.frameGenerationDraft = draft }
            onOptiScalerRequested: methods.currentIndex = 0
        }
    }
}
