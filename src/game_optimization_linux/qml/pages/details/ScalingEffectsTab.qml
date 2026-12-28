pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import "../.." as App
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

    Label {
        id: guidance
        anchors.left: content.left
        anchors.right: content.right
        text: App.I18n.graphicsCard(tab.controller) + "\n" + [
            qsTr("OptiScaler lets a game use a different way to sharpen an image rendered at a lower resolution."),
            qsTr("HelixSR can use the DLSS option in a compatible game even on some AMD cards."),
            qsTr("DLSS Enabler lets compatible games use an alternative scaling method through the DLSS menu."),
            qsTr("Extra frames smooth out motion but do not make the game respond faster to input."),
            qsTr("Adjust colours and sharpness after the game draws each frame.")
        ][methods.currentIndex]
        color: App.Theme.text
        font.pixelSize: App.Theme.fontBody
        wrapMode: Text.Wrap
        anchors.top: tab.useSectionRail ? parent.top : methods.bottom
        anchors.topMargin: tab.useSectionRail ? methods.railInset : 8
    }

    Loader {
        id: content
        anchors.top: guidance.bottom
        anchors.topMargin: 8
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
