%global app_id io.github.DevVoidPL.GameOptimizationLinux
%global vendor_dir %{_libdir}/gameopti/python
%global __requires_exclude .*python3([.][0-9]+)?dist[(]py7zr[)].*
%global debug_package %{nil}

Name:           gameopti
Version:        2.5.1
Release:        1%{?dist}
Summary:        Linux game library, launch profiles and storage tools
License:        MIT AND LGPL-2.1-or-later
URL:            https://github.com/DevLukaszNowak/Game-Optimization-Linux
Source0:        %{url}/releases/download/v%{version}/gameopti-%{version}.tar.gz
# Archive libraries without packages in the base Fedora repositories.
Source1:        https://files.pythonhosted.org/packages/59/3f/ac248f25f3901d3d6cf80ac99d5bac6fd1e5e6543c1812c79b02b6074c60/py7zr-1.1.3.tar.gz
Source2:        https://files.pythonhosted.org/packages/3e/f3/41bb2901543abe7aad0b0b0284ae5854bb75f848cf406bf8a046bf525f67/inflate64-1.0.4.tar.gz
Source3:        https://files.pythonhosted.org/packages/50/f0/a7786212b5a4cb9ba05ae84a2bbd11d1d0279523aea0424b6d981d652a14/multivolumefile-0.2.3.tar.gz
Source4:        https://files.pythonhosted.org/packages/14/c9/e2de4f98c21f2ff9e58047395b6a8e17701a0f2977f0e63f80948f61647f/pybcj-1.0.8.tar.gz
Source5:        https://files.pythonhosted.org/packages/81/d7/803232913cab9163a1a97ecf2236cd7135903c46ac8d49613448d88e8759/pyppmd-1.3.1.tar.gz
ExclusiveArch:  x86_64

BuildRequires:  desktop-file-utils
BuildRequires:  gcc
BuildRequires:  pyproject-rpm-macros
BuildRequires:  python3-devel
BuildRequires:  python3dist(brotli) >= 1.2
BuildRequires:  python3dist(pip)
BuildRequires:  python3dist(psutil)
BuildRequires:  python3dist(pycryptodomex) >= 3.20
BuildRequires:  python3dist(setuptools) >= 80
BuildRequires:  python3dist(setuptools-scm) >= 9.2
BuildRequires:  python3dist(texttable)
BuildRequires:  python3dist(wheel)

Requires:       7zip-standalone-all
Requires:       btrfs-progs
Requires:       hicolor-icon-theme
Requires:       python3dist(brotli) >= 1.2
Requires:       python3dist(psutil)
Requires:       python3dist(pycryptodomex) >= 3.20
Requires:       python3dist(texttable)
Requires:       qt6-qtdeclarative
Requires:       qt6-qtsvg
Recommends:     squashfs-tools

Provides:       bundled(python3dist(inflate64)) = 1.0.4
Provides:       bundled(python3dist(multivolumefile)) = 0.2.3
Provides:       bundled(python3dist(py7zr)) = 1.1.3
Provides:       bundled(python3dist(pybcj)) = 1.0.8
Provides:       bundled(python3dist(pyppmd)) = 1.3.1

%description
Manage Linux game libraries, set per-game launch profiles, inspect performance
logs and manage game storage. Includes a command-line game runner.

%prep
%autosetup -n gameopti-%{version}

sha256sum --strict -c <<'CHECKSUMS'
8d51894abb38355bf14881088bb97f01fe4cb5b14ebe22f66d6297668c7e1a74  %{SOURCE1}
b398c686960c029777afc0ed281a86f66adb956cfc3fbf6667cc6453f7b407ce  %{SOURCE2}
a0648d0aafbc96e59198d5c17e9acad7eb531abea51035d08ce8060dcad709d6  %{SOURCE3}
6818270692912d47e81ccd777b7d0ed2ad3a19ef7aaead3735b38048c80bf368  %{SOURCE4}
ced527f08ade4408c1bfc5264e9f97ffac8d221c9d13eca4f35ec1ec0c7b6b2e  %{SOURCE5}
CHECKSUMS

# Expose the private dependencies only in processes importing GameOpti.
cat >> src/game_optimization_linux/__init__.py <<'VENDOR_PATH'

import sys as _sys

_sys.path.insert(0, "%{vendor_dir}")
VENDOR_PATH

%build
%pyproject_wheel
%{python3} -m pip wheel --no-deps --no-index --no-build-isolation \
    --wheel-dir vendor-wheels %{SOURCE1} %{SOURCE2} %{SOURCE3} %{SOURCE4} %{SOURCE5}

%install
%pyproject_install
%pyproject_save_files game_optimization_linux
%{python3} -m pip install --no-deps --no-index --ignore-installed --no-compile \
    --target %{buildroot}%{vendor_dir} vendor-wheels/*.whl
rm -rf %{buildroot}%{vendor_dir}/bin

install -Dm644 data/%{app_id}.desktop %{buildroot}%{_datadir}/applications/%{app_id}.desktop
install -Dm644 data/%{app_id}.metainfo.xml %{buildroot}%{_datadir}/metainfo/%{app_id}.metainfo.xml
cp -a data/icons %{buildroot}%{_datadir}/icons

mkdir -p vendor-licenses
for source in %{SOURCE1} %{SOURCE2} %{SOURCE3} %{SOURCE4} %{SOURCE5}; do
    name="$(basename "$source" .tar.gz)"
    license=LICENSE
    case "$name" in inflate64-*) license=COPYING ;; esac
    tar -xOf "$source" "$name/$license" > "vendor-licenses/$name-$license"
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.desktop
PYTHONPATH=%{buildroot}%{vendor_dir} %{python3} -c 'import py7zr; assert py7zr.__version__ == "1.1.3"'

%files -f %{pyproject_files}
%license LICENSE vendor-licenses/*
%{_bindir}/game-optimization-linux
%{_bindir}/game-optimization-run
%{_datadir}/applications/%{app_id}.desktop
%{_datadir}/metainfo/%{app_id}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{app_id}.*
%dir %{_libdir}/gameopti
%{vendor_dir}
