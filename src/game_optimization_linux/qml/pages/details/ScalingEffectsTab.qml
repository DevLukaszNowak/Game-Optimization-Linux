pragma ComponentBehavior: Bound

import QtQuick
import "../../components"

Item {
    id: tab
    property var controller
    property var gameData: ({})
    property bool workspaceLayout: false
    readonly property bool useSectionRail: workspaceLayout && visible && width >= 820
    property var frameGenerationDraft: ({})
    signal toastRequested(string message, string tone)
    // All loaded panels expose this contract; Loader types its item as QObject.
    // qmllint disable missing-property
    readonly property var scrollFlickable: content.item ? content.item.scrollFlickable : null
    // qmllint enable missing-property

    SectionNavigation {
        id: methods
        anchors.top: parent.top
        anchors.left: parent.left
        width: useRail ? railWidth : parent.width
        height: implicitHeight
        useRail: tab.useSectionRail
        objectName: "scalingMethodsBar"
        titles: ["OptiScaler / FSR", "HelixSR", "DLSS Enabler", qsTr("Frame generation"), qsTr("Post-processing")]
    }

    Loader {
        id: content
        anchors.top: tab.useSectionRail ? parent.top : methods.bottom
        anchors.topMargin: tab.useSectionRail ? methods.railInset : 8
        anchors.left: tab.useSectionRail ? methods.right : parent.left
        anchors.leftMargin: tab.useSectionRail ? 12 : 0
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        sourceComponent: [optiScaler, helixSr, dlssEnabler, frameGeneration, postProcessing][methods.currentIndex] || optiScaler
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
