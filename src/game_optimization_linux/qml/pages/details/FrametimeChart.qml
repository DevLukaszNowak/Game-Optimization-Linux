pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../.." as App

ColumnLayout {
    id: chart
    property var traces: []
    readonly property bool ready: traces.length === 2
    readonly property bool timed: ready && traces[0].timed && traces[1].timed
    readonly property color firstColor: App.Theme.accent
    readonly property color secondColor: App.Theme.warning
    property int selectedTrace: -1
    property int selectedIndex: -1
    readonly property var point: selectedTrace >= 0 && selectedIndex >= 0 && ready
                                 ? traces[selectedTrace].points[selectedIndex] : null
    readonly property real extentX: horizontalExtent()
    readonly property var frametimes: sortedFrametimes()
    readonly property real peak: frametimes.length ? frametimes[frametimes.length - 1] : 0
    readonly property real extentY: verticalExtent()

    Layout.fillWidth: true
    spacing: 8

    function horizontalExtent() {
        let max = 1
        for (const trace of traces) {
            for (const row of trace.points)
                max = Math.max(max, timed ? row[1] : row[0])
        }
        return max
    }

    function sortedFrametimes() {
        const values = []
        for (const trace of traces) {
            for (const row of trace.points)
                values.push(row[2])
        }
        return values.sort(function(a, b) { return a - b })
    }

    function verticalExtent() {
        if (!frametimes.length)
            return 10
        const p99 = frametimes[Math.floor((frametimes.length - 1) * 0.99)]
        const padded = Math.max(10, p99 * 1.25)
        const order = Math.pow(10, Math.floor(Math.log10(padded)))
        return Math.ceil(padded / order) * order
    }

    function walk(direction) {
        if (!ready) return
        if (!point) {
            selectedTrace = 0
            selectedIndex = 0
        } else {
            selectedIndex = Math.max(0, Math.min(traces[selectedTrace].points.length - 1,
                                                selectedIndex + direction))
        }
    }

    onTracesChanged: { selectedTrace = -1; selectedIndex = -1; plot.requestPaint() }
    onPointChanged: plot.requestPaint()
    onExtentYChanged: plot.requestPaint()
    onExtentXChanged: plot.requestPaint()
    onFirstColorChanged: plot.requestPaint()
    onSecondColorChanged: plot.requestPaint()

    RowLayout {
        Layout.fillWidth: true
        Label {
            text: qsTr("Frametime (ms)")
            color: App.Theme.text
            font.bold: true
            Layout.fillWidth: true
        }
        Repeater {
            model: [qsTr("Session A"), qsTr("Session B")]
            delegate: Label {
                required property string modelData
                required property int index
                text: modelData
                color: index === 0 ? chart.firstColor : chart.secondColor
                font.bold: true
            }
        }
    }

    Canvas {
        id: plot
        objectName: "frametimePlot"
        Layout.fillWidth: true
        Layout.preferredHeight: 256
        activeFocusOnTab: true
        Accessible.name: qsTr("Frametime plot")
        Accessible.description: qsTr("Use the arrow keys to inspect samples.")
        readonly property real leftEdge: 50
        readonly property real rightEdge: Math.max(leftEdge + 1, width - 18)
        readonly property real topEdge: 12
        readonly property real bottomEdge: height - 31
        function xAt(row) {
            return leftEdge + (chart.timed ? row[1] : row[0]) / chart.extentX * (rightEdge - leftEdge)
        }
        function yAt(row) {
            return bottomEdge - Math.min(row[2] / chart.extentY, 1) * (bottomEdge - topEdge)
        }

        Keys.onLeftPressed: chart.walk(-1)
        Keys.onRightPressed: chart.walk(1)
        Keys.onUpPressed: {
            chart.selectedTrace = 0
            chart.selectedIndex = Math.max(0, Math.min(chart.selectedIndex, chart.traces[0].points.length - 1))
        }
        Keys.onDownPressed: {
            chart.selectedTrace = 1
            chart.selectedIndex = Math.max(0, Math.min(chart.selectedIndex, chart.traces[1].points.length - 1))
        }
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            const ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            ctx.fillStyle = App.Theme.backgroundElevated
            ctx.fillRect(0, 0, width, height)
            ctx.font = "12px sans-serif"
            ctx.lineWidth = 1
            ctx.textAlign = "right"
            for (let i = 0; i <= 4; ++i) {
                const y = bottomEdge - i / 4 * (bottomEdge - topEdge)
                ctx.strokeStyle = App.Theme.border
                ctx.beginPath()
                ctx.moveTo(leftEdge, y)
                ctx.lineTo(rightEdge, y)
                ctx.stroke()
                ctx.fillStyle = App.Theme.textSecondary
                ctx.fillText(App.I18n.decimal((chart.extentY * i / 4).toFixed(1)), leftEdge - 7, y + 4)
            }
            ctx.textAlign = "center"
            for (let i = 0; i <= 4; ++i) {
                const x = leftEdge + i / 4 * (rightEdge - leftEdge)
                ctx.fillText(App.I18n.decimal((chart.extentX * i / 4).toFixed(chart.timed ? 1 : 0)), x, bottomEdge + 18)
            }
            ctx.save()
            ctx.beginPath()
            ctx.rect(0, topEdge, width, bottomEdge - topEdge)
            ctx.clip()
            for (let index = 0; index < chart.traces.length; ++index) {
                const rows = chart.traces[index].points
                if (!rows.length)
                    continue
                ctx.strokeStyle = index === 0 ? chart.firstColor : chart.secondColor
                ctx.lineWidth = 1.8
                ctx.beginPath()
                ctx.moveTo(xAt(rows[0]), yAt(rows[0]))
                for (let i = 1; i < rows.length; ++i)
                    ctx.lineTo(xAt(rows[i]), yAt(rows[i]))
                ctx.stroke()
                if (rows.length === 1) {
                    ctx.fillStyle = ctx.strokeStyle
                    ctx.beginPath()
                    ctx.arc(xAt(rows[0]), yAt(rows[0]), 3, 0, 2 * Math.PI)
                    ctx.fill()
                }
            }
            ctx.restore()
            if (chart.point) {
                const x = xAt(chart.point)
                const y = yAt(chart.point)
                ctx.strokeStyle = App.Theme.textMuted
                ctx.lineWidth = 1
                ctx.beginPath()
                ctx.moveTo(x, topEdge)
                ctx.lineTo(x, bottomEdge)
                ctx.stroke()
                ctx.fillStyle = chart.selectedTrace === 0 ? chart.firstColor : chart.secondColor
                ctx.beginPath()
                ctx.arc(x, y, 4, 0, 2 * Math.PI)
                ctx.fill()
            }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.CrossCursor
            onClicked: function(event) {
                plot.forceActiveFocus()
                let distance = Number.POSITIVE_INFINITY
                let traceIndex = 0
                let pointIndex = 0
                for (let index = 0; index < chart.traces.length; ++index) {
                    const rows = chart.traces[index].points
                    for (let i = 0; i < rows.length; ++i) {
                        const dx = plot.xAt(rows[i]) - event.x
                        const dy = plot.yAt(rows[i]) - event.y
                        const d = dx * dx + dy * dy
                        if (d < distance) {
                            distance = d
                            traceIndex = index
                            pointIndex = i
                        }
                    }
                }
                chart.selectedTrace = traceIndex
                chart.selectedIndex = pointIndex
            }
        }
    }

    Label {
        Layout.alignment: Qt.AlignHCenter
        text: chart.timed ? qsTr("Time from first logged sample (s)") : qsTr("Logged sample number")
        color: App.Theme.textSecondary
    }
    Label {
        objectName: "frametimePeak"
        visible: chart.peak > chart.extentY
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: App.Theme.textSecondary
        text: qsTr("Peak: %1 ms (above the scale)").arg(App.I18n.decimal(chart.peak.toFixed(1)))
    }
    Label {
        objectName: "frametimeReadout"
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: chart.point ? App.Theme.text : App.Theme.textMuted
        text: !chart.point ? qsTr("Click a point to inspect its frametime.")
             : (chart.selectedTrace === 0 ? qsTr("Session A") : qsTr("Session B"))
               + "  ·  " + (chart.point[1] === null ? qsTr("Sample %1 · No recorded timestamp").arg(App.I18n.decimal(chart.point[0]))
                            : qsTr("%1 s from start").arg(App.I18n.decimal(Number(chart.point[1]).toFixed(3))))
               + "  ·  " + qsTr("%1 ms").arg(App.I18n.decimal(Number(chart.point[2]).toFixed(2)))
    }
}
