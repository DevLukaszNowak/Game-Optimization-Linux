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
            id: "gpu-memory",
            title: qsTr("GPU Memory Protection"),
            summary: qsTr("Gives the game priority for GPU memory allocations using Linux dmem.low."),
            use: qsTr("Try it where other GPU workloads compete with a game for memory."),
            limits: qsTr("Requires a supported kernel, graphics driver and memory controller. Protection is best effort and physical VRAM stays the same.")
        }, {
            id: "smart-gpu-scope",
            title: qsTr("Smart GPU Scope"),
            summary: qsTr("Watches resource pressure and can adjust CPU weights for the game and background processes you allow."),
            use: qsTr("Use it when sustained CPU contention from background tasks interrupts play."),
            limits: qsTr("Requires a supported Linux cgroup setup and a runner-launched game. It adjusts CPU weights and leaves GPU scheduling to the system.")
        }, {
            id: "helixsr",
            title: qsTr("HelixSR"),
            summary: qsTr("Installs HelixSR Scaler or a compatible FSR drop-in per game. Scaler can run HLX DLSS, Preset K, HLX FSR 4 or HLX FSR 4 Full when available."),
            use: qsTr("Use it to try a different upscaling model on supported hardware. HelixSR-FG generates intermediate frames and needs a compatible DLSS Frame Generation path."),
            limits: qsTr("HLX DLSS and Preset K require local setup. Support depends on the game, graphics API, GPU and driver. Remove conflicting OptiScaler or DLSS Enabler installs first.")
        }, {
            id: "optiscaler",
            title: qsTr("OptiScaler"),
            summary: qsTr("Lets a compatible game feed its existing upscaler input to another upscaling backend."),
            use: qsTr("Use it to test another backend in a game that already exposes an upscaler. GameOpti tracks installed files for removal and restoration."),
            limits: qsTr("Needs a compatible game executable and a writable library. Backend support varies by game, driver and GPU. A separate HelixSR or DLSS Enabler install may conflict.")
        }, {
            id: "gamescope",
            title: qsTr("Gamescope"),
            summary: qsTr("Runs the game in a nested compositor with configurable game and output resolution, scaling and display options."),
            use: qsTr("Use it when you need a fixed game resolution, scaling, a compositor FPS limit or supported HDR settings."),
            limits: qsTr("Requires a compatible Gamescope build and launch path. HDR and other advanced options depend on the build, session and display.")
        }, {
            id: "aqueous",
            title: qsTr("Aqueous"),
            summary: qsTr("Runs supported games in a separate compositor with its own window, scaling and XWayland settings."),
            use: qsTr("Choose it when you want an Aqueous session with per-game display options."),
            limits: qsTr("Requires Aqueous, a parent display and a supported runner. Available options depend on the installed build.")
        }, {
            id: "gamemode",
            title: qsTr("GameMode"),
            summary: qsTr("Asks the host GameMode service to apply its configured performance policies during play."),
            use: qsTr("Use it to apply your system's GameMode policies for one game. It can be selected independently of a compositor."),
            limits: qsTr("Requires GameMode on the host and a compatible launch path. The host configuration determines which policies take effect.")
        }, {
            id: "proton-tweaks",
            title: qsTr("Proton Tweaks"),
            summary: qsTr("Saves per-game Proton compatibility options, including logging and selected runtime flags."),
            use: qsTr("Change one option at a time when troubleshooting a specific game. Check the launch plan before starting."),
            limits: qsTr("Requires a compatible Proton or Wine launch path. Support varies by runtime and version. Some settings can override launch environment variables.")
        }, {
            id: "custom-launch",
            title: qsTr("Custom launch"),
            summary: qsTr("Adds per-game arguments, environment variables, wrappers or commands around the game session."),
            use: qsTr("Use it when the built-in options do not cover a known requirement for one game."),
            limits: qsTr("The launch path and installed tools determine which options can run. Custom settings can interact with other launch tools.")
        }, {
            id: "mangohud",
            title: qsTr("MangoHud"),
            summary: qsTr("Shows performance metrics in the game and can log them for later comparison."),
            use: qsTr("Record FPS and frame times in the same scene before and after a change. Customize the overlay separately for each game."),
            limits: qsTr("Requires a compatible MangoHud installation or Flatpak extension and graphics API. The driver and system determine which metrics are available.")
        }, {
            id: "compression",
            title: qsTr("Compression and cleanup"),
            summary: qsTr("Btrfs compression changes how eligible files are stored. Deep Compression identifies cleanup candidates and moves selected files to quarantine for restoration."),
            use: qsTr("Use Btrfs compression to save disk space or review cleanup candidates before quarantining them."),
            limits: qsTr("Btrfs compression requires a writable Btrfs library. Quarantine works on other supported filesystems. Verify the game before emptying quarantine.")
        }, {
            id: "auto-optimization",
            title: qsTr("Automatic optimization"),
            summary: qsTr("Uses the game's goals and available measurements to suggest changes or compare a test run with a baseline."),
            use: qsTr("Record comparable sessions before applying a recommendation permanently. Review any proposed change in the launch plan."),
            limits: qsTr("Measurements depend on the game, test conditions and available metrics. A proposed change only affects a normal launch after it has been applied.")
        }, {
            id: "performance-analysis",
            title: qsTr("Performance analysis"),
            summary: qsTr("Open Performance analysis in the game's details. Analyze Game detects the game and system settings. Record baseline collects performance data during play."),
            use: qsTr("Start with the game closed. Choose Record baseline, play a representative scene and exit the game normally to save the result. Use Cancel recording to discard an active measurement."),
            limits: qsTr("Steam needs the configured GameOpti runner. Close Heroic before recording so GameOpti can start it for the test. Supported manual games use their own launch command. For Lutris, use Import MangoHud log. MangoHud must be available where the game runs.")
        }, {
            id: "optimization-settings",
            title: qsTr("Settings and recommendations"),
            summary: qsTr("Optimization shows a draft while you edit it. Apply profile saves it. The launch plan shows the settings and tools GameOpti expects to use for the chosen launch path."),
            use: qsTr("Review the proposed changes and check whether a recommendation is based on settings or measurements. Record a baseline and a comparison to see the effect in your game."),
            limits: qsTr("Available settings depend on the game, launcher and installed tools. A saved setting can still be unavailable for the selected launch path.")
        }, {
            id: "measured-optimization",
            title: qsTr("Measured optimization"),
            summary: qsTr("In Optimization, open Auto optimization and choose a goal. The workflow uses a representative baseline, proposes a change and lets you measure that change separately."),
            use: qsTr("Record a baseline, apply one proposal for comparison and record the same scene again. Exit the game normally to finish each run. Review the comparison before keeping or reverting the change."),
            limits: qsTr("The workflow is available only on supported launch paths. Short, unstable or different runs can leave too little comparable data to judge a change.")
        }, {
            id: "mangohud-recording",
            title: qsTr("Recording with MangoHud"),
            summary: qsTr("In the game's MangoHud tab, open Recording, enable the recording controls, check the shortcut and output folder, then apply the settings before launching."),
            use: qsTr("During play, press the logging shortcut to start. Press it again to stop early or let the configured duration finish. In Performance analysis, use Import MangoHud log to open the saved CSV."),
            limits: qsTr("The game must run with MangoHud active and be able to write to the output folder. A launcher sandbox can restrict which folders it can use.")
        }, {
            id: "performance-results",
            title: qsTr("Performance results"),
            summary: qsTr("Performance analysis shows the saved baseline, including CPU and GPU usage, RAM, VRAM and GPU temperature when the log contains them. After a comparison run, open the optimization comparison to see the before and after values together."),
            use: qsTr("Check average FPS, 1% low and frametime in milliseconds. The 1% low describes the slow end of the FPS samples. Frametime p95 and p99 are the times within which 95% and 99% of the selected samples fall."),
            limits: qsTr("The 1% low needs at least 100 usable FPS samples. Missing metrics are unavailable. For a fair comparison, use the same scene, resolution and game settings apart from the change under test.")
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
                                { title: qsTr("When to use it"), body: page.currentTopic.use },
                                { title: qsTr("Requirements and limits"), body: page.currentTopic.limits }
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
    }
}
