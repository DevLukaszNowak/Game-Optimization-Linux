pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"
import "../.." as App

ColumnLayout {
    id: row
    required property var specification
    required property var value
    signal edited(var newValue)
    Layout.fillWidth: true
    spacing: 6
    RowLayout {
        Layout.fillWidth: true
        Label { Layout.fillWidth: true; text: row.specification.title; color: App.Theme.text
            font.pixelSize: App.Theme.fontBody; wrapMode: Text.WordWrap }
        AppSwitch {
            visible: row.specification.type === "bool"
            checked: Boolean(row.value)
            onToggled: row.edited(checked)
        }
        Label { objectName: "fgValue-" + row.specification.key; visible: row.specification.type === "number"
            text: (Number(row.value) * (row.specification.displayScale || 1)).toFixed(row.specification.displayScale ? 0 : row.specification.step < 1 ? 2 : 0) + (row.specification.unit ? " " + row.specification.unit : "")
            color: App.Theme.accent; font.pixelSize: App.Theme.fontBody; Layout.minimumWidth: 52 }
    }
    AppComboBox {
        visible: row.specification.type === "choice"
        Layout.fillWidth: true
        textPixelSize: App.Theme.fontBody
        model: row.specification.labels || []
        currentIndex: Math.max(0, (row.specification.choices || []).indexOf(row.value))
        onActivated: row.edited(row.specification.choices[currentIndex])
    }
    Slider {
        visible: row.specification.type === "number"
        Layout.fillWidth: true
        Layout.maximumWidth: 560
        from: row.specification.min || 0; to: row.specification.max || 1; stepSize: row.specification.step || 1
        value: Number(row.value)
        focusPolicy: Qt.StrongFocus
        Accessible.name: row.specification.title + ": " + String(row.value) + " " + String(row.specification.unit || "")
        onMoved: row.edited(value)
    }
    Label { Layout.fillWidth: true; text: row.specification.description; color: App.Theme.textSecondary
        font.pixelSize: App.Theme.fontBody - 2; wrapMode: Text.WordWrap }
}
