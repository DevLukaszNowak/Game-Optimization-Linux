"""Run the official HelixSR bridge for one explicitly selected game executable."""

import importlib.util
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import zipfile


FG_PROVIDER = "HelixSR-FG"
FG_ENABLED = ("FrameGen", "Enabled")
FG_DIRECTORY = Path("OptiScaler/custom") / FG_PROVIDER
FG_FILES = tuple(FG_DIRECTORY / "dlssg" / name for name in ("nvngx_dlssg.dll", "helixsr.ini"))
FG_LEGACY_MESSAGES = {
    "frame generation is not set up: HelixSR Scaler installed for upscaling only",
}


def custom_fg_state(directory):
    files = [directory / relative for relative in FG_FILES]
    if all(path.is_file() and path.resolve() == path and path.stat().st_size > 0 for path in files):
        return "complete"
    return "incomplete" if any(path.exists() or path.is_symlink() for path in files) else "absent"


def custom_fg_selected(bridge, text):
    provider = bridge.ini_get_opti(text, *bridge.FG_PROVIDER) or ""
    source = bridge.ini_get_opti(text, *bridge.FG_INPUT) or ""
    return provider.casefold() == FG_PROVIDER.casefold() and source.casefold() == "nvngxfg"


def custom_fg_disabled(bridge, text):
    return (bridge.ini_get_opti(text, *FG_ENABLED) or "").casefold() == "false"


def set_custom_fg(bridge, game, enabled, *, provider_removed=False):
    ini = game.target / "OptiScaler.ini"
    if not ini.is_file():
        raise bridge.BridgeError("OptiScaler.ini is missing. Reinstall HelixSR Scaler first")
    text = ini.read_bytes().decode("utf-8", errors="replace")
    if enabled:
        text = bridge.opti_set(text, *bridge.FG_PROVIDER, FG_PROVIDER)
        text = bridge.opti_set(text, *bridge.FG_INPUT, "nvngxfg")
        if custom_fg_disabled(bridge, text):
            text = bridge.opti_set(text, *FG_ENABLED, "auto")
    else:
        replacement = bridge.ini_get_opti(text, *bridge.FG_PROVIDER) or ""
        if replacement.casefold() != FG_PROVIDER.casefold():
            return
        if custom_fg_selected(bridge, text):
            text = bridge.opti_set(text, *bridge.FG_INPUT, "auto")
        if provider_removed:
            text = bridge.opti_set(text, *bridge.FG_PROVIDER, "auto")
    with NamedTemporaryFile(dir=game.target, prefix=".OptiScaler.", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), ini.stat().st_mode & 0o777)
            stream.write(text.encode("utf-8"))
            stream.close()
            temporary.replace(ini)
        finally:
            temporary.unlink(missing_ok=True)


def checked_paths(base, names):
    for name in names:
        path = base / name
        if path == base or not path.is_relative_to(base) or path.is_symlink() or path.resolve() != path:
            raise ValueError(f"Unsafe HelixSR file in the game: {name}")


def check_write_paths(bridge, installer, game, release, command, arguments):
    directory = game.target
    fixed = (*bridge.SCALER_NAMES, *bridge.SCALER_MADE, bridge.SCALER_FILES, bridge.SCALER_BACKUP,
             bridge.SCALER_REMOVER, bridge.HELIX_DIR, bridge.OLD_DIR, bridge.PREVIOUS, "OptiScaler.ini",
             installer.FG_DIR, installer.FOLDER)
    checked_paths(directory, fixed)
    record = bridge.scaler_record(directory)
    if record:
        checked_paths(directory, [record[0], *record[2]])
    legacy_dir = directory / installer.FOLDER
    checked_paths(legacy_dir, (installer.MARKER, installer.BACKUP))
    legacy = installer.read_marker(legacy_dir)
    if legacy:
        moved = legacy.get("moved", [])
        checked_paths(directory, [legacy.get("optiscaler", "dxgi.dll"), *legacy.get("created", []), *moved])
        checked_paths(legacy_dir / installer.BACKUP, moved)
        checked_paths(directory / installer.FG_DIR, legacy.get("fg_files", []))
    for name in (bridge.SCALER_BACKUP, bridge.HELIX_DIR, bridge.OLD_DIR):
        folder = directory / name
        entries = [path.relative_to(folder) for path in folder.rglob("*")]
        checked_paths(folder, entries)
        if name == bridge.SCALER_BACKUP:
            checked_paths(directory, entries)
    if command == "install" and arguments.get("way") == "scaler":
        package = release / "helixsr-scaler"
        files = bridge.scaler_package_files(package)
        checked_paths(package, files)
        checked_paths(directory, files)
        checked_paths(directory / bridge.SCALER_BACKUP, files)
    for path in [*game.fsr_targets, *game.old_dropins]:
        names = (path.name, installer.original(path).name, installer.INI, installer.MARKER,
                 *installer.NETWORK, bridge.PREVIOUS)
        checked_paths(path.parent, [*names, *(name + ".helixsr-new" for name in names)])
    if command == "rollback":
        way = bridge.installed_way(installer, game)
        archive = bridge.previous_zip(installer, game, way)
        if archive and archive.is_file():
            checked_paths(archive.parent, [archive.name, archive.name + ".now"])
            with zipfile.ZipFile(archive) as saved:
                paths = [name[len("files/"):] for name in saved.namelist()
                         if name.startswith("files/") and not name.endswith("/")]
            checked_paths(directory if way == "scaler" else game.folder, paths)


def main(release_path, game_path, executable, command, *arguments):
    release = Path(release_path).resolve(strict=True)
    root = Path(game_path).resolve(strict=True)
    exe = root / executable
    if (exe == root or exe.suffix.lower() != ".exe" or not exe.is_file()
            or exe.resolve(strict=True) != exe or root not in exe.parents
            or root == release or root in release.parents or release in root.parents):
        raise ValueError("Select an EXE inside the game directory")

    spec = importlib.util.spec_from_file_location(
        "helixsr_official_bridge", release / "setup/helixsr_bridge.py"
    )
    bridge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bridge)
    game_json = bridge.game_json
    options = bridge.parse(arguments)
    custom_fg_bundle = custom_fg_state(release / "helixsr-scaler")

    def selected_game(installer):
        # The upstream constructor uses exe_folder to read installation markers.
        tree = installer.walk(root, installer.SCAN_DEPTH)
        other_variants = [folder for folder, names in tree
                          if folder != exe.parent and folder not in exe.parent.parents
                          and any(name.casefold() == exe.name.casefold() for name in names)]
        tree = [(folder, names) for folder, names in tree
                if not any(folder.is_relative_to(other) for other in other_variants)]
        locate_exe = installer.exe_folder
        installer.exe_folder = lambda _tree: exe.parent
        try:
            game = installer.Game(root.name, root, tree)
        finally:
            installer.exe_folder = locate_exe
        game = bridge.without_scaler_files(installer, game)
        game.fsr_targets = [path for path in game.fsr_targets
                            if not any(path.is_relative_to(other) for other in other_variants)]
        if custom_fg_bundle != "absent" or custom_fg_state(exe.parent) != "absent":
            fg_mod_dirs = {"optiscaler", bridge.HELIX_DIR.casefold(), bridge.OLD_DIR.casefold(),
                           bridge.SCALER_BACKUP.casefold()}
            game.gameopti_dlssg = any(
                any(name.casefold() == bridge.DLSSG_FILE for name in names)
                for folder, names in tree
                if len(folder.relative_to(root).parts) <= 8
                and not fg_mod_dirs.intersection(part.casefold() for part in folder.relative_to(root).parts)
            )
        checked_paths(root, [path.relative_to(root) for path in [*game.fsr_targets, *game.old_dropins]])
        if command not in {"games", "settings-get"}:
            check_write_paths(bridge, installer, game, release, command, options)
        return game

    def find_game(installer, folder):
        if Path(folder) != root:
            raise bridge.BridgeError("HelixSR tried to use a different game directory")
        return selected_game(installer)

    def describe_game(installer, game):
        info = game_json(installer, game)
        installed = info["installed"] == "scaler"
        files_state = custom_fg_state(game.target) if installed else "absent"
        text = (bridge.read_opti(game.target) or "") if installed else ""
        custom_selected = installed and custom_fg_selected(bridge, text)
        configured = custom_selected and not custom_fg_disabled(bridge, text)
        info.update(fg_bundle_state=custom_fg_bundle, fg_files_state=files_state, fg_configured=configured)
        if custom_fg_bundle != "absent" or files_state != "absent" or custom_selected:
            complete = files_state == "complete"
            info.update(fg_bundled=custom_fg_bundle == "complete", fg_custom_installed=complete,
                        fg_possible=getattr(game, "gameopti_dlssg", False))
            if custom_selected or complete or files_state == "incomplete":
                info.update(fg_installed=complete, frame_generation="on" if complete and configured else "off")
                if custom_selected:
                    info["fg_other"] = False
        return {**info, "fsr_targets": [path.relative_to(root).as_posix() for path in game.fsr_targets]}

    if command == "install" and options.get("way") == "scaler":
        original_install = bridge.COMMANDS["install"]

        def install_with_fg(installer, rel, args):
            game = find_game(installer, bridge.one(args, "game"))
            preference = args.get("fg")
            previous = custom_fg_state(game.target)
            previous_text = bridge.read_opti(game.target) or ""
            previously_selected = custom_fg_selected(bridge, previous_text)
            preserve = preference is None and (previous != "absent" or previously_selected)
            has_custom = custom_fg_bundle != "absent" or previous != "absent" or previously_selected
            if not has_custom:
                if preference == "on" and not bridge.cmd_status(installer, rel, {}).get("fg_ready"):
                    raise bridge.BridgeError("HelixSR-FG files are missing or incomplete in this release")
                return original_install(installer, rel, args)
            omit = preference != "on" and not preserve
            original_list = bridge.scaler_package_files
            if not omit and (custom_fg_bundle != "complete"
                             or not set(FG_FILES).issubset(map(Path, original_list(rel / "helixsr-scaler")))):
                raise bridge.BridgeError("HelixSR-FG files are missing or incomplete in this release")
            if preference == "on" and not getattr(game, "gameopti_dlssg", False):
                raise bridge.BridgeError(bridge.FG_NEEDS_DLSSG)
            if omit:
                def files_without_fg(package):
                    return [path for path in original_list(package)
                            if not Path(path).is_relative_to(FG_DIRECTORY)]
                bridge.scaler_package_files = files_without_fg
            try:
                result = original_install(installer, rel, args)
            finally:
                bridge.scaler_package_files = original_list
            if preference == "on":
                set_custom_fg(bridge, game, True)
            elif omit:
                set_custom_fg(bridge, game, False, provider_removed=True)
            info = describe_game(installer, find_game(installer, str(game.folder)))
            result["game"] = info
            if not omit:
                if info["fg_files_state"] != "complete" or preference == "on" and not info["fg_configured"]:
                    raise bridge.BridgeError("HelixSR did not confirm the requested frame generation setup")
                bridge._messages[:] = [line for line in bridge._messages if line not in FG_LEGACY_MESSAGES]
                bridge._messages.append(
                    "HelixSR-FG is installed and selected in OptiScaler. Enable DLSS Frame Generation in the game."
                    if info["fg_configured"] else
                    "HelixSR-FG files are installed. Select the provider in OptiScaler to use them."
                )
            return result

        bridge.COMMANDS["install"] = install_with_fg

    if command == "scaler-fg":
        original_toggle = bridge.COMMANDS["scaler-fg"]

        def toggle_fg(installer, rel, args):
            game = find_game(installer, bridge.one(args, "game"))
            setting = bridge.one(args, "on")
            if setting not in {"true", "false"}:
                raise bridge.BridgeError("--on must be true or false")
            state = custom_fg_state(game.target)
            text = bridge.read_opti(game.target) or ""
            incomplete = state == "incomplete" or state == "absent" and custom_fg_selected(bridge, text)
            if incomplete and setting == "true":
                raise bridge.BridgeError("HelixSR-FG files are incomplete. Reinstall HelixSR Scaler with HelixSR-FG.")
            if bridge.installed_way(installer, game) != "scaler" or state == "absent":
                return original_toggle(installer, rel, args)
            enabled = setting == "true"
            if enabled and not game.gameopti_dlssg:
                raise bridge.BridgeError(bridge.FG_NEEDS_DLSSG)
            if not enabled and bridge.scaler_fg_state(game.target) == "on" and not custom_fg_selected(bridge, text):
                return original_toggle(installer, rel, args)
            set_custom_fg(bridge, game, enabled)
            return {"game": describe_game(installer, game)}

        bridge.COMMANDS["scaler-fg"] = toggle_fg

    bridge.find_game = find_game
    bridge.all_games = lambda installer, _folders: [selected_game(installer)]
    bridge.game_json = describe_game
    return bridge.main([str(release), command, *arguments])


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
