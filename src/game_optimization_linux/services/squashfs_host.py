"""Host-side SquashFS transaction for native Steam libraries (stdlib only)."""

import argparse
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


TOOLS = ("mksquashfs", "squashfuse", "fuse-overlayfs", "fusermount3")
VERIFIED_FILESYSTEMS = {"ext4", "btrfs"}


def executable_status(names):
    return {name: shutil.which(name) or "" for name in names}


def run(*argv):
    # FUSE daemons must not keep the Flatpak host command's output pipes open.
    return subprocess.check_output(argv, stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, text=True).strip()


def fuse(*argv):
    subprocess.run(argv, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def exchange(a, b):
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    for parent in {a.parent, b.parent}:
        sync(parent)


def manifest(directory):
    """Verify data and permissions without following any game symlinks."""
    result = {}
    for base, directories, files in os.walk(directory, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
        for name in (*directories, *files):
            path = Path(base) / name
            info = path.lstat()
            mode = info.st_mode
            if stat.S_ISLNK(mode):
                value = os.readlink(path)
            elif stat.S_ISREG(mode):
                if mode & 0o6000:
                    raise ValueError(f'Unsupported privileged file: {path}')
                with path.open('rb') as stream:
                    value = hashlib.file_digest(stream, 'sha256').hexdigest()
            elif stat.S_ISDIR(mode):
                value = None
            else:
                raise ValueError(f'Unsupported file type: {path}')
            result[str(path.relative_to(directory))] = (mode, info.st_uid, info.st_gid, value)
    return result


def copy(source, destination):
    run('cp', '-a', '--reflink=auto', '--', source, destination)


def require_idle():
    for entry in Path('/proc').iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            name = (entry / 'comm').read_text().strip().casefold()
        except (FileNotFoundError, ProcessLookupError):
            continue
        if name in {'steam', 'steam.sh', 'steamwebhelper', 'steamservice', 'proton', 'wineserver', 'pressure-vessel'} or name.startswith(('steam-runtime', 'pv-bwrap', 'reaper')):
            raise ValueError('Close Steam and all games before changing the library.')


def mounted(path, fstype):
    result = subprocess.run(['findmnt', '-n', '-o', 'FSTYPE', '--mountpoint', str(path)], capture_output=True, text=True)
    if not result.returncode and result.stdout.strip() != fstype:
        raise ValueError(f'Unexpected mount at {path}')
    return not result.returncode


class Library:
    def __init__(self, path, archive_ref='', archive_commit=''):
        self.archive_ref = archive_ref
        self.archive_commit = archive_commit
        self.game = Path(path)
        if not self.game.is_absolute() or '..' in self.game.parts or self.game.parent.name != 'common' or self.game.parent.parent.name != 'steamapps':
            raise ValueError('Select a game in a native Steam library.')
        self.public = self.game.parent.parent
        self.root = self.public.parent.resolve(strict=True)
        self.public = self.root / 'steamapps'
        self.state = self.root / '.game-optimization-squashfs'
        if any(c in str(self.state) for c in ',:\\\n\r'):
            raise ValueError('Library path has characters unsupported by FUSE overlay options.')
        self.fs = run('findmnt', '-n', '-o', 'FSTYPE', '-T', self.root)
        self.link = '.game-optimization-squashfs/merged/live'
        self.archive = self.state / 'game.sqfs'
        self.lower, self.upper, self.work, self.merged = (self.state / name for name in ('lower', 'upper', 'work', 'merged'))
        self.old = self.state / 'before'
        self.restored = self.state / 'restored'
        self.metadata = self.state / 'target.json'

    @property
    def active(self):
        return self.public.is_symlink() and os.readlink(self.public) == self.link

    def validate_state(self):
        info = self.state.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError('Unrecognized compression state directory; do not remove it before inspecting backups.')
        for path in (self.lower, self.upper, self.work, self.merged, self.archive, self.metadata):
            if path.is_symlink():
                raise ValueError(f'Unexpected symlink in compression state: {path.name}')

    def status(self):
        tools = executable_status(TOOLS)
        if self.archive_ref:
            del tools["mksquashfs"]
            tools["flatpak"] = shutil.which("flatpak") or ""
        missing = [name for name, path in tools.items() if not path]
        fuse_access = os.access("/dev/fuse", os.R_OK | os.W_OK)
        state = 'plain'
        target = ''
        if self.active or self.state.exists() or self.state.is_symlink():
            self.validate_state()
            if self.metadata.exists():
                target = json.loads(self.metadata.read_text())['game']
            if self.active:
                state = 'mounted' if mounted(self.merged, 'fuse.fuse-overlayfs') and (self.merged / 'live').is_dir() else 'offline'
            else:
                state = 'recovery' if not self.restored.is_symlink() else 'restored'
        supported = self.fs in VERIFIED_FILESYSTEMS
        if state != "plain" and self.fs == "xfs":
            supported = True  # Preserve recovery for libraries made with earlier builds.
        reason = ""
        if state == "plain" and self.public.is_symlink():
            reason = "steamapps-symlink"
        elif state == "plain" and self.game.is_dir():
            device = self.root.stat().st_dev
            if any(path.stat().st_dev != device for path in (self.public, self.game.parent, self.game)):
                reason = "nested-filesystem"
            elif self.game.is_symlink() or self.game.parent.is_symlink():
                reason = "game-symlink"
        return dict(supported=supported, filesystem=self.fs, missing=missing,
                    fuseAccess=fuse_access, state=state, target=target, reason=reason)

    def archive_command(self):
        if not self.archive_ref:
            return ["mksquashfs"]
        return ["flatpak", "run", f"--commit={self.archive_commit}",
                f"--filesystem={self.state}:rw", "--unshare=network",
                "--command=mksquashfs", self.archive_ref]

    def mount(self):
        if not mounted(self.lower, 'fuse.squashfuse'):
            if mounted(self.merged, 'fuse.fuse-overlayfs'):
                fuse('fusermount3', '-u', self.merged)
            fuse('squashfuse', self.archive, self.lower)
        if not mounted(self.merged, 'fuse.fuse-overlayfs'):
            if (self.merged / 'live').exists():
                raise ValueError('Unexpected files beneath the overlay mountpoint.')
            fuse('fuse-overlayfs', '-o', f'lowerdir={self.lower},upperdir={self.upper},workdir={self.work}', self.merged)
        if not mounted(self.merged, 'fuse.fuse-overlayfs') or not (self.merged / 'live/common').is_dir():
            raise ValueError('Could not verify the library mount.')

    def unmount(self):
        for path, kind in ((self.merged, 'fuse.fuse-overlayfs'), (self.lower, 'fuse.squashfuse')):
            if mounted(path, kind):
                fuse('fusermount3', '-u', path)

    def compress(self):
        if self.state.exists() or self.public.is_symlink() or self.public.resolve(strict=True) != self.public:
            raise ValueError('Library is not a plain, unmanaged Steam directory.')
        common = self.public / 'common'
        game = common / self.game.name
        if common.is_symlink() or game.is_symlink() or not game.is_dir():
            raise ValueError('The selected game must be a regular Steam installation directory.')
        device = self.root.stat().st_dev
        for base, directories, _files in os.walk(self.public, followlinks=False):
            for name in directories:
                item = Path(base) / name
                if not item.is_symlink() and item.stat().st_dev != device:
                    raise ValueError('Nested filesystems inside the Steam library are unsupported.')
        expected = manifest(self.public)
        usage = int(run('du', '-sb', '--', self.public).split()[0])
        if shutil.disk_usage(self.root).free < usage * 2 + 16 * 1024**2:
            raise ValueError('Not enough free space for the archive, verification and recovery copy.')
        self.state.mkdir(mode=0o700)
        try:
            self.metadata.write_text(json.dumps({'game': self.game.name}))
            for folder in (self.lower, self.upper, self.work, self.merged):
                folder.mkdir()
            source = self.state / 'source'
            (source / 'live/common').mkdir(parents=True)
            copy(game, source / 'live/common' / self.game.name)
            run(*self.archive_command(), source, self.archive, '-noappend', '-comp', 'zstd', '-processors', '2', '-no-progress', '-quiet', '-exit-on-error')
            shutil.rmtree(source)
            live = self.upper / 'live'
            live.mkdir()
            (live / 'common').mkdir()
            for item in self.public.iterdir():
                if item.name != 'common':
                    copy(item, live / item.name)
            for item in common.iterdir():
                if item.name != self.game.name:
                    copy(item, live / 'common' / item.name)
            shutil.copystat(common, live / 'common')
            shutil.copystat(self.public, live)
            self.mount()
            if manifest(self.merged / 'live') != expected or manifest(self.public) != expected:
                raise ValueError('Mounted view differs from the original; no cutover was performed.')
            require_idle()
            self.old.symlink_to(self.link)
            run('sync', '-f', self.state)
            exchange(self.public, self.old)
        except Exception:
            if not self.public.is_symlink():
                self.unmount()
                shutil.rmtree(self.state)
            raise

    def restore(self):
        if not self.active:
            raise ValueError('No active compressed library to restore.')
        self.mount()
        if self.restored.exists() or self.restored.is_symlink():
            raise ValueError('An earlier restore stage exists; keep the data and inspect it before retrying.')
        usage = int(run('du', '-sb', '--', self.public.resolve(strict=True)).split()[0])
        if shutil.disk_usage(self.root).free < usage + 16 * 1024**2:
            raise ValueError('Not enough free space to restore the merged library.')
        expected = manifest(self.public)
        try:
            copy(self.public.resolve(strict=True), self.restored)
            if manifest(self.restored) != expected or manifest(self.public) != expected:
                raise ValueError('Restore readback differs from the merged library.')
            require_idle()
            run('sync', '-f', self.state)
            exchange(self.public, self.restored)
        except Exception:
            if self.public.is_symlink() and self.restored.is_dir() and not self.restored.is_symlink():
                shutil.rmtree(self.restored)
            raise
        self.unmount()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'compress', 'remount', 'restore', 'tools'))
    parser.add_argument("game", nargs="?")
    parser.add_argument("--archive-ref", default="")
    parser.add_argument("--archive-commit", default="")
    args = parser.parse_args()
    if args.action == "tools":
        print(json.dumps({"tools": executable_status((*TOOLS, "btrfs", "compsize", "pkexec", "findmnt", "python3")),
                          "fuseAccess": os.access("/dev/fuse", os.R_OK | os.W_OK)}))
        return 0
    if not args.game:
        parser.error("game is required for library operations")
    try:
        library = Library(args.game, args.archive_ref, args.archive_commit)
        if args.action != 'status':
            lock_path = library.root / '.game-optimization-squashfs.lock'
            with os.fdopen(os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), 'r+') as lock:
                if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
                    raise ValueError('Invalid library lock.')
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                status = library.status()
                if not status["supported"]:
                    raise ValueError(f'The writable library workflow is unverified on {library.fs}.')
                if status["missing"]:
                    raise ValueError("Missing host tools: " + ", ".join(status["missing"]))
                if not status["fuseAccess"]:
                    raise ValueError("The host user cannot access /dev/fuse.")
                if args.action == "compress" and status["reason"]:
                    raise ValueError(f'Unsupported Steam library layout: {status["reason"]}')
                require_idle()
                if args.action == 'remount':
                    if not library.active:
                        raise ValueError('No active compressed library to mount.')
                    library.mount()
                else:
                    getattr(library, args.action)()
        print(json.dumps(library.status()), flush=True)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({'error': (getattr(error, 'output', None) or str(error))[-1500:]}), flush=True)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())