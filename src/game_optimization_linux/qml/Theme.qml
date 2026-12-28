pragma Singleton

import QtQuick
import QtQuick.Controls

QtObject {
    id: theme

    property SystemPalette systemPalette: SystemPalette { }

    // The controller stores one of: system, dark, light.
    property string mode: "system"

    readonly property color systemWindowColor: systemPalette.window
    readonly property bool systemIsDark: {
        var c = systemWindowColor
        return (c.r * 0.2126 + c.g * 0.7152 + c.b * 0.0722) < 0.5
    }
    readonly property bool dark: mode === "dark" || (mode === "system" && systemIsDark)

    readonly property color background: dark ? "#0d0e10" : "#f4f4f5"
    readonly property color backgroundElevated: dark ? "#121316" : "#ececee"
    readonly property color sidebar: dark ? "#111214" : "#ffffff"
    readonly property color surface: dark ? "#15171a" : "#ffffff"
    readonly property color surfaceRaised: dark ? "#1a1d20" : "#f8f8f9"
    readonly property color surfaceHover: dark ? "#22252a" : "#efeff1"
    readonly property color surfacePressed: dark ? "#2a2e34" : "#e4e4e7"
    readonly property color surfaceSelected: dark ? "#1a1d20" : "#f8f8f9"
    readonly property color input: dark ? "#1d2024" : "#f4f4f5"

    readonly property color text: dark ? "#f4f4f5" : "#18181b"
    readonly property color textSecondary: dark ? "#b4b4bc" : "#45454d"
    readonly property color textMuted: dark ? "#9a9aa3" : "#5f5f68"
    readonly property color textOnAccent: "#ffffff"
    readonly property color textOnDanger: "#FFFFFF"
    readonly property color modalScrim: "#99000000"
    readonly property color border: dark ? "#262a30" : "#dedee2"
    readonly property color borderStrong: dark ? "#3a3f47" : "#c4c4ca"

    readonly property color primaryButton: "#15803d"
    readonly property color primaryButtonHover: "#166534"
    readonly property color accent: dark ? "#10b981" : "#047857"
    readonly property color accentHover: dark ? "#34d399" : "#065f46"
    readonly property color accentSoft: dark ? "#17241f" : "#e3f3ec"
    readonly property color secondary: dark ? "#a1a1aa" : "#52525b"
    readonly property color success: dark ? "#d4d4d8" : "#3f3f46"
    readonly property color successSoft: dark ? "#1a1d20" : "#f8f8f9"
    readonly property color warning: dark ? "#fbbf24" : "#92600a"
    readonly property color warningSoft: dark ? "#2a2416" : "#fbf1d9"
    readonly property color danger: dark ? "#f87171" : "#b91c1c"
    readonly property color dangerSoft: dark ? "#2b1a1c" : "#fbe9e9"
    readonly property color info: dark ? "#93c5fd" : "#1d4ed8"
    readonly property color infoSoft: dark ? "#1a1d20" : "#f8f8f9"

    readonly property int radiusSmall: 8
    readonly property int radiusMedium: 8
    readonly property int radiusLarge: 12
    readonly property int radiusXLarge: 14
    readonly property int controlHeight: 40
    readonly property int sidebarExpanded: 244
    readonly property int sidebarCollapsed: 78
    readonly property int contentPadding: 24
    readonly property int spacingSmall: 8
    readonly property int spacingMedium: 14
    readonly property int spacingLarge: 22

    readonly property int fontCaption: 13
    readonly property int fontBody: 14
    readonly property int fontBodyLarge: 15
    readonly property int fontTitle: 18
    readonly property int fontDisplay: 26
    readonly property int contentMaxWidth: 1120
    readonly property int animationFast: 120
    readonly property int animationNormal: 220
    readonly property int animationSlow: 360

    function statusColor(status) {
        var value = String(status || "").toLowerCase()
        if (["completed", "available", "ready", "supported", "fully supported", "active", "healthy"].indexOf(value) >= 0)
            return success
        if (["failed", "error", "unsupported", "cancelled", "missing", "missing files", "drive disconnected", "library unavailable"].indexOf(value) >= 0)
            return danger
        if (["paused", "partial support", "warning"].indexOf(value) >= 0)
            return warning
        if (["running", "analyzing", "queued", "checking"].indexOf(value) >= 0)
            return info
        return textMuted
    }

    function statusSurface(status) {
        var value = String(status || "").toLowerCase()
        if (["completed", "available", "ready", "supported", "fully supported", "active", "healthy"].indexOf(value) >= 0)
            return successSoft
        if (["failed", "error", "unsupported", "cancelled", "missing", "missing files", "drive disconnected", "library unavailable"].indexOf(value) >= 0)
            return dangerSoft
        if (["paused", "partial support", "warning"].indexOf(value) >= 0)
            return warningSoft
        if (["running", "analyzing", "queued", "checking"].indexOf(value) >= 0)
            return infoSoft
        return surfaceRaised
    }

    function display(value, fallback) {
        if (value === undefined || value === null || value === "")
            return fallback === undefined ? "-" : fallback
        return String(value)
    }
}
