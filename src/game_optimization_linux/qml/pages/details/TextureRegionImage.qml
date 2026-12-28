import QtQuick

Item {
    id: view
    required property url source
    required property rect region
    required property real aspectRatio

    Item {
        anchors.centerIn: parent
        width: Math.min(view.width, view.height * view.aspectRatio)
        height: width / view.aspectRatio
        clip: true

        Image {
            x: -view.region.x * width
            y: -view.region.y * height
            width: parent.width / view.region.width
            height: parent.height / view.region.height
            source: view.source
            asynchronous: true
            cache: false
            mipmap: true
        }
    }
}
