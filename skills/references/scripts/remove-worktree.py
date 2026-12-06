#!/usr/bin/env python3
"""Remove finished Git worktrees without losing a commit, a file, or a linked directory.

  remove-worktree.py --repository <checkout> [--target <branch>] [--force] <worktree>...
  remove-worktree.py --repository <checkout> --target <branch> --all --idle-hours <hours>

A named worktree is removed when it is unlocked, has no merge, rebase, cherry-pick or revert
in progress, and holds no uncommitted or untracked file. --force removes it with such files.
A HEAD that no branch carries first gets the branch archive/<worktree folder name>, or
archive/<worktree folder name>-2, -3 and so on when that name holds another commit.
With --all, a worktree also needs a HEAD that the target branch contains and no Git
activity within --idle-hours.

Nested worktrees of the same repository go first, with the same checks and archive rule.
The script keeps the outer worktree if it cannot remove a nested worktree.
It keeps an independent checkout unless --force is given. --force deletes it with its
whole history. An independent checkout with linked worktree metadata stays even under
--force. The script runs no Git command in an independent checkout.
Git trusts each checkout path only for the command that uses it.

Removal never follows a link. On Windows, `git worktree remove` and a recursive delete can
walk through a directory junction and delete the files behind it. This script instead:

  1. refuses a worktree whose path goes through a link,
  2. walks the tree with lstat and skips links and unreadable entries. After the keep checks
     and nested removals, it tries to restore access to unreadable entries on Windows.
     Only a local Codex sandbox account's entries qualify,
  3. records every file and directory below each external link target without following links.
     A target already missing at this point, such as a folder in a worktree that an earlier
     entry of the same run removed, is reported under missing_link_targets, and its link is
     unlinked like any other,
  4. unlinks every link, then walks again and stops if one remains,
  5. checks HEAD and the uncommitted files again, and keeps the tree when either changed,
  6. deletes the tree bottom-up, checks each directory again before it deletes the
     directory's entries, and deletes the worktree's .git last. A delete that another
     process blocks for a moment, such as a sync client that holds a new file open, is
     tried again for about three seconds. The waits for one tree stop after 30 seconds in
     all, and then each blocked delete fails at once,
  7. stops, after unlinking, before deleting files and after the delete, when an entry
     recorded below an external link target is gone or has another kind, or when a target
     cannot be checked. An entry that another process adds, or a file it rewrites, does not
     count, because a removal that followed a link would only delete. On Windows, a rename
     that changes only letter case does not count either,
  8. archives uncarried HEADs from prunable registrations within the selected trees,
     then runs `git worktree prune`.

Before the first delete, the script writes the file remove-worktree-started in the worktree's
Git directory. A run that fails part way leaves .git and that file in place, so Git still
knows the checkout and a later run can finish the removal. While the file exists, a tracked
file deleted from disk, with the index still matching HEAD, counts as clean. A deletion
staged in the index never does, because the file can still be on disk as an ignored file.

With --target, the worktree's branch is then deleted with `git branch -d`, which keeps a
branch that is not merged.

--dry-run reports every decision without changing anything.
It reports any access repair that would be needed and leaves the entry unread.
The JSON report includes nested removals, checkout paths trusted by Git, and access repairs.
Exit status: 0 when nothing failed, 1 when a removal failed, 2 for a usage or Git error.
"""

from __future__ import annotations

import argparse
import base64
import errno
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Collection, Iterable, Sequence

# A Windows reparse tag with this bit set names another path: a symbolic link, a directory
# junction or a volume mount point. Other reparse points, such as cloud placeholders, are
# ordinary files or directories.
NAME_SURROGATE = 0x20000000
# The waits between tries of a delete that another process blocks. They total 3.1 seconds.
RETRY_DELAYS = (0.1, 0.2, 0.4, 0.8, 1.6)
# The seconds of waiting that one tree's removal may spend on all its blocked deletes.
RETRY_BUDGET = 30.0
# The file in a worktree's Git directory that shows a removal started deleting the tree.
STARTED = "remove-worktree-started"
# Windows reports a sharing violation as EACCES and a folder that holds a file with a pending
# delete as ENOTEMPTY. POSIX reports a busy file as EBUSY and a held one as EPERM.
TRANSIENT = frozenset((errno.EACCES, errno.EPERM, errno.EBUSY, errno.ENOTEMPTY))
IN_PROGRESS = ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
WINDOWS = os.name == "nt"


class Refused(RuntimeError):
    """The removal stopped before it could lose data."""


class Kept(Refused):
    """The worktree needs attention before removal."""


def git_path(path: str) -> str:
    return os.path.abspath(path).replace(os.sep, "/")


def git(directory: str, *arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "--no-optional-locks", "-c", f"safe.directory={git_path(directory)}",
         "-c", "core.fsmonitor=false",
         "-C", directory, *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(arguments)} failed: {result.stderr.strip()}")
    return result


def same_path(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def inside(path: str, root: str) -> bool:
    path, root = same_path(path), same_path(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def descendant(path: str, root: str) -> bool:
    return path_key(path).startswith(path_key(root).rstrip(os.sep) + os.sep)


def powershell_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def windows_query(script: str, cwd: str, codex: str | None = None) -> str:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    command = ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    if codex:
        command = [codex, "sandbox", "--", *command]
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def windows_owner(path: str, codex: str | None = None) -> str:
    script = f"$ErrorActionPreference = 'Stop'; (Get-Acl -LiteralPath {powershell_quote(path)}).Owner"
    return windows_query(script, os.path.dirname(path), codex)


def windows_sid(cwd: str) -> str:
    return windows_query("[Security.Principal.WindowsIdentity]::GetCurrent().User.Value", cwd)


class Access:
    def __init__(self, root: str, dry_run: bool, repairs: list[dict]) -> None:
        self.root = root
        self.dry_run = dry_run
        self.repairs = repairs

    def read(self, operation: Callable, path: str, *, repair: bool = True):
        try:
            return operation(path)
        except PermissionError:
            if not WINDOWS or not descendant(path, self.root):
                raise
            if not repair:
                return None
            self.repair(path)
            try:
                return operation(path)
            except PermissionError as error:
                repair = self.repairs[-1]
                repair["action"] = "failed"
                raise Kept(self.reason(repair, "access is still denied")) from error

    @staticmethod
    def reason(repair: dict, detail: str) -> str:
        detail = detail[:1].upper() + detail[1:]
        return (f"cannot read {repair['path']} (owner {repair['owner']}). {detail}. "
                f"Run as the owner in PowerShell from {powershell_quote(repair['cwd'])}.\n"
                f"{repair['command']}")

    def repair(self, path: str) -> None:
        path = os.path.normpath(path)
        for repair in self.repairs:
            if path_key(repair["path"]) == path_key(path):
                repair["action"] = "failed"
                raise Kept(self.reason(repair, "access is still denied"))
        parent = os.path.dirname(path)
        codex = shutil.which("codex")
        owner = windows_owner(path)
        if not owner and codex:
            # An owner-only ACL can also prevent reading the owner.
            owner = windows_owner(path, codex)
        machine, _, account = owner.partition("\\")
        sandbox_owner = (machine.casefold() == os.environ.get("COMPUTERNAME", "").casefold()
                         and account.casefold().startswith("codexsandbox"))
        sid = windows_sid(parent)
        # Grant on this entry. The walk handles any child that still denies access.
        grant = ["icacls", path, "/grant", f"*{sid}:(OI)(CI)F", "/C", "/L", "/Q"]
        command = "icacls " + " ".join(powershell_quote(arg) for arg in grant[1:])
        repair = {"path": path, "owner": owner or "unknown", "command": command,
                  "cwd": parent, "action": "kept"}
        self.repairs.append(repair)
        if sandbox_owner:
            repair["command"] = "codex sandbox '--' " + command
        if not sid:
            raise Kept(f"cannot read {path} (owner {repair['owner']}). Cannot read your Windows SID.")
        if not sandbox_owner:
            raise Kept(self.reason(repair, "the owner is unknown"
                                           if not owner else "the owner is outside the local Codex sandbox"))
        if not codex:
            raise Kept(self.reason(repair, "codex is missing from PATH"))
        if self.dry_run:
            repair["action"] = "would grant"
            raise Kept(self.reason(repair, "dry run stopped at unreadable content"))
        try:
            result = subprocess.run([codex, "sandbox", "--", *grant], cwd=parent,
                                    capture_output=True, text=True)
        except OSError as error:
            repair["action"] = "failed"
            raise Kept(self.reason(repair, str(error))) from error
        if result.returncode != 0:
            repair["action"] = "failed"
            raise Kept(self.reason(repair, "the access grant failed"))
        repair["action"] = "granted"


def registered_worktrees(repository: str) -> list[dict]:
    entries: list[dict] = []
    for line in git(repository, "worktree", "list", "--porcelain").stdout.splitlines():
        field, _, value = line.partition(" ")
        if field == "worktree":
            entries.append(
                {"path": value, "head": None, "branch": None, "locked": False, "prunable": False}
            )
        elif entries and field == "HEAD":
            entries[-1]["head"] = value
        elif entries and field == "branch":
            entries[-1]["branch"] = value.removeprefix("refs/heads/")
        elif entries and field in ("locked", "prunable"):
            entries[-1][field] = True
    return entries


def is_link(info: os.stat_result) -> bool:
    if stat.S_ISLNK(info.st_mode):
        return True
    return bool(getattr(info, "st_reparse_tag", 0) & NAME_SURROGATE)


def identity(info: os.stat_result) -> tuple[int, int]:
    return info.st_dev, info.st_ino


def check_root(root: str) -> os.stat_result:
    """Return the worktree root's lstat result, or stop when its path goes through a link."""
    try:
        info = os.lstat(root)
    except OSError as error:
        raise Refused(f"cannot read {root}: {error}") from error
    if is_link(info):
        raise Refused(f"{root} is a link, and removing through it would delete the files it points at")
    if same_path(root) != path_key(root):
        raise Refused(f"the path to {root} goes through a link")
    if not stat.S_ISDIR(info.st_mode):
        raise Refused(f"{root} is not a directory")
    return info


class Scan:
    """What one walk found under a root. Directories come parent first, the root first of all."""

    def __init__(self) -> None:
        self.links: list[str] = []
        self.directories: list[str] = []
        self.identities: dict[str, tuple[int, int]] = {}
        self.files: dict[str, list[str]] = {}
        self.markers: dict[str, str] = {}
        self.unreadable = False


def walk(root: str, access: Access, skip: set[str] = frozenset(), *, repair: bool = True) -> Scan:
    """Record entries under root without entering links or the listed worktrees."""
    info = check_root(root)
    scan = Scan()
    scan.directories.append(root)
    scan.identities[root] = identity(info)
    pending = [(root, False)]
    while pending:
        directory, in_metadata = pending.pop()
        confirm_directory(directory, scan.identities[directory])
        try:
            names = access.read(os.listdir, directory, repair=repair)
        except OSError as error:
            raise Refused(f"cannot read {directory}: {error}") from error
        if names is None:
            scan.unreadable = True
            continue
        files = scan.files.setdefault(directory, [])
        for name in sorted(names):
            path = os.path.join(directory, name)
            marker = not in_metadata and name.casefold() == ".git"
            try:
                entry = access.read(os.lstat, path, repair=repair)
            except OSError as error:
                raise Refused(f"cannot read {path}: {error}") from error
            if entry is None:
                scan.unreadable = True
                continue
            if marker:
                if is_link(entry) or directory in scan.markers:
                    raise Refused(f"cannot check Git files at {path}")
                scan.markers[directory] = path
            if is_link(entry):
                scan.links.append(path)
            elif stat.S_ISDIR(entry.st_mode):
                if entry.st_dev != info.st_dev:
                    raise Refused(f"{path} is a mount point")
                scan.directories.append(path)
                scan.identities[path] = identity(entry)
                if path_key(path) not in skip:
                    pending.append((path, in_metadata or marker))
            else:
                files.append(name)
    scan.links.sort()
    return scan


def target_state(path: str) -> set[tuple[str, str]]:
    """Record the relative path and kind of every entry below a linked target without following links.

    Paths are compared in the platform's letter case, so on Windows a rename that changes only case
    keeps the entry. An entry that disappears while the walk reads it is left out. The target itself
    must still exist.
    """
    entries: set[tuple[str, str]] = set()
    pending = [(path, "")]
    while pending:
        current, relative = pending.pop()
        try:
            info = os.lstat(current)
        except FileNotFoundError as error:
            if not relative:
                raise Refused(f"linked target {path} is gone") from error
            continue
        except OSError as error:
            raise Refused(f"cannot read linked target {current}: {error}") from error
        kind = "link" if is_link(info) else "dir" if stat.S_ISDIR(info.st_mode) else "file"
        if kind != "dir":
            entries.add((os.path.normcase(relative), kind))
            continue
        try:
            with os.scandir(current) as listing:
                names = [entry.name for entry in listing]
        except FileNotFoundError as error:
            if not relative:
                raise Refused(f"linked target {path} is gone") from error
            continue
        except OSError as error:
            raise Refused(f"cannot read linked target {current}: {error}") from error
        entries.add((os.path.normcase(relative), kind))
        pending.extend((os.path.join(current, name), os.path.join(relative, name)) for name in names)
    return entries


def external_targets(root: str, links: list[str]) -> tuple[list[str], list[str]]:
    """Split the targets of links outside root into those present and those already missing.

    Only a target that does not exist counts as missing. Any other error reading a target
    stops the removal.
    """
    present: list[str] = []
    missing: list[str] = []
    for link in links:
        target = os.path.realpath(link)
        if inside(target, root) or target in present or target in missing:
            continue
        try:
            os.lstat(target)
        except FileNotFoundError:
            missing.append(target)
            continue
        except OSError as error:
            raise Refused(f"cannot read linked target {target}: {error}") from error
        present.append(target)
    return present, missing


def snapshot_targets(root: str, links: list[str]) -> tuple[dict[str, set[tuple[str, str]]], list[str]]:
    present, missing = external_targets(root, links)
    return {target: target_state(target) for target in present}, missing


def unlink(link: str) -> None:
    """Remove a link and never what it points at."""
    try:
        os.unlink(link)
    except (IsADirectoryError, PermissionError):
        os.rmdir(link)


def delete_file(path: str) -> None:
    try:
        os.unlink(path)
    except PermissionError:
        os.chmod(path, stat.S_IWRITE)
        os.unlink(path)


class Waits:
    """The seconds of waiting left for one tree's removal."""

    def __init__(self, seconds: float = RETRY_BUDGET) -> None:
        self.left = seconds


def retried(action: Callable[[str], None], path: str, waits: Waits) -> None:
    """Run a delete, and try again while another process blocks it for a moment.

    Each wait comes out of waits. When none is left, a blocked delete fails at once.
    """
    for delay in RETRY_DELAYS:
        try:
            return action(path)
        except OSError as error:
            if error.errno not in TRANSIENT or waits.left <= 0:
                raise
        delay = min(delay, waits.left)
        waits.left -= delay
        time.sleep(delay)
    return action(path)


def check_targets(targets: dict[str, set[tuple[str, str]]], when: str) -> None:
    """Stop when an entry recorded below a linked target is gone or changed its kind."""
    for target, before in targets.items():
        lost = sorted(relative for relative, _ in before - target_state(target))
        if lost:
            shown = ", ".join(lost[:5]) + (f" and {len(lost) - 5} more" if len(lost) > 5 else "")
            raise Refused(f"linked target {target} lost entries {when}: {shown}")


def confirm_directory(directory: str, expected: tuple[int, int]) -> None:
    """Stop when a directory the walk recorded is now a link or another directory."""
    try:
        info = os.lstat(directory)
    except OSError as error:
        raise Refused(f"cannot read {directory}: {error}") from error
    if is_link(info) or not stat.S_ISDIR(info.st_mode) or identity(info) != expected:
        raise Refused(f"{directory} changed during removal and can now lead outside the worktree")


def confirm_path(root: str, path: str, scan: Scan) -> None:
    directories = [path]
    while path != root:
        path = os.path.dirname(path)
        if path not in scan.identities:
            raise Refused(f"cannot confirm the path to {directories[0]}")
        directories.append(path)
    for directory in reversed(directories):
        confirm_directory(directory, scan.identities[directory])


def delete_contents(root: str, scan: Scan, waits: Waits) -> None:
    """Delete the scanned tree bottom-up, with the worktree's .git last."""
    marker_names = scan.files.get(root, ()) + [
        os.path.basename(path)
        for path in scan.directories
        if os.path.dirname(path) == root and os.path.basename(path).casefold() == ".git"
    ]
    marker_name = ".git" if ".git" in marker_names else next(
        (name for name in marker_names if name.casefold() == ".git"), ".git"
    )
    marker = os.path.join(root, marker_name)

    def clear(directory: str, keep: tuple[str, ...] = ()) -> None:
        confirm_directory(directory, scan.identities[directory])
        for name in scan.files.get(directory, ()):
            if name not in keep:
                retried(delete_file, os.path.join(directory, name), waits)

    def in_marker(path: str) -> bool:
        return path == marker or path.startswith(marker + os.sep)

    below = [directory for directory in reversed(scan.directories) if directory != root]
    for directory in [path for path in below if not in_marker(path)]:
        clear(directory)
        retried(os.rmdir, directory, waits)
    clear(root, keep=(os.path.basename(marker),))
    for directory in [path for path in below if in_marker(path)]:
        clear(directory)
        retried(os.rmdir, directory, waits)
    if os.path.basename(marker) in scan.files.get(root, ()):
        confirm_directory(root, scan.identities[root])
        retried(delete_file, marker, waits)
    retried(os.rmdir, root, waits)


def delete_tree(root: str, access: Access, first: Scan,
                before_delete: Callable[[Scan], None]) -> dict:
    """Unlink every link under root, then delete root without following anything.

    before_delete runs after the links are gone and before the first file is deleted. It
    receives the scan, and it stops the removal by raising.
    """
    targets, missing = snapshot_targets(root, first.links)
    waits = Waits()
    for link in first.links:
        confirm_path(root, os.path.dirname(link), first)
        retried(unlink, link, waits)
    try:
        scan = walk(root, access)
        if scan.links:
            raise Refused("a link survived unlinking: " + ", ".join(scan.links))
        check_targets(targets, "after unlinking")
        before_delete(scan)
    except Kept as error:
        if not first.links:
            raise
        raise Refused(f"{error}, so the tree was kept without its dependency links") from error
    check_targets(targets, "before deleting files")
    delete_contents(root, scan, waits)
    check_targets(targets, "after the delete")
    return {
        "links": first.links,
        "link_targets": {target: len(entries) for target, entries in targets.items()},
        "missing_link_targets": missing,
    }


def changed_paths(path: str, ignored: set[str] = frozenset(),
                  scratch: set[str] = frozenset()) -> list[tuple[str, str]]:
    """Return changed paths, excluding removed links and untracked nested checkouts."""
    fields = git(path, "status", "--porcelain", "-z", "--untracked-files=all",
                 "--ignore-submodules=all").stdout.split("\0")
    changed: list[tuple[str, str]] = []
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        if not field:
            continue
        if field[0] in "RC":
            index += 1
        name = field[3:]
        code = field[:2]
        if name.rstrip("/") in ignored:
            continue
        if code == "??" and any(name.rstrip("/") == root or name.startswith(root + "/") for root in scratch):
            continue
        changed.append((code, name))
    return changed


def unsaved_paths(path: str, git_dir: str, ignored: set[str] = frozenset(),
                  scratch: set[str] = frozenset()) -> list[str]:
    """Return the changed paths in a worktree that removing it would lose.

    A removal that stopped part way leaves tracked files deleted from disk, and leaves the
    STARTED file in git_dir. While that file exists and every change is such a deletion,
    nothing is returned. The removal archived an unbranched HEAD before it deleted anything,
    so a branch holds each deleted file.
    """
    changed = changed_paths(path, ignored, scratch)
    finishing = os.path.exists(os.path.join(git_dir, STARTED))
    if changed and not (finishing and all(code == " D" for code, _ in changed)):
        return [name for _, name in changed]
    # Status skips submodules entirely. Check the index and missing paths without entering them.
    staged = git(path, "diff-index", "--cached", "--name-only", "-z", "--no-renames",
                 "--ignore-submodules=dirty", "HEAD", "--").stdout.split("\0")
    unsaved = [name for name in staged if name and name not in ignored]
    if unsaved or finishing:
        return unsaved
    deleted = git(path, "ls-files", "--deleted", "-z").stdout.split("\0")
    return [name for name in deleted if name and name not in ignored]


def last_activity(git_dir: str) -> float:
    """Return when Git last moved HEAD or wrote the index in this worktree.

    Git maintenance can rewrite logs/HEAD for every worktree at once, so that file's time
    shows nothing. The time recorded in its newest entry shows the last HEAD move.
    """
    paths = [os.path.join(git_dir, name) for name in ("HEAD", "index", "ORIG_HEAD", "FETCH_HEAD")]
    times = [os.path.getmtime(path) for path in paths if os.path.exists(path)]
    try:
        with open(os.path.join(git_dir, "logs", "HEAD"), encoding="utf-8", errors="replace") as log:
            entries = log.read().splitlines()
        if entries:
            times.append(float(entries[-1].split("\t", 1)[0].split()[-2]))
    except (OSError, ValueError, IndexError):
        pass
    return max(times, default=0.0)


def archive_name(repository: str, entry: dict, reserved: set[str] = frozenset()) -> str:
    base = "archive/" + os.path.basename(os.path.normpath(entry["path"]))
    name, number = base, 1
    while name in reserved or git(
        repository, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}", check=False
    ).returncode == 0:
        number += 1
        name = f"{base}-{number}"
    return name


def nested_worktrees(entries: list[dict], root: str) -> list[dict]:
    descendants = [entry for entry in entries if not entry["prunable"] and descendant(entry["path"], root)]
    children: list[dict] = []
    for entry in sorted(descendants, key=lambda item: path_key(item["path"])):
        if not any(descendant(entry["path"], child["path"]) for child in children):
            children.append(entry)
    return children


def relative_paths(paths: Iterable[str], root: str) -> set[str]:
    return {os.path.relpath(path, root).replace(os.sep, "/") for path in paths if descendant(path, root)}


def check_repositories(root: str, scan: Scan, record: dict, force: bool, independent: bool) -> None:
    for path, marker in scan.markers.items():
        if path == root and not independent:
            continue
        item = record["nested_repositories"].setdefault(path, {"action": "kept"})
        worktrees = os.path.join(marker, "worktrees")
        metadata = path_key(worktrees)
        if (any(files and path_key(directory) == metadata for directory, files in scan.files.items())
                or any(path_key(os.path.dirname(directory)) == metadata for directory in scan.directories)
                or any(metadata in (path_key(link), path_key(os.path.dirname(link))) for link in scan.links)):
            raise Kept(f"the independent Git checkout at {path} has linked worktree metadata at {worktrees}")
        if not force:
            raise Kept(f"there is an independent Git checkout at {path}. "
                       "--force deletes it with its whole history")
        item["forced"] = True


def missing_worktree(path: str) -> bool:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    return False


def check_worktree_marker(path: str, common_dir: str, scan: Scan, independent: bool) -> None:
    marker = scan.markers.get(path)
    if not marker:
        raise Kept(f"cannot find the Git files at {path}")
    confirm_directory(path, scan.identities[path])
    if independent and marker in scan.identities:
        confirm_directory(marker, scan.identities[marker])
        return
    if stat.S_ISREG(os.lstat(marker).st_mode):
        with open(marker, encoding="utf-8", errors="surrogateescape") as file:
            pointer = file.read().strip()
        if pointer.startswith("gitdir: "):
            git_dir = os.path.join(path, pointer.removeprefix("gitdir: "))
            if os.path.dirname(same_path(git_dir)) == same_path(os.path.join(common_dir, "worktrees")):
                return
    raise Kept(f"{path} no longer points to a worktree of this repository")


def keep_reason(repository: str, arguments: argparse.Namespace, entry: dict, git_dir: str,
                scratch: set[str]) -> str | None:
    path = entry["path"]
    if arguments.idle_hours is not None:
        idle = (time.time() - last_activity(git_dir)) / 3600
        if idle < arguments.idle_hours:
            return f"Git touched it {idle:.1f} hours ago"
    busy = [name for name in IN_PROGRESS if os.path.exists(os.path.join(git_dir, name))]
    if busy:
        return "an operation is in progress: " + ", ".join(busy)
    head = entry["head"]
    if arguments.all:
        if git(repository, "merge-base", "--is-ancestor", head, arguments.target, check=False).returncode:
            return f"{arguments.target} does not contain its HEAD"
    elif not carried(repository, head):
        name = archive_name(repository, entry)
        if git(repository, "check-ref-format", "--branch", name, check=False).returncode:
            return f"its HEAD is on no branch, and {name} is not a valid branch name"
    if not arguments.force:
        changed = unsaved_paths(path, git_dir, scratch=scratch)
        if changed:
            return "it holds uncommitted or untracked files: " + ", ".join(changed)
    return None


def carried(repository: str, head: str) -> bool:
    return bool(git(repository, "branch", "--contains", head, "--format=%(refname:short)").stdout.strip())


def archive_head(repository: str, entry: dict, reserved: set[str] | None = None) -> str | None:
    if not entry["head"] or carried(repository, entry["head"]):
        return None
    name = archive_name(repository, entry, reserved if reserved is not None else frozenset())
    if reserved is None:
        git(repository, "branch", name, entry["head"])
    else:
        reserved.add(name)
    return name


def archive_prunable(repository: str, entries: list[dict], roots: set[str],
                     reserved: set[str] | None = None, previewed: Collection[str] = ()) -> dict[str, str]:
    archives = {}
    for entry in entries:
        path = entry["path"]
        if entry["prunable"] and path not in previewed and (
            path_key(path) in roots or any(descendant(path, root) for root in roots)
        ):
            name = archive_head(repository, entry, reserved)
            if name:
                archives[path] = name
    return archives


def remove(repository: str, common_dir: str, arguments: argparse.Namespace, entry: dict, record: dict,
           git_dir: str | None, access: Access, scan: Scan, roots: set[str]) -> None:
    path = entry["path"]
    independent = git_dir is None
    name = archive_head(repository, entry)
    if name:
        record["archived_as"] = name

    def unchanged(after: Scan) -> None:
        kept = "so the tree was kept without its dependency links"
        check_repositories(path, after, record, arguments.force, independent)
        if scan.markers != after.markers or any(
            not missing_worktree(child["path"])
            for child in nested_worktrees(registered_worktrees(repository), path)
        ):
            raise Refused(f"the Git checkouts inside {path} changed during removal, {kept}")
        check_worktree_marker(path, common_dir, after, independent)
        replaced = [link for link in scan.links if os.path.lexists(link)]
        if replaced:
            raise Refused(f"{', '.join(replaced)} reappeared during removal, {kept}")
        if git_dir is None:
            return
        head = git(path, "rev-parse", "HEAD").stdout.strip()
        if head != entry["head"]:
            raise Refused(f"its HEAD moved to {head} during removal, {kept}")
        if not arguments.force:
            changed = unsaved_paths(path, git_dir, relative_paths(scan.links, path))
            if changed:
                raise Refused(f"{', '.join(changed)} changed during removal, {kept}")
        with open(os.path.join(git_dir, STARTED), "w", encoding="utf-8") as started:
            started.write(entry["head"] + "\n")

    record.update(delete_tree(path, access, scan, unchanged))
    for item in record["nested_repositories"].values():
        item["action"] = "removed"
    # Prune covers every registration. Archive selected descendants even when a sibling
    # or a separately named worktree finishes first.
    archives = archive_prunable(repository, registered_worktrees(repository), roots)
    if archives:
        record["prunable_archives"] = archives
    git(repository, "worktree", "prune")
    if not independent and any(path_key(item["path"]) == path_key(path)
                               for item in registered_worktrees(repository)):
        raise Refused(f"git worktree prune left {path} registered")
    record["action"] = "removed"
    if not independent and arguments.target and entry["branch"] and entry["branch"] != arguments.target:
        deleted = git(repository, "branch", "-d", entry["branch"], check=False)
        record["branch_result"] = "deleted" if deleted.returncode == 0 else "kept, not merged"


def process(repository: str, common_dir: str, arguments: argparse.Namespace, entry: dict,
            entries: list[dict], processed: dict[str, dict], roots: set[str]) -> dict:
    path = entry["path"]
    key = path_key(path)
    if key in processed:
        return processed[key]
    record = {"path": path, "branch": entry["branch"], "nested_worktrees": [],
              "nested_repositories": {}, "access_repairs": [], "safe_directories": [git_path(repository)]}
    processed[key] = record
    access = Access(path, arguments.dry_run, record["access_repairs"])
    removing = False
    try:
        if not os.path.lexists(path):
            raise Kept("its directory is missing, so git worktree prune owns it")
        children = nested_worktrees(entries, path)
        child_paths = [os.path.normpath(child["path"]) for child in children]
        skip = {path_key(child) for child in child_paths}
        scan = walk(path, access, skip, repair=False)
        independent = scan.markers.get(path) in scan.identities
        git_dir = None
        scratch = relative_paths(child_paths, path)
        if not independent:
            if entry["prunable"]:
                raise Kept("its directory is missing, so git worktree prune owns it")
            if entry["locked"]:
                raise Kept("it is locked")
            if not entry["head"]:
                raise Kept("it has no HEAD commit")
        check_worktree_marker(path, common_dir, scan, independent)
        check_repositories(path, scan, record, arguments.force, independent)
        if not independent:
            record["safe_directories"].append(git_path(path))
            git_dir, common = git(path, "rev-parse", "--path-format=absolute", "--absolute-git-dir",
                                 "--git-common-dir").stdout.splitlines()
            if path_key(common) != path_key(common_dir):
                raise Kept(f"{path} belongs to another repository")
            reason = keep_reason(repository, arguments, entry, git_dir, scratch)
            if reason:
                raise Kept(reason)
        found = {path_key(directory): directory for directory in scan.identities}
        for child in children:
            child_path = child["path"]
            child_key = path_key(child_path)
            result = processed.get(child_key)
            if not result or result["action"] != "removed":
                directory = found.get(child_key)
                if directory:
                    confirm_path(path, directory, scan)
                elif not any(child_key == path_key(link) or descendant(child_path, link)
                             for link in scan.links) and missing_worktree(child_path):
                    continue
                else:
                    raise Kept(f"cannot reach the nested worktree at {child_path} without following a link")
                result = process(repository, common_dir, arguments, child, entries, processed, roots)
            record["nested_worktrees"].append(result)
            if result["action"] not in ("removed", "would remove"):
                raise Kept(f"the nested worktree at {result['path']} was kept. {result['reason']}")
        repair = scan.unreadable
        if repair:
            snapshot_targets(path, scan.links)
        if repair or (children and not arguments.dry_run):
            scan = walk(path, access, skip if arguments.dry_run else frozenset(), repair=repair)
            check_worktree_marker(path, common_dir, scan, independent)
            check_repositories(path, scan, record, arguments.force, independent)
            if scan.unreadable:
                raise Kept(f"content inside {path} became unreadable during removal")
            if repair and git_dir is not None:
                reason = keep_reason(repository, arguments, entry, git_dir, scratch)
                if reason:
                    raise Kept(reason)
        if arguments.dry_run:
            _, missing = snapshot_targets(path, scan.links)
            record.update(action="would remove", links=scan.links, missing_link_targets=missing)
            for item in record["nested_repositories"].values():
                item["action"] = "would remove"
            previewed = {path: name for item in processed.values()
                         for path, name in item.get("prunable_archives", {}).items()}
            reserved = set(previewed.values())
            reserved.update(item["would_archive_as"] for item in processed.values()
                            if "would_archive_as" in item)
            name = archive_head(repository, entry, reserved)
            if name:
                record["would_archive_as"] = name
                previewed[path] = name
            archives = archive_prunable(repository, entries, roots, reserved, previewed.keys())
            if archives:
                record["prunable_archives"] = archives
        else:
            removing = True
            remove(repository, common_dir, arguments, entry, record, git_dir, access, scan, roots)
    except Kept as error:
        record.update(action="kept", reason=str(error))
    except Refused as error:
        action = "kept" if not removing and (arguments.dry_run or arguments.all) else "failed"
        record.update(action=action, reason=str(error))
    except (OSError, RuntimeError) as error:
        record.update(action="failed", reason=str(error))
    return record


def run(argv: list[str] | None = None) -> tuple[int, dict]:
    parser = argparse.ArgumentParser(description="Remove finished Git worktrees without losing work.")
    parser.add_argument("--repository", default=".", help="Any checkout of the repository.")
    parser.add_argument("--target", help="The branch the work landed on. Needed with --all.")
    parser.add_argument("--all", action="store_true", help="Consider every linked worktree.")
    parser.add_argument("--idle-hours", type=float, help="Keep a worktree Git touched more recently.")
    parser.add_argument("--force", action="store_true", help="Remove a tree with uncommitted files.")
    parser.add_argument("--dry-run", action="store_true", help="Report without removing anything.")
    parser.add_argument("worktrees", nargs="*", help="Paths of the worktrees to remove.")
    arguments = parser.parse_args(argv)
    if arguments.all == bool(arguments.worktrees):
        parser.error("name worktrees or pass --all, not both")
    if arguments.all and (arguments.idle_hours is None or not arguments.target):
        parser.error("--all needs --target and --idle-hours")
    if arguments.all and arguments.force:
        parser.error("--force works only on named worktrees")

    try:
        if arguments.target:
            git(arguments.repository, "rev-parse", "--verify", f"refs/heads/{arguments.target}")
        entries = registered_worktrees(arguments.repository)
        common_dir = git(arguments.repository, "rev-parse", "--path-format=absolute",
                         "--git-common-dir").stdout.strip()
    except RuntimeError as error:
        return 2, {"error": str(error)}

    by_path = {path_key(entry["path"]): entry for entry in entries[1:]}
    report: list[dict] = []
    chosen: list[dict] = []
    if arguments.all:
        chosen = entries[1:]
    else:
        for path in arguments.worktrees:
            entry = by_path.get(path_key(path))
            if entry is None:
                report.append({"path": path, "action": "kept", "reason": "it is not a linked worktree"})
            else:
                chosen.append(entry)

    repository = entries[0]["path"]
    roots = {path_key(entry["path"]) for entry in chosen}
    processed: dict[str, dict] = {}
    for entry in chosen:
        report.append(process(repository, common_dir, arguments, entry, entries[1:], processed, roots))
    failed = any(record["action"] == "failed" for record in processed.values())

    counts: dict[str, int] = {}
    for record in report:
        counts[record["action"]] = counts.get(record["action"], 0) + 1
    return (1 if failed else 0), {"counts": counts, "worktrees": report}


def main() -> int:
    code, report = run()
    if code == 2:
        print(f"remove-worktree: {report['error']}", file=sys.stderr)
        return 2
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
