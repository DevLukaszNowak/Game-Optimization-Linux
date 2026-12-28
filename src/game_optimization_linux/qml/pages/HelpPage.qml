pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import ".." as App

Item {
    id: page
    objectName: "helpPage"

    property var controller: null
    property string selectedTopic: ""
    readonly property var visibleTopics: filterTopics(searchField.text)
    readonly property var currentTopic: visibleTopics.find(function(topic) {
        return topic.id === page.selectedTopic
    }) || visibleTopics[0] || null

    readonly property var topics: [
        {
            id: "optimization-settings",
            title: qsTr("How can I get more FPS?"),
            summary: qsTr("Open a game in your library and click Optimize this game. You can change settings straight away without recording a session."),
            use: qsTr("In Game settings, tick the settings to change and click Apply selected. Start the game and play through a busy scene you know well."),
            limits: qsTr("Still seeing slowdowns? Lower shadow quality in the game. To see the difference in numbers, compare the same scene in Benchmark.")
        }, {
            id: "performance-analysis",
            title: qsTr("Measuring in Optimize"),
            summary: qsTr("The optional Benchmark records performance during play."),
            use: qsTr("Close the game, go to Optimize → Benchmark and start a first run. Play a familiar scene and exit normally. Change one setting, then repeat the scene for comparison."),
            limits: qsTr("Steam needs GameOpti Runner. Close Heroic before you start. For Lutris, import a recording from VerseHUD.")
        }, {
            id: "performance-results",
            title: qsTr("Performance results"),
            summary: qsTr("Average FPS tells you how many frames you see per second. A higher 1% low usually means fewer noticeable dips."),
            use: qsTr("Compare the same route at the same resolution. If the average is high but the game stutters, check the frame times."),
            limits: qsTr("A p99 of 20 ms means that 99% of measured frame times were at most 20 ms. Lower is better.")
        }, {
            id: "auto-optimization",
            title: qsTr("Which analysis goal?"),
            summary: qsTr("The analysis goal decides which settings changes are recommended."),
            use: qsTr("Start with Quality. If the game feels slow, choose Performance and check the image quality."),
            limits: qsTr("Available settings depend on the game and launcher.")
        }, {
            id: "measured-optimization",
            title: qsTr("Testing a change"),
            summary: qsTr("Change one thing at a time so you can tell what helped."),
            use: qsTr("Compare a busy area in both runs. Watch for stutter when turning the camera."),
            limits: qsTr("Loading screens and menus can skew the results.")
        }, {
            id: "optiscaler",
            title: qsTr("OptiScaler"),
            summary: qsTr("Scaling can improve FPS by letting the game draw fewer pixels."),
            use: qsTr("Open Upscaling and choose OptiScaler to try another scaling method in a supported game."),
            limits: qsTr("Remove conflicting HelixSR or DLSS Enabler files first.")
        }, {
            id: "helixsr",
            title: qsTr("HelixSR"),
            summary: qsTr("HelixSR can use a compatible game’s DLSS option on some AMD cards."),
            use: qsTr("Open Upscaling → HelixSR and check your card and game before installing."),
            limits: qsTr("Choose one scaling method at a time. Avoid combining DLSS with FSR.")
        }, {
            id: "dlss-enabler",
            title: qsTr("DLSS Enabler"),
            summary: qsTr("This mod offers other scaling methods through a game’s DLSS menu."),
            use: qsTr("Open Upscaling → DLSS Enabler and check the installation status."),
            limits: qsTr("If another mod uses the same files, remove it before switching.")
        }, {
            id: "frame-generation",
            title: qsTr("Frame generation"),
            summary: qsTr("Extra frames make camera movement look smoother."),
            use: qsTr("Try frame generation in Upscaling once the game already runs steadily."),
            limits: qsTr("If aiming feels delayed or edges flicker, switch it off.")
        }, {
            id: "post-processing",
            title: qsTr("Post-processing"),
            summary: qsTr("Change the colours and sharpness of the finished image."),
            use: qsTr("Open Upscaling → Post-processing and try one effect at a time."),
            limits: qsTr("Some effects reduce FPS. Turn them off if the game starts to stutter.")
        }, {
            id: "gpu-memory",
            title: qsTr("GPU Memory Protection"),
            summary: qsTr("Give the game priority when other apps also use graphics memory."),
            use: qsTr("Check GPU optimization if a video playing in the background makes the game stutter."),
            limits: qsTr("This requires system and driver support and cannot add physical memory.")
        }, {
            id: "smart-gpu-scope",
            title: qsTr("Smart GPU Scope"),
            summary: qsTr("Let the game use more processor time when other programs are busy."),
            use: qsTr("Try this if a task running in the background causes stuttering."),
            limits: qsTr("It requires a supported system and a game started through GameOpti Runner.")
        }, {
            id: "proton-tweaks",
            title: qsTr("Proton Tweaks"),
            summary: qsTr("Proton helps Windows games run on Linux."),
            use: qsTr("If your controller buttons are mixed up, try SDL. Review the changes, save them and restart the game."),
            limits: qsTr("If this makes things worse, restore the default value and save again.")
        }, {
            id: "gamescope",
            title: qsTr("Gamescope"),
            summary: qsTr("Gamescope lets you use a different game resolution from your screen resolution."),
            use: qsTr("Select Gamescope under Launch & Proton to try a lower resolution or a frame limit."),
            limits: qsTr("A lower resolution may blur small text.")
        }, {
            id: "aqueous",
            title: qsTr("Aqueous"),
            summary: qsTr("Aqueous gives the game a separate window with its own scaling settings."),
            use: qsTr("Try Aqueous under Launch & Proton if the game window has the wrong size."),
            limits: qsTr("Available options depend on the installed version.")
        }, {
            id: "gamemode",
            title: qsTr("GameMode"),
            summary: qsTr("GameMode can switch your computer to performance settings while you play."),
            use: qsTr("Try it if your computer saves power at the expense of smooth gameplay."),
            limits: qsTr("GameMode must be installed on your computer.")
        }, {
            id: "custom-launch",
            title: qsTr("Custom launch"),
            summary: qsTr("Launch options let you pass instructions to a game when it starts."),
            use: qsTr("Under Launch & Proton, add the option recommended for your game and restart it."),
            limits: qsTr("Only use commands you understand and trust.")
        }, {
            id: "compression",
            title: qsTr("Compression and cleanup"),
            summary: qsTr("Compression can free up disk space on Btrfs, and on ext4 and XFS in native Steam libraries."),
            use: qsTr("Choose a game and check the list before moving unwanted files to quarantine."),
            limits: qsTr("Start the game before emptying quarantine so you can still restore missing files.")
        }
    ]

    function filterTopics(query) {
        const terms = query.toLocaleLowerCase().trim().split(/\s+/).filter(function(term) { return term.length > 0 })
        return topics.filter(function(topic) {
            const text = [topic.id, topic.title, topic.summary, topic.use, topic.limits].join(" ").toLocaleLowerCase()
            return terms.every(function(term) { return text.includes(term) })
        })
    }

    function openRequestedTopic() {
        searchField.clear()
        selectedTopic = controller && controller.helpTopic ? String(controller.helpTopic) : ""
        if (currentTopic)
            topicList.positionViewAtIndex(visibleTopics.indexOf(currentTopic), ListView.Contain)
    }

    onControllerChanged: openRequestedTopic()

    Connections {
        target: page.controller
        ignoreUnknownSignals: true
        function onHelpTopicChanged() { page.openRequestedTopic() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: App.Theme.spacingLarge
        spacing: App.Theme.spacingMedium

        PageHeader {
            Layout.fillWidth: true
            title: qsTr("Help")
        }

        AppTextField {
            id: searchField
            objectName: "helpSearch"
            Layout.fillWidth: true
            placeholderText: qsTr("Search features")
            Accessible.name: placeholderText
            onTextEdited: topicList.positionViewAtBeginning()
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: App.Theme.spacingMedium

            SurfaceCard {
                Layout.preferredWidth: Math.min(240, page.width * 0.32)
                Layout.fillHeight: true
                padding: 8
                visible: page.visibleTopics.length > 0

                ListView {
                    id: topicList
                    objectName: "helpTopicList"
                    anchors.fill: parent
                    clip: true
                    spacing: 4
                    model: page.visibleTopics

                    ScrollBar.vertical: ScrollBar {}

                    delegate: ItemDelegate {
                        id: topicButton
                        required property var modelData
                        objectName: "helpTopic-" + modelData.id
                        width: topicList.width
                        implicitHeight: 42
                        highlighted: page.currentTopic !== null && modelData.id === page.currentTopic.id
                        focusPolicy: Qt.StrongFocus
                        Accessible.name: modelData.title
                        onClicked: page.selectedTopic = modelData.id

                        background: Rectangle {
                            radius: App.Theme.radiusSmall
                            color: topicButton.highlighted ? App.Theme.surfaceSelected
                                : topicButton.hovered ? App.Theme.surfaceHover : "transparent"
                            border.color: App.Theme.accent
                            border.width: topicButton.activeFocus ? 1 : 0
                        }

                        contentItem: Label {
                            text: topicButton.modelData.title
                            color: topicButton.highlighted ? App.Theme.text : App.Theme.textSecondary
                            font.pixelSize: App.Theme.fontBody
                            font.weight: topicButton.highlighted ? Font.DemiBold : Font.Normal
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }
                }
            }

            SurfaceCard {
                Layout.fillWidth: true
                Layout.fillHeight: true

                EmptyState {
                    anchors.fill: parent
                    visible: page.currentTopic === null
                    title: qsTr("No matching features")
                    message: qsTr("Try a feature name or a term such as FPS or Proton.")
                }

                ScrollView {
                    id: articleScroll
                    anchors.fill: parent
                    visible: page.currentTopic !== null
                    contentWidth: availableWidth
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                    ColumnLayout {
                        width: articleScroll.availableWidth
                        spacing: App.Theme.spacingMedium

                        Label {
                            objectName: "helpArticleTitle"
                            Layout.fillWidth: true
                            text: page.currentTopic ? page.currentTopic.title : ""
                            color: App.Theme.text
                            font.pixelSize: App.Theme.fontTitle
                            font.bold: true
                            wrapMode: Text.WordWrap
                        }

                        Label {
                            Layout.fillWidth: true
                            text: page.currentTopic ? page.currentTopic.summary : ""
                            color: App.Theme.text
                            font.pixelSize: App.Theme.fontBody
                            wrapMode: Text.WordWrap
                        }

                        Repeater {
                            model: page.currentTopic ? [
                                { title: qsTr("What to click"), body: page.currentTopic.use },
                                { title: qsTr("What to watch for"), body: page.currentTopic.limits }
                            ] : []
                            delegate: ColumnLayout {
                                id: articleSection
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: App.Theme.spacingSmall

                                Label {
                                    Layout.fillWidth: true
                                    text: articleSection.modelData.title
                                    color: App.Theme.text
                                    font.pixelSize: App.Theme.fontBody
                                    font.bold: true
                                    wrapMode: Text.WordWrap
                                }

                                Label {
                                    Layout.fillWidth: true
                                    text: articleSection.modelData.body
                                    color: App.Theme.textSecondary
                                    font.pixelSize: App.Theme.fontBody
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }
                    }
                }
            }
        }

        Label {
            objectName: "licenseNotice"
            Layout.fillWidth: true
            text: "© 2026 DevŁukaszNowak · GPL-3.0 · "
                  + qsTr("no warranty · %1 · records games with the engine of %2")
                    .arg("<a href=\"https://github.com/DevLukaszNowak/Game-Optimization-Linux\">" + qsTr("source code and license") + "</a>")
                    .arg("<a href=\"https://github.com/DevLukaszNowak/VerseHUD\">VerseHUD</a>")
            textFormat: Text.StyledText
            linkColor: App.Theme.text
            color: App.Theme.textMuted
            font.pixelSize: App.Theme.fontCaption
            wrapMode: Text.WordWrap
            onLinkActivated: link => Qt.openUrlExternally(link)
        }
    }
}
