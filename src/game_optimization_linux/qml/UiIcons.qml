pragma Singleton

import QtQuick

QtObject {
    readonly property url btrfsAnalyzeCompression: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/btrfs-analyze-compression.svg")
        : Qt.resolvedUrl("../assets/ui-icons/btrfs-analyze-compression-on-light.svg")
    readonly property url btrfsVerifyCompression: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/btrfs-verify-compression.svg")
        : Qt.resolvedUrl("../assets/ui-icons/btrfs-verify-compression-on-light.svg")
    readonly property url btrfsExactMeasurement: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/btrfs-exact-measurement.svg")
        : Qt.resolvedUrl("../assets/ui-icons/btrfs-exact-measurement-on-light.svg")

    readonly property url remasterClassic: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/remaster-classic.svg")
        : Qt.resolvedUrl("../assets/ui-icons/remaster-classic-on-light.svg")
    readonly property url remasterLightAi: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/remaster-light-ai.svg")
        : Qt.resolvedUrl("../assets/ui-icons/remaster-light-ai-on-light.svg")
    readonly property url remasterQualityAi: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/remaster-quality-ai.svg")
        : Qt.resolvedUrl("../assets/ui-icons/remaster-quality-ai-on-light.svg")

    readonly property url overviewLogicalSize: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/overview-logical-size.svg")
        : Qt.resolvedUrl("../assets/ui-icons/overview-logical-size-on-light.svg")
    readonly property url overviewPhysicalSize: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/overview-physical-size.svg")
        : Qt.resolvedUrl("../assets/ui-icons/overview-physical-size-on-light.svg")
    readonly property url overviewSavedSpace: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/overview-saved-space.svg")
        : Qt.resolvedUrl("../assets/ui-icons/overview-saved-space-on-light.svg")
    readonly property url overviewOptimizationProfile: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/overview-optimization-profile.svg")
        : Qt.resolvedUrl("../assets/ui-icons/overview-optimization-profile-on-light.svg")

    readonly property url sidebarGames: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/sidebar-games.svg")
        : Qt.resolvedUrl("../assets/ui-icons/sidebar-games-on-light.svg")
    readonly property url sidebarUpdates: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/sidebar-updates.svg")
        : Qt.resolvedUrl("../assets/ui-icons/sidebar-updates-on-light.svg")
    readonly property url sidebarTasks: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/sidebar-tasks.svg")
        : Qt.resolvedUrl("../assets/ui-icons/sidebar-tasks-on-light.svg")
    readonly property url sidebarSystem: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/sidebar-system.svg")
        : Qt.resolvedUrl("../assets/ui-icons/sidebar-system-on-light.svg")
    readonly property url sidebarSettings: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/sidebar-settings.svg")
        : Qt.resolvedUrl("../assets/ui-icons/sidebar-settings-on-light.svg")
    readonly property url sidebarHelp: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/sidebar-help.svg")
        : Qt.resolvedUrl("../assets/ui-icons/sidebar-help-on-light.svg")

    readonly property url compressionSaving: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/compression-saving.svg")
        : Qt.resolvedUrl("../assets/ui-icons/compression-saving-on-light.svg")
    readonly property url compressionRewrite: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/compression-rewrite.svg")
        : Qt.resolvedUrl("../assets/ui-icons/compression-rewrite-on-light.svg")

    readonly property url actionAnalyze: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-analyze.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-analyze-on-light.svg")
    readonly property url actionVerify: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-verify.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-verify-on-light.svg")
    readonly property url actionMeasure: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-measure.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-measure-on-light.svg")
    readonly property url actionScan: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-scan.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-scan-on-light.svg")
    readonly property url actionDownload: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-download.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-download-on-light.svg")
    readonly property url actionInstall: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-install.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-install-on-light.svg")
    readonly property url actionRemove: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-remove.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-remove-on-light.svg")
    readonly property url actionRestore: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-restore.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-restore-on-light.svg")
    readonly property url actionLaunch: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-launch.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-launch-on-light.svg")
    readonly property url actionRefresh: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-refresh.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-refresh-on-light.svg")
    readonly property url actionSearch: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-search.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-search-on-light.svg")
    readonly property url actionAdvancedSettings: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-advanced-settings.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-advanced-settings-on-light.svg")
    readonly property url actionApply: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-apply.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-apply-on-light.svg")
    readonly property url actionCancel: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-cancel.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-cancel-on-light.svg")
    readonly property url actionInstallScaler: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-install-scaler.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-install-scaler-on-light.svg")

    // Btrfs compression profiles (Storage tab cards).
    readonly property url profileFast: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/profile-fast.svg")
        : Qt.resolvedUrl("../assets/ui-icons/profile-fast-on-light.svg")
    readonly property url profileBalanced: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/profile-balanced.svg")
        : Qt.resolvedUrl("../assets/ui-icons/profile-balanced-on-light.svg")
    readonly property url profileMaximum: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/profile-maximum.svg")
        : Qt.resolvedUrl("../assets/ui-icons/profile-maximum-on-light.svg")
    readonly property url profileAuto: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/profile-auto.svg")
        : Qt.resolvedUrl("../assets/ui-icons/profile-auto-on-light.svg")
    function compressionProfileIcon(key) {
        var id = String(key || "")
        return id === "Fast" ? profileFast : id === "Balanced" ? profileBalanced
             : id === "Maximum" ? profileMaximum : id === "Auto" ? profileAuto : ""
    }

    readonly property url statusSuccess: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/status-success.svg")
        : Qt.resolvedUrl("../assets/ui-icons/status-success-on-light.svg")
    readonly property url statusWarning: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/status-warning.svg")
        : Qt.resolvedUrl("../assets/ui-icons/status-warning-on-light.svg")
    readonly property url statusError: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/status-error.svg")
        : Qt.resolvedUrl("../assets/ui-icons/status-error-on-light.svg")
    readonly property url statusInformation: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/status-information.svg")
        : Qt.resolvedUrl("../assets/ui-icons/status-information-on-light.svg")
    readonly property url statusExperimental: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/status-experimental.svg")
        : Qt.resolvedUrl("../assets/ui-icons/status-experimental-on-light.svg")

    readonly property url fileFolder: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/file-folder.svg")
        : Qt.resolvedUrl("../assets/ui-icons/file-folder-on-light.svg")
    readonly property url fileFile: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/file-file.svg")
        : Qt.resolvedUrl("../assets/ui-icons/file-file-on-light.svg")

    readonly property url systemRuntime: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/system-runtime.svg")
        : Qt.resolvedUrl("../assets/ui-icons/system-runtime-on-light.svg")

    readonly property url viewGrid: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/view-grid.svg")
        : Qt.resolvedUrl("../assets/ui-icons/view-grid-on-light.svg")
    readonly property url viewList: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/view-list.svg")
        : Qt.resolvedUrl("../assets/ui-icons/view-list-on-light.svg")
    readonly property url actionAdd: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-add.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-add-on-light.svg")
    readonly property url navBack: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/nav-back.svg")
        : Qt.resolvedUrl("../assets/ui-icons/nav-back-on-light.svg")
    readonly property url navForward: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/nav-forward.svg")
        : Qt.resolvedUrl("../assets/ui-icons/nav-forward-on-light.svg")
    readonly property url navMore: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/nav-more.svg")
        : Qt.resolvedUrl("../assets/ui-icons/nav-more-on-light.svg")
    readonly property url actionPause: Theme.dark
        ? Qt.resolvedUrl("../assets/ui-icons/action-pause.svg")
        : Qt.resolvedUrl("../assets/ui-icons/action-pause-on-light.svg")
}
