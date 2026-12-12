#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
app_id="io.github.DevVoidPL.GameOptimizationLinux"
if [ "${FLATPAK_ID:-}" = "$app_id" ]; then
    exec python3 -c 'from game_optimization_linux.services.host_bootstrap import bootstrap_flatpak_host_components
result = bootstrap_flatpak_host_components()
print(f"Installed Game Optimization Runner: {result.target_directory / "game-optimization-run"}")'
fi
if command -v flatpak >/dev/null 2>&1 && flatpak info "$app_id//stable" >/dev/null 2>&1; then
    exec flatpak run --branch=stable --command=game-optimization-install-runner "$app_id"
fi
install_root="${XDG_DATA_HOME:-$HOME/.local/share}/game-optimization-linux"
python_root="$install_root/python"
runner_root="$install_root/bin"
mkdir -p "$runner_root"

temporary_runner="$(mktemp "$runner_root/.game-optimization-run.XXXXXX")"
trap 'rm -f "$temporary_runner"' EXIT

mkdir -p "$python_root"
python3 -m pip install --no-deps --no-build-isolation --upgrade --target "$python_root" "$project_root"
{
    printf '%s\n' '#!/usr/bin/env sh'
    printf 'PYTHONPATH=%s exec python3 -m game_optimization_linux.runner "$@"\n' "$(printf '%q' "$python_root")"
} > "$temporary_runner"
chmod 0755 "$temporary_runner"
mv -f "$temporary_runner" "$runner_root/game-optimization-run"
trap - EXIT

printf 'Installed Game Optimization Runner: %s\n' "$runner_root/game-optimization-run"
