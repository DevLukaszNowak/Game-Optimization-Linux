import QtQuick
import QtQuick.Effects

Image {
    id: icon

    property bool tintEnabled: false
    property color tintColor: "transparent"

    fillMode: Image.PreserveAspectFit
    cache: true
    smooth: true

    // the software renderer has no effects and would draw nothing
    layer.enabled: tintEnabled && GraphicsInfo.api !== GraphicsInfo.Software
    layer.effect: MultiEffect {
        colorization: 1.0
        colorizationColor: icon.tintColor
    }
}
