import QtQuick

Timer {
    required property Item view
    property bool polling: true
    readonly property bool windowHidden: view.Window.visibility === Window.Hidden
                                         || view.Window.visibility === Window.Minimized

    repeat: true
    running: view.visible && polling && !windowHidden
    onWindowHiddenChanged: if (!windowHidden && view.visible) triggered()
}
