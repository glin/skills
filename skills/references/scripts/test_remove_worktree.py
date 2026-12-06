"""Tests for remove-worktree.py.

Each test builds a repository, a linked worktree and a shared folder in its own temporary
directory, and removes that directory on every exit. The shared folder stands in for a main
checkout's dependency folder, and the worktree reaches it through a directory junction on
Windows or a symbolic link elsewhere.

Run with: python3 -m unittest discover -s skills/references/scripts
"""

from __future__ import annotations

import importlib.util
import errno
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "remove-worktree.py")
spec = importlib.util.spec_from_file_location("remove_worktree", SCRIPT)
remove_worktree = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remove_worktree)

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}

# Windows reparse tags: a cloud sync online-only placeholder and a directory junction.
CLOUD_TAG = 0x9000701A
JUNCTION_TAG = 0xA0000003


def git(directory: str, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", directory, *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


def make_link(link: str, target: str) -> None:
    if os.name == "nt":
        subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"New-Item -ItemType Junction -Path '{link}' -Target '{target}' | Out-Null"],
            check=True,
        )
    else:
        os.symlink(target, link, target_is_directory=True)


def write(path: str, text: str = "x") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as file:
        file.write(text)
    return path


def count_all(root: str) -> int:
    return sum(len(directories) + len(files) for _, directories, files in os.walk(root))


def same(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


class RemoveWorktreeTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.dict(os.environ, GIT_ENV)
        patcher.start()
        self.addCleanup(patcher.stop)
        temporary = tempfile.TemporaryDirectory(prefix="remove-worktree-test-", ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.root = os.path.realpath(temporary.name)
        self.repository = os.path.join(self.root, "repository")
        os.mkdir(self.repository)
        git(self.repository, "init", "-q", "-b", "main")
        write(os.path.join(self.repository, ".gitignore"), "deps\nnode_modules\nscratch/\n")
        git(self.repository, "add", ".gitignore")
        git(self.repository, "commit", "-q", "-m", "base")
        self.shared = os.path.join(self.root, "shared")
        for name in ("a.js", "b.js", os.path.join("package", "lib", "c.js")):
            write(os.path.join(self.shared, name))
        self.shared_count = count_all(self.shared)
        self.tree = os.path.join(self.root, "worktrees", "run-one")

    def add_tree(self, *extra: str, path: str | None = None) -> None:
        path = path or self.tree
        git(self.repository, "worktree", "add", "-q", *extra, path)
        make_link(os.path.join(path, "deps"), self.shared)
        os.makedirs(os.path.join(path, "tool"))
        make_link(os.path.join(path, "tool", "node_modules"), self.shared)

    def registered(self) -> list[str]:
        listing = git(self.repository, "worktree", "list", "--porcelain")
        return [os.path.normcase(os.path.realpath(line[9:])) for line in listing.splitlines() if line.startswith("worktree ")]

    def run_script(self, *arguments: str) -> tuple[int, dict]:
        result = subprocess.run(
            [sys.executable, SCRIPT, "--repository", self.repository, *arguments],
            capture_output=True, text=True,
        )
        return result.returncode, json.loads(result.stdout) if result.stdout.strip() else {}

    def run_in_process(self, *arguments: str) -> tuple[int, dict]:
        return remove_worktree.run(["--repository", self.repository, *arguments])

    def assert_kept_intact(self, code: int, report: dict, reason: str) -> None:
        record = report["worktrees"][0]
        self.assertEqual(code, 1, report)
        self.assertEqual(record["action"], "failed", report)
        self.assertIn(reason, record["reason"])
        self.assertTrue(os.path.isfile(os.path.join(self.tree, ".git")))
        self.assertIn(os.path.normcase(self.tree), self.registered())
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_removes_a_tree_and_leaves_the_link_target_intact(self) -> None:
        self.add_tree("-b", "topic")
        code, report = self.run_script("--target", "main", self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertEqual(len(report["worktrees"][0]["links"]), 2)
        self.assertFalse(os.path.lexists(self.tree))
        self.assertNotIn(os.path.normcase(self.tree), self.registered())
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_stops_when_a_link_survives(self) -> None:
        self.add_tree("-b", "topic")
        with mock.patch.object(remove_worktree, "unlink", lambda link: None):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "a link survived")

    def test_keeps_a_dirty_tree_unless_forced(self) -> None:
        self.add_tree("-b", "topic")
        write(os.path.join(self.tree, "draft.txt"), "unsaved")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "kept")
        self.assertIn("uncommitted or untracked", report["worktrees"][0]["reason"])
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "draft.txt")))
        code, report = self.run_script("--force", self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertFalse(os.path.lexists(self.tree))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_archives_a_detached_head_before_removal(self) -> None:
        self.add_tree("--detach")
        write(os.path.join(self.tree, "work.txt"), "only here")
        git(self.tree, "add", "work.txt")
        git(self.tree, "commit", "-q", "-m", "detached work")
        head = git(self.tree, "rev-parse", "HEAD")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["archived_as"], "archive/run-one")
        self.assertEqual(git(self.repository, "rev-parse", "archive/run-one"), head)
        self.assertFalse(os.path.lexists(self.tree))

    def test_archives_under_a_free_name_when_the_archive_name_is_taken(self) -> None:
        older = git(self.repository, "rev-parse", "HEAD")
        git(self.repository, "branch", "archive/run-one", older)
        self.add_tree("--detach")
        write(os.path.join(self.tree, "work.txt"), "only here")
        git(self.tree, "add", "work.txt")
        git(self.tree, "commit", "-q", "-m", "detached work")
        head = git(self.tree, "rev-parse", "HEAD")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["archived_as"], "archive/run-one-2")
        self.assertEqual(git(self.repository, "rev-parse", "archive/run-one-2"), head)
        self.assertEqual(git(self.repository, "rev-parse", "archive/run-one"), older)
        self.assertFalse(os.path.lexists(self.tree))

    def test_dry_run_changes_nothing(self) -> None:
        self.add_tree("--detach")
        code, report = self.run_script("--dry-run", self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "would remove")
        self.assertTrue(os.path.isdir(self.tree))
        self.assertIn(os.path.normcase(self.tree), self.registered())

    def test_refuses_a_worktree_whose_own_path_is_a_link(self) -> None:
        self.add_tree("-b", "topic")
        real = os.path.join(self.root, "moved-tree")
        os.rename(self.tree, real)
        make_link(self.tree, real)
        code, report = self.run_script(self.tree)
        record = report["worktrees"][0]
        self.assertEqual(code, 1, report)
        self.assertEqual(record["action"], "failed")
        self.assertIn("is a link", record["reason"])
        self.assertTrue(os.path.isfile(os.path.join(real, ".git")))
        self.assertTrue(os.path.lexists(os.path.join(real, "deps")))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_refuses_a_registered_child_behind_a_link(self) -> None:
        self.add_tree("-b", "topic")
        scratch = os.path.join(self.tree, "scratch")
        child = os.path.join(scratch, "child")
        git(self.repository, "worktree", "add", "-q", "--detach", child)
        moved = os.path.join(self.root, "moved")
        os.rename(scratch, moved)
        make_link(scratch, moved)
        marker = os.path.join(moved, "child", ".git")
        tracked = os.path.join(moved, "child", ".gitignore")

        cases = (
            ((self.tree,), self.tree, 0, "kept"),
            (("--all", "--target", "main", "--idle-hours", "0"), child, 0, "kept"),
            ((child,), child, 1, "failed"),
        )
        for options, path, expected_code, action in cases:
            with self.subTest(options=options):
                code, report = self.run_script(*options)
                self.assertTrue(os.path.isfile(marker), report)
                self.assertTrue(os.path.isfile(tracked), report)
                self.assertEqual(code, expected_code, report)
                record, = (item for item in report["worktrees"] if same(item["path"]) == same(path))
                self.assertEqual(record["action"], action, report)
                self.assertIn("link", record["reason"])

    def test_keeps_a_registered_worktree_nested_inside_the_target(self) -> None:
        self.add_tree("-b", "topic")
        inner = os.path.join(self.tree, "inner")
        git(self.repository, "worktree", "add", "-q", "-b", "inner", inner)
        saved = write(os.path.join(inner, "unsaved.txt"), "keep")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "kept", report)
        self.assertIn(same(inner), same(outer["reason"]))
        self.assertIn("uncommitted or untracked", outer["reason"])
        self.assertEqual(outer["nested_worktrees"][0]["action"], "kept")
        self.assertTrue(os.path.isfile(saved))
        code, report = self.run_script("--force", self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["nested_worktrees"][0]["action"], "removed")
        self.assertFalse(os.path.exists(self.tree))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_removes_and_archives_nested_worktrees_inside_out(self) -> None:
        self.add_tree("-b", "topic")
        inner = os.path.join(self.tree, "first")
        self.add_tree("--detach", path=inner)
        leaf = os.path.join(inner, "second")
        self.add_tree("--detach", path=leaf)
        write(os.path.join(leaf, "work.txt"), "only here")
        git(leaf, "add", "work.txt")
        git(leaf, "commit", "-q", "-m", "detached work")
        head = git(leaf, "rev-parse", "HEAD")

        code, report = self.run_script("--dry-run", self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "would remove", report)
        middle, = outer["nested_worktrees"]
        deepest, = middle["nested_worktrees"]
        self.assertEqual([item["action"] for item in (outer, middle, deepest)], ["would remove"] * 3)
        self.assertEqual(deepest["would_archive_as"], "archive/second")
        self.assertIn(same(leaf), self.registered())
        self.assertEqual(git(self.repository, "branch", "--list", "archive/*"), "")

        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        middle, = outer["nested_worktrees"]
        deepest, = middle["nested_worktrees"]
        self.assertEqual([item["action"] for item in (outer, middle, deepest)], ["removed"] * 3)
        self.assertEqual(deepest["archived_as"], "archive/second")
        self.assertEqual(git(self.repository, "rev-parse", "archive/second"), head)
        self.assertEqual(self.registered(), [same(self.repository)])
        self.assertEqual(count_all(self.shared), self.shared_count)

    def clone_inside(self) -> str:
        inner = os.path.join(self.tree, "scratch", "independent")
        os.makedirs(os.path.dirname(inner))
        git(self.repository, "clone", "-q", self.repository, inner)
        return inner

    def test_removes_the_parent_when_the_caller_names_the_child_first(self) -> None:
        self.add_tree("-b", "topic")
        child = os.path.join(self.tree, "child")
        self.add_tree("--detach", path=child)
        code, report = self.run_script(child, self.tree)
        self.assertEqual(code, 0, report)
        first, parent = report["worktrees"]
        self.assertEqual([first["action"], parent["action"]], ["removed", "removed"], report)
        self.assertEqual(parent["nested_worktrees"], [first])
        self.assertEqual(self.registered(), [same(self.repository)])

    def test_all_removes_the_parent_when_git_lists_the_child_first(self) -> None:
        self.add_tree("-b", "topic")
        child = os.path.join(self.tree, "child")
        self.add_tree("--detach", path=child)
        registered_worktrees = remove_worktree.registered_worktrees

        def child_first(repository):
            main, *linked = registered_worktrees(repository)
            return [main, *sorted(linked, key=lambda entry: same(entry["path"]) != same(child))]

        with mock.patch.object(remove_worktree, "registered_worktrees", child_first):
            code, report = self.run_in_process("--all", "--target", "main", "--idle-hours", "0")
        self.assertEqual(code, 0, report)
        first, parent = report["worktrees"]
        self.assertEqual(same(first["path"]), same(child))
        self.assertEqual([first["action"], parent["action"]], ["removed", "removed"], report)
        self.assertEqual(parent["nested_worktrees"], [first])
        self.assertEqual(self.registered(), [same(self.repository)])

    def test_a_missing_locked_child_does_not_keep_its_parent(self) -> None:
        self.add_tree("-b", "topic")
        child = os.path.join(self.tree, "child")
        git(self.repository, "worktree", "add", "-q", "--detach", child)
        git(self.repository, "worktree", "lock", child)
        os.rename(child, os.path.join(self.root, "moved"))
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed", report)
        self.assertFalse(os.path.exists(self.tree))

    def test_a_prunable_child_registration_does_not_keep_its_parent(self) -> None:
        self.add_tree("-b", "topic")
        child = os.path.join(self.tree, "child")
        git(self.repository, "worktree", "add", "-q", "--detach", child)
        git(child, "commit", "-q", "--allow-empty", "-m", "detached child")
        head = git(child, "rev-parse", "HEAD")
        os.rename(child, os.path.join(self.root, "moved"))
        os.mkdir(child)
        self.assertIn("prunable", git(self.repository, "worktree", "list", "--porcelain"))
        sibling = os.path.join(self.tree, "sibling")
        git(self.repository, "worktree", "add", "-q", "--detach", sibling)
        for options, action in ((("--dry-run",), "would remove"), ((), "removed")):
            with self.subTest(action=action):
                code, report = self.run_script(*options, self.tree)
                self.assertEqual(code, 0, report)
                parent, = report["worktrees"]
                self.assertEqual(parent["action"], action, report)
                first, = parent["nested_worktrees"]
                archives = first.get("prunable_archives", {})
                self.assertEqual({same(path): name for path, name in archives.items()},
                                 {same(child): "archive/child"})
                if options:
                    self.assertEqual(git(self.repository, "branch", "--list", "archive/*"), "")
        self.assertEqual(git(self.repository, "rev-parse", "archive/child"), head)
        self.assertEqual(self.registered(), [same(self.repository)])
        self.assertFalse(os.path.exists(self.tree))

    def test_dry_run_reserves_distinct_archive_names_for_detached_children(self) -> None:
        self.add_tree("-b", "topic")
        children = [os.path.join(self.tree, folder, "build") for folder in ("first", "second")]
        heads = []
        for index, child in enumerate(children):
            git(self.repository, "worktree", "add", "-q", "--detach", child)
            git(child, "commit", "-q", "--allow-empty", "-m", f"detached child {index}")
            heads.append(git(child, "rev-parse", "HEAD"))
        expected = ["archive/build", "archive/build-2"]
        for options, key in ((("--dry-run",), "would_archive_as"), ((), "archived_as")):
            with self.subTest(options=options):
                code, report = self.run_script(*options, self.tree)
                self.assertEqual(code, 0, report)
                outer, = report["worktrees"]
                self.assertEqual([item[key] for item in outer["nested_worktrees"]], expected)
        self.assertEqual([git(self.repository, "rev-parse", name) for name in expected], heads)

    def test_keeps_a_clean_independent_repository_with_its_history(self) -> None:
        self.add_tree("-b", "topic")
        inner = self.clone_inside()
        for options in (("--dry-run",), ()):
            with self.subTest(options=options):
                code, report = self.run_script(*options, self.tree)
                self.assertEqual(code, 0, report)
                outer, = report["worktrees"]
                self.assertEqual(outer["action"], "kept", report)
                self.assertIn(same(inner), same(outer["reason"]))
                self.assertIn("--force deletes it with its whole history", outer["reason"])
                self.assertEqual(list(outer["nested_repositories"].values()), [{"action": "kept"}])
                self.assertTrue(os.path.isdir(os.path.join(inner, ".git")))
                self.assertTrue(os.path.lexists(os.path.join(self.tree, "deps")))

    def test_force_removes_an_independent_repository_and_preserves_its_link_target(self) -> None:
        self.add_tree("-b", "topic")
        inner = self.clone_inside()
        link = os.path.join(inner, "deps")
        make_link(link, self.shared)
        write(os.path.join(inner, "unsaved.txt"), "discard on force")
        for options, action in ((("--dry-run",), "would remove"), ((), "removed")):
            with self.subTest(action=action):
                code, report = self.run_script("--force", *options, self.tree)
                self.assertEqual(code, 0, report)
                outer, = report["worktrees"]
                self.assertEqual(outer["action"], action)
                self.assertEqual(list(outer["nested_repositories"].values()),
                                 [{"action": action, "forced": True}])
                self.assertIn(same(link), [same(path) for path in outer["links"]])
                self.assertEqual(os.path.isdir(inner), bool(options))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_force_keeps_an_independent_repository_with_an_external_worktree(self) -> None:
        self.add_tree("-b", "topic")
        inner = self.clone_inside()
        external = os.path.join(self.root, "external")
        git(inner, "worktree", "add", "-q", "--detach", external)
        git(external, "commit", "-q", "--allow-empty", "-m", "external work")
        head = git(external, "rev-parse", "HEAD")
        for options in (("--dry-run",), ()):
            with self.subTest(options=options):
                code, report = self.run_script("--force", *options, self.tree)
                self.assertEqual(code, 0, report)
                outer, = report["worktrees"]
                self.assertEqual(outer["action"], "kept", report)
                self.assertIn(same(inner), same(outer["reason"]))
                self.assertIn("linked worktree metadata", outer["reason"])
                self.assertTrue(os.path.lexists(os.path.join(self.tree, "deps")))
                self.assertEqual(git(external, "rev-parse", "HEAD"), head)

    def test_runs_no_git_command_inside_an_independent_repository(self) -> None:
        self.add_tree("-b", "topic")
        inner = self.clone_inside()
        run = subprocess.run

        def record_git(command, **options):
            directory = command[command.index("-C") + 1]
            self.assertFalse(remove_worktree.inside(directory, inner), command)
            return run(command, **options)

        with mock.patch.object(remove_worktree.subprocess, "run", record_git):
            for options, action in (((), "kept"), (("--dry-run",), "kept"),
                                    (("--force", "--dry-run"), "would remove"), (("--force",), "removed")):
                with self.subTest(options=options):
                    code, report = self.run_in_process(*options, self.tree)
                    self.assertEqual(code, 0, report)
                    self.assertEqual(report["worktrees"][0]["action"], action, report)

    def test_keeps_an_independent_gitfile_until_forced(self) -> None:
        self.add_tree("-b", "topic")
        other = os.path.join(self.root, "other")
        git(self.repository, "clone", "-q", self.repository, other)
        inner = os.path.join(self.tree, "scratch", "inner")
        git(other, "worktree", "add", "-q", "-b", "inner", inner)
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "kept", report)
        self.assertIn(same(inner), same(outer["reason"]))
        code, report = self.run_script("--force", self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertFalse(os.path.exists(inner))
        self.assertEqual(git(other, "rev-parse", "inner"), git(self.repository, "rev-parse", "main"))

    def test_does_not_trust_a_clone_at_an_old_nested_registration(self) -> None:
        self.add_tree("-b", "topic")
        child = os.path.join(self.tree, "child")
        git(self.repository, "worktree", "add", "-q", "--detach", child)
        os.rename(child, os.path.join(self.root, "moved"))
        git(self.repository, "clone", "-q", self.repository, child)
        run = subprocess.run

        def record_git(command, **options):
            self.assertNotEqual(same(command[command.index("-C") + 1]), same(child), command)
            return run(command, **options)

        with mock.patch.object(remove_worktree.subprocess, "run", record_git):
            for path in (self.tree, child):
                for options, action in (((), "kept"), (("--force", "--dry-run"), "would remove")):
                    with self.subTest(path=path, options=options):
                        code, report = self.run_in_process(*options, path)
                        self.assertEqual(code, 0, report)
                        record, = report["worktrees"]
                        self.assertEqual(record["action"], action, report)
                        if action == "kept":
                            self.assertIn("--force deletes it with its whole history", record["reason"])
                        self.assertTrue(os.path.isdir(os.path.join(child, ".git")))
            code, report = self.run_in_process("--force", self.tree)
            self.assertEqual(code, 0, report)
            outer, = report["worktrees"]
            self.assertEqual(outer["action"], "removed", report)
            self.assertFalse(os.path.exists(self.tree))

    def test_status_does_not_enter_a_submodule_at_an_old_nested_registration(self) -> None:
        head = git(self.repository, "rev-parse", "HEAD")
        git(self.repository, "update-index", "--add", "--cacheinfo", f"160000,{head},child")
        git(self.repository, "commit", "-q", "-m", "add gitlink")
        self.add_tree("-b", "topic")
        child = os.path.join(self.tree, "child")
        git(self.repository, "worktree", "add", "-q", "--detach", child, head)
        os.rename(child, os.path.join(self.root, "moved"))
        git(self.repository, "clone", "-q", self.repository, child)
        git(child, "switch", "-q", "--detach", head)
        trace = os.path.join(self.root, "git-trace.json")

        with mock.patch.dict(os.environ, {"GIT_TRACE2_EVENT": trace}):
            code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "kept", report)
        with open(trace, encoding="utf-8") as file:
            events = [json.loads(line) for line in file]
        status = [event["argv"] for event in events
                  if event["event"] == "start" and "status" in event["argv"]]
        self.assertTrue(status, "Git did not check the parent worktree")
        for event in events:
            if event["event"] == "child_start":
                self.assertNotIn("status", event["argv"], event)

    def test_keeps_a_tree_with_a_staged_gitlink(self) -> None:
        self.add_tree("--detach")
        head = git(self.repository, "rev-parse", "HEAD")
        os.mkdir(os.path.join(self.tree, "child"))
        git(self.tree, "update-index", "--add", "--cacheinfo", f"160000,{head},child")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "kept", report)
        self.assertIn("uncommitted or untracked files: child", outer["reason"])
        self.assertTrue(os.path.lexists(os.path.join(self.tree, "deps")))

    def test_keeps_a_tree_with_an_unstaged_gitlink_deletion(self) -> None:
        head = git(self.repository, "rev-parse", "HEAD")
        git(self.repository, "update-index", "--add", "--cacheinfo", f"160000,{head},child")
        git(self.repository, "commit", "-q", "-m", "add gitlink")
        self.add_tree("--detach")
        os.rmdir(os.path.join(self.tree, "child"))
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "kept", report)
        self.assertIn("uncommitted or untracked files: child", outer["reason"])
        self.assertTrue(os.path.lexists(os.path.join(self.tree, "deps")))

    def test_refuses_a_nested_checkout_with_uppercase_git_metadata(self) -> None:
        self.add_tree("-b", "topic")
        inner = os.path.join(self.tree, "scratch", "inner")
        os.makedirs(inner)
        git(inner, "init", "-q", "-b", "main")
        marker = os.path.join(inner, ".git")
        temporary_marker = os.path.join(inner, "metadata-tmp")
        os.rename(marker, temporary_marker)
        os.rename(temporary_marker, os.path.join(inner, ".GIT"))
        saved = write(os.path.join(inner, "unsaved.txt"), "keep")
        code, report = self.run_script(self.tree)
        outer, = report["worktrees"]
        self.assertEqual(code, 0, report)
        self.assertEqual(outer["action"], "kept", report)
        self.assertIn(same(inner), same(outer["reason"]))
        self.assertTrue(os.path.isfile(saved))

    def test_refuses_a_nested_checkout_before_archiving_detached_head(self) -> None:
        self.add_tree("--detach")
        write(os.path.join(self.tree, "unique.txt"), "only here")
        git(self.tree, "add", "unique.txt")
        git(self.tree, "commit", "-q", "-m", "detached work")
        inner = os.path.join(self.tree, "scratch", "inner")
        os.makedirs(inner)
        git(inner, "init", "-q", "-b", "main")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "kept")
        self.assertIn("independent Git checkout", report["worktrees"][0]["reason"])
        archived = subprocess.run(
            ["git", "-C", self.repository, "rev-parse", "--verify", "refs/heads/archive/run-one"],
            capture_output=True,
        )
        self.assertNotEqual(archived.returncode, 0)

    def test_an_unreadable_external_target_keeps_the_worktree(self) -> None:
        self.add_tree("-b", "topic")
        link = os.path.join(self.tree, "deps")
        scandir = os.scandir

        def unreadable(path: str):
            if same(path) == same(self.shared):
                raise PermissionError(13, "Access is denied", path)
            return scandir(path)

        with mock.patch.object(remove_worktree.os, "scandir", unreadable):
            code, report = self.run_in_process("--dry-run", self.tree)
            self.assertEqual(code, 0, report)
            self.assertEqual(report["worktrees"][0]["action"], "kept", report)
            self.assertIn("cannot read linked target", report["worktrees"][0]["reason"])
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "cannot read linked target")
        self.assertTrue(os.path.lexists(link))

    def test_a_deep_link_target_loss_stops_before_deletion(self) -> None:
        self.add_tree("-b", "topic")
        deep = os.path.join(self.shared, "package", "lib")
        lost = write(os.path.join(deep, "lost.txt"), "gone")
        original = write(os.path.join(deep, "original.txt"), "keep")
        unlink = remove_worktree.unlink

        def lose_from_target(link: str) -> None:
            unlink(link)
            if os.path.exists(lost):
                os.remove(lost)

        with mock.patch.object(remove_worktree, "unlink", lose_from_target):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 1, report)
        self.assertEqual(report["worktrees"][0]["action"], "failed")
        self.assertIn("lost entries", report["worktrees"][0]["reason"])
        self.assertIn("lost.txt", report["worktrees"][0]["reason"])
        self.assertTrue(os.path.isfile(os.path.join(self.tree, ".gitignore")))
        self.assertTrue(os.path.isfile(original))

    def test_files_another_process_adds_or_changes_in_a_target_do_not_stop_removal(self) -> None:
        # A test run in another checkout writes and deletes its own cache files in a shared target.
        self.add_tree("-b", "topic")
        cache = os.path.join(self.shared, ".vite-temp")
        changed = write(os.path.join(self.shared, "package", "lib", "changed.txt"), "before")
        unlink = remove_worktree.unlink
        target_state = remove_worktree.target_state
        walks = []

        def write_into_target(link: str) -> None:
            unlink(link)
            write(os.path.join(cache, "config.timestamp.mjs"), "temporary")
            write(changed, "after, and longer")

        def walk_while_a_file_vanishes(path: str):
            walks.append(path)
            if len(walks) == 1:
                vanishing = write(os.path.join(cache, "vanishing.mjs"), "temporary")
                lstat = os.lstat

                def vanish(current, *args, **kwargs):
                    if same(current) == same(vanishing):
                        os.remove(vanishing)
                    return lstat(current, *args, **kwargs)

                with mock.patch.object(remove_worktree.os, "lstat", vanish):
                    return target_state(path)
            return target_state(path)

        with mock.patch.object(remove_worktree, "unlink", write_into_target), mock.patch.object(
            remove_worktree, "target_state", walk_while_a_file_vanishes
        ):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertFalse(os.path.lexists(self.tree))
        self.assertTrue(os.path.isfile(changed))
        counts = list(report["worktrees"][0]["link_targets"].values())
        self.assertTrue(counts and all(isinstance(count, int) and count > 0 for count in counts), report)

    def test_a_target_loss_stops_removal_at_each_later_check(self) -> None:
        for when, call in (("before deleting files", 2), ("after the delete", 3)):
            with self.subTest(when):
                tree = os.path.join(self.root, "worktrees", f"run-{call}")
                self.add_tree("-b", f"topic-{call}", path=tree)
                lost = write(os.path.join(self.shared, "package", f"lost-{call}.txt"), "gone")
                check_targets = remove_worktree.check_targets
                calls = []

                def lose_then_check(targets, phase, lost=lost, call=call) -> None:
                    calls.append(phase)
                    if len(calls) == call:
                        os.remove(lost)
                    check_targets(targets, phase)

                with mock.patch.object(remove_worktree, "check_targets", lose_then_check):
                    code, report = self.run_in_process(tree)
                self.assertEqual(code, 1, report)
                self.assertIn(f"lost entries {when}: ", report["worktrees"][0]["reason"])

    def test_a_target_entry_that_changes_kind_stops_removal(self) -> None:
        self.add_tree("-b", "topic")
        entry = write(os.path.join(self.shared, "package", "entry"), "file")
        unlink = remove_worktree.unlink

        def replace_with_directory(link: str) -> None:
            unlink(link)
            if os.path.isfile(entry):
                os.remove(entry)
                os.mkdir(entry)

        with mock.patch.object(remove_worktree, "unlink", replace_with_directory):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 1, report)
        self.assertIn("lost entries after unlinking", report["worktrees"][0]["reason"])

    def test_a_recorded_directory_that_vanishes_during_a_check_stops_removal(self) -> None:
        self.add_tree("-b", "topic")
        empty = os.path.join(self.shared, "package", "empty")
        os.makedirs(empty)
        scandir = os.scandir
        walks = []
        target_state = remove_worktree.target_state

        def count_walks(path: str):
            walks.append(path)
            return target_state(path)

        def vanish_on_second_walk(path, *args, **kwargs):
            if len(walks) == 2 and same(path) == same(empty) and os.path.isdir(empty):
                os.rmdir(empty)
            return scandir(path, *args, **kwargs)

        with mock.patch.object(remove_worktree, "target_state", count_walks), mock.patch.object(
            remove_worktree.os, "scandir", vanish_on_second_walk
        ):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 1, report)
        self.assertIn("lost entries after unlinking", report["worktrees"][0]["reason"])
        self.assertIn("empty", report["worktrees"][0]["reason"])

    @unittest.skipUnless(os.name == "nt", "Windows paths ignore letter case")
    def test_a_case_only_rename_in_a_target_does_not_stop_removal(self) -> None:
        self.add_tree("-b", "topic")
        lower = os.path.join(self.shared, "casefold")
        write(os.path.join(lower, "kept.txt"), "kept")
        unlink = remove_worktree.unlink

        def rename_case(link: str) -> None:
            unlink(link)
            if os.path.isdir(lower) and "casefold" in os.listdir(self.shared):
                os.rename(lower, os.path.join(self.shared, "CaseFold"))

        with mock.patch.object(remove_worktree, "unlink", rename_case):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertIn("CaseFold", os.listdir(self.shared))

    def test_keeps_an_uppercase_git_marker_until_other_files_are_deleted(self) -> None:
        root = os.path.join(self.root, "simulated")
        scan = remove_worktree.Scan()
        scan.directories = [root]
        scan.identities[root] = (0, 0)
        scan.files[root] = [".GIT", "tracked.txt"]
        deleted = []

        def fail_after_first_file(path: str) -> None:
            if os.path.basename(path) == "tracked.txt":
                raise OSError(errno.EIO, "deletion failed")
            deleted.append(os.path.basename(path))

        with (
            mock.patch.object(remove_worktree, "confirm_directory"),
            mock.patch.object(remove_worktree, "delete_file", fail_after_first_file),
        ):
            with self.assertRaises(OSError):
                remove_worktree.delete_contents(root, scan, remove_worktree.Waits())
        self.assertNotIn(".GIT", deleted)

    @unittest.skipUnless(os.name == "nt", "Windows accepts an uppercase worktree Git marker")
    def test_a_failed_delete_keeps_an_uppercase_worktree_git_marker(self) -> None:
        self.add_tree("-b", "topic")
        marker = os.path.join(self.tree, ".git")
        temporary_marker = os.path.join(self.tree, "metadata-tmp")
        os.rename(marker, temporary_marker)
        marker = os.path.join(self.tree, ".GIT")
        os.rename(temporary_marker, marker)
        delete_file = remove_worktree.delete_file

        def fail_after_gitignore(path: str) -> None:
            if os.path.basename(path) == ".gitignore":
                raise OSError(errno.EIO, "deletion failed")
            delete_file(path)

        with mock.patch.object(remove_worktree, "delete_file", fail_after_gitignore):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 1, report)
        self.assertEqual(report["worktrees"][0]["action"], "failed")
        self.assertTrue(os.path.isfile(marker))
        self.assertEqual(git(self.tree, "rev-parse", "--abbrev-ref", "HEAD"), "topic")

    def test_stops_on_an_entry_it_cannot_read(self) -> None:
        self.add_tree("-b", "topic")
        hidden = os.path.join(self.tree, "scratch", "hidden")
        write(os.path.join(hidden, "x.txt"))
        sibling = write(os.path.join(self.tree, "scratch", "sibling.txt"))
        listdir = os.listdir

        def refuse_hidden(path: str = ".") -> list[str]:
            if same(path) == same(hidden):
                raise PermissionError(13, "Access is denied", path)
            return listdir(path)

        with (
            mock.patch.object(remove_worktree, "WINDOWS", False),
            mock.patch.object(remove_worktree.os, "listdir", refuse_hidden),
        ):
            for options in (("--dry-run", self.tree), ("--all", "--target", "main", "--idle-hours", "0")):
                with self.subTest(options=options):
                    code, report = self.run_in_process(*options)
                    self.assertEqual(code, 0, report)
                    outer, = report["worktrees"]
                    self.assertEqual(outer["action"], "kept", report)
                    self.assertIn("cannot read", outer["reason"])
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "cannot read")
        self.assertTrue(os.path.isfile(sibling))
        self.assertTrue(os.path.lexists(os.path.join(self.tree, "deps")))

    def test_uses_exact_temporary_trust_for_each_git_checkout(self) -> None:
        self.add_tree("-b", "topic")
        inner = os.path.join(self.tree, "nested")
        self.add_tree("--detach", path=inner)
        cfg = os.path.join(self.repository, ".git", "config")
        with open(cfg, "rb") as config:
            before = config.read()
        run = subprocess.run
        trusted = set()

        def reject_untrusted(command, **options):
            directory = command[command.index("-C") + 1]
            path = os.path.abspath(directory).replace(os.sep, "/")
            if "-c" not in command or command[command.index("-c") + 1] != f"safe.directory={path}":
                return subprocess.CompletedProcess(command, 128, "", "dubious ownership")
            if same(directory) == same(inner):
                self.assertIn("core.fsmonitor=false",
                              [command[index + 1] for index, flag in enumerate(command) if flag == "-c"])
            trusted.add(same(path))
            return run(command, **options)

        with mock.patch.object(remove_worktree.subprocess, "run", reject_untrusted):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "removed", report)
        self.assertEqual(trusted, {same(self.repository), same(self.tree), same(inner)})
        child, = outer["nested_worktrees"]
        self.assertEqual({same(path) for path in child["safe_directories"]}, {same(self.repository), same(inner)})
        with open(cfg, "rb") as config:
            self.assertEqual(config.read(), before)

    def access_case(self, owner: str, codex: str | None, exit_code: int | None,
                    *options: str, owner_visible: bool = True,
                    child_state: str | None = None) -> tuple[str, str, int, dict]:
        self.add_tree("--detach")
        if child_state:
            child = os.path.join(self.tree, "child")
            git(self.repository, "worktree", "add", "-q", "--detach", child)
            if child_state == "locked":
                git(self.repository, "worktree", "lock", child)
            else:
                write(os.path.join(child, "draft.txt"), "unsaved")
        hidden = os.path.join(self.tree, "scratch", "hidden")
        write(os.path.join(hidden, "data.txt"))
        listdir = os.listdir
        run = subprocess.run
        granted = False
        sid = "S-1-5-21-1-2-3-1001"

        def lookup_owner(path: str, launcher: str | None = None) -> str:
            self.assertEqual(same(path), same(hidden))
            return owner if owner_visible or launcher == "codex" else ""

        def list_accessible(path: str = ".") -> list[str]:
            if same(path) == same(hidden) and not granted:
                raise PermissionError(errno.EACCES, "Access is denied", path)
            return listdir(path)

        def run_command(command, **kwargs):
            nonlocal granted
            if command[0] == "git":
                return run(command, **kwargs)
            self.assertIsNotNone(exit_code)
            self.assertFalse(granted)
            self.assertEqual(command, [codex, "sandbox", "--", "icacls", command[4],
                                       "/grant", f"*{sid}:(OI)(CI)F", "/C", "/L", "/Q"])
            self.assertEqual(same(command[4]), same(hidden))
            self.assertEqual(same(kwargs["cwd"]), same(os.path.dirname(hidden)))
            granted = exit_code == 0
            return subprocess.CompletedProcess(command, exit_code, "", "")

        with (
            mock.patch.dict(os.environ, {"COMPUTERNAME": "TESTPC"}),
            mock.patch.object(remove_worktree, "WINDOWS", True),
            mock.patch.object(remove_worktree, "windows_owner", lookup_owner),
            mock.patch.object(remove_worktree, "windows_sid", return_value=sid),
            mock.patch.object(remove_worktree.shutil, "which", return_value=codex),
            mock.patch.object(remove_worktree.os, "listdir", list_accessible),
            mock.patch.object(remove_worktree.subprocess, "run", run_command),
        ):
            code, report = self.run_in_process(*options, self.tree)
        self.assertEqual(granted, exit_code == 0)
        return hidden, sid, code, report

    def test_grants_access_to_sandbox_owned_scratch_then_removes_it(self) -> None:
        owner = r"TESTPC\CodexSandboxOffline"
        hidden, sid, code, report = self.access_case(owner, "codex", 0, owner_visible=False)
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "removed", report)
        repair, = outer["access_repairs"]
        self.assertEqual(repair["action"], "granted")
        self.assertEqual(repair["owner"], owner)
        self.assertEqual(same(repair["path"]), same(hidden))
        self.assertIn(sid, repair["command"])
        self.assertFalse(os.path.exists(self.tree))

    def assert_access_kept(self, result: tuple[str, str, int, dict], action: str,
                           owner: str, message: str) -> None:
        hidden, sid, code, report = result
        self.assertEqual(code, 0, report)
        outer, = report["worktrees"]
        self.assertEqual(outer["action"], "kept")
        repair, = outer["access_repairs"]
        self.assertEqual(repair["action"], action)
        self.assertEqual(repair["owner"], owner)
        self.assertEqual(same(repair["path"]), same(hidden))
        self.assertIn(sid, repair["command"])
        self.assertIn(repair["path"], outer["reason"])
        self.assertIn(owner, outer["reason"])
        self.assertIn(repair["command"], outer["reason"])
        self.assertIn(f"PowerShell from {remove_worktree.powershell_quote(repair['cwd'])}.\n"
                      + repair["command"], outer["reason"])
        self.assertIn(message, outer["reason"].lower())
        self.assertTrue(os.path.isdir(hidden))
        self.assertTrue(os.path.lexists(os.path.join(self.tree, "deps")))

    def test_dry_run_reports_the_grant_without_running_it(self) -> None:
        owner = r"TESTPC\CodexSandboxOffline"
        result = self.access_case(owner, "codex", None, "--dry-run", owner_visible=False)
        self.assert_access_kept(result, "would grant", owner, "codex sandbox '--' icacls")

    def test_keeps_a_recently_used_tree_without_granting_access(self) -> None:
        owner = r"TESTPC\CodexSandboxOffline"
        cases = (
            (("--idle-hours", "24"), None, "Git touched it"),
            ((), "locked", "it is locked"),
            ((), "dirty", "it holds uncommitted or untracked files"),
        )
        with tempfile.TemporaryDirectory(dir=self.root) as worktrees:
            for options, child_state, reason in cases:
                with self.subTest(reason=reason):
                    self.tree = os.path.join(worktrees, child_state or "recent")
                    hidden, _, code, report = self.access_case(
                        owner, "codex", None, *options, child_state=child_state
                    )
                    self.assertEqual(code, 0, report)
                    outer, = report["worktrees"]
                    self.assertEqual(outer["action"], "kept", report)
                    self.assertIn(reason, outer["reason"])
                    self.assertEqual(outer["access_repairs"], [])
                    self.assertTrue(os.path.isdir(hidden))

    def test_access_never_grants_on_an_entry_outside_the_tree(self) -> None:
        repairs = []
        access = remove_worktree.Access(self.tree, False, repairs)
        with (
            mock.patch.object(remove_worktree, "WINDOWS", True),
            mock.patch.object(remove_worktree, "windows_owner",
                              side_effect=AssertionError("tried to look up the owner outside the tree")) as lookup,
        ):
            with self.assertRaises(PermissionError):
                access.read(mock.Mock(side_effect=PermissionError), self.shared)
        lookup.assert_not_called()
        self.assertEqual(repairs, [])

    def test_keeps_unreadable_scratch_owned_by_another_account(self) -> None:
        owner = r"TESTPC\OtherUser"
        result = self.access_case(owner, "codex", None)
        self.assert_access_kept(result, "kept", owner, "outside the local codex sandbox")

    def test_keeps_sandbox_owned_scratch_when_codex_is_missing(self) -> None:
        owner = r"TESTPC\CodexSandboxOffline"
        result = self.access_case(owner, None, None)
        self.assert_access_kept(result, "kept", owner, "codex is missing")

    def test_keeps_sandbox_owned_scratch_when_the_grant_fails(self) -> None:
        owner = r"TESTPC\CodexSandboxOffline"
        result = self.access_case(owner, "codex", 1)
        self.assert_access_kept(result, "failed", owner, "access grant failed")

    def test_a_cloud_placeholder_is_not_a_link_and_does_not_block_removal(self) -> None:
        self.assertFalse(remove_worktree.is_link(SimpleNamespace(st_mode=stat.S_IFDIR, st_reparse_tag=CLOUD_TAG)))
        self.assertTrue(remove_worktree.is_link(SimpleNamespace(st_mode=stat.S_IFDIR, st_reparse_tag=JUNCTION_TAG)))
        self.add_tree("-b", "topic")
        synced = os.path.join(self.tree, "scratch", "synced")
        placeholders = {same(synced), same(write(os.path.join(synced, "online-only.txt")))}
        lstat = os.lstat

        def tagged(path, *arguments, **options):
            info = lstat(path, *arguments, **options)
            if same(path) not in placeholders:
                return info
            return SimpleNamespace(
                st_mode=info.st_mode, st_dev=info.st_dev, st_ino=info.st_ino, st_reparse_tag=CLOUD_TAG
            )

        with mock.patch.object(remove_worktree.os, "lstat", tagged):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertFalse(os.path.lexists(self.tree))

    def test_stops_when_a_directory_becomes_a_link_before_its_files_are_deleted(self) -> None:
        self.add_tree("-b", "topic")
        notes = os.path.join(self.tree, "scratch", "notes")
        write(os.path.join(notes, "keep.txt"))
        victim = os.path.join(self.root, "victim")
        write(os.path.join(victim, "keep.txt"))
        check_targets = remove_worktree.check_targets

        def swap_then_check(targets: dict, when: str) -> None:
            if when == "after unlinking":
                os.rename(notes, os.path.join(self.root, "notes-moved"))
                make_link(notes, victim)
            check_targets(targets, when)

        with mock.patch.object(remove_worktree, "check_targets", swap_then_check):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "changed during removal")
        self.assertTrue(os.path.isfile(os.path.join(victim, "keep.txt")))

    def test_keeps_a_file_saved_after_the_clean_check(self) -> None:
        self.add_tree("-b", "topic")
        draft = os.path.join(self.tree, "draft.txt")
        unlink = remove_worktree.unlink

        def save_then_unlink(link: str) -> None:
            if not os.path.exists(draft):
                write(draft, "saved during removal")
            unlink(link)

        with mock.patch.object(remove_worktree, "unlink", save_then_unlink):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "draft.txt changed during removal")
        self.assertTrue(os.path.isfile(draft))

    def test_reports_failure_when_a_nested_checkout_appears_after_unlinking(self) -> None:
        self.add_tree("-b", "topic")
        nested = os.path.join(self.tree, "scratch", "late-checkout")
        unlink = remove_worktree.unlink

        def add_checkout_then_unlink(link: str) -> None:
            write(os.path.join(nested, ".git", "config"))
            unlink(link)

        with mock.patch.object(remove_worktree, "unlink", add_checkout_then_unlink):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "kept without its dependency links")
        self.assertTrue(os.path.isdir(nested))
        self.assertFalse(os.path.lexists(os.path.join(self.tree, "deps")))

    def test_keeps_a_file_created_where_a_link_was_unlinked(self) -> None:
        self.add_tree("-b", "topic")
        replaced = os.path.join(self.tree, "deps")
        unlink = remove_worktree.unlink

        def unlink_then_write(link: str) -> None:
            unlink(link)
            if same(link) == same(replaced):
                write(link, "saved after unlinking")

        with mock.patch.object(remove_worktree, "unlink", unlink_then_write):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "reappeared during removal")
        with open(replaced) as saved:
            self.assertEqual(saved.read(), "saved after unlinking")

    def test_keeps_a_commit_made_after_the_head_check(self) -> None:
        self.add_tree("--detach")
        unlink = remove_worktree.unlink
        made: list[str] = []

        def commit_then_unlink(link: str) -> None:
            if not made:
                write(os.path.join(self.tree, "late.txt"), "committed during removal")
                git(self.tree, "add", "late.txt")
                git(self.tree, "commit", "-q", "-m", "late work")
                made.append(git(self.tree, "rev-parse", "HEAD"))
            unlink(link)

        with mock.patch.object(remove_worktree, "unlink", commit_then_unlink):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "HEAD moved")
        self.assertEqual(git(self.tree, "rev-parse", "HEAD"), made[0])

    def started(self) -> str:
        return os.path.join(git(self.tree, "rev-parse", "--absolute-git-dir"), remove_worktree.STARTED)

    def test_a_failed_delete_leaves_git_so_a_later_run_finishes_its_deletions(self) -> None:
        self.add_tracked_tree()
        locked = os.path.join(self.tree, "zz.txt")
        delete_file = remove_worktree.delete_file

        def refuse_locked(path: str) -> None:
            if same(path) == same(locked):
                raise PermissionError(13, "The file is in use", path)
            delete_file(path)

        with (
            mock.patch.object(remove_worktree, "delete_file", refuse_locked),
            mock.patch.object(remove_worktree.time, "sleep"),
        ):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "in use")
        self.assertEqual({code for code, _ in remove_worktree.changed_paths(self.tree)}, {" D"})
        self.assertTrue(os.path.isfile(self.started()))
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed", report)
        self.assertFalse(os.path.lexists(self.tree))
        self.assertNotIn(os.path.normcase(self.tree), self.registered())

    def test_keeps_a_deliberate_deletion_without_force(self) -> None:
        self.add_tracked_tree()
        os.remove(os.path.join(self.tree, "src", "one.txt"))
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "kept", report)
        self.assertIn("uncommitted or untracked", report["worktrees"][0]["reason"])
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "src", "two.txt")))

    def test_keeps_a_staged_deletion_after_a_failed_run(self) -> None:
        # A force-added ignored file, edited and then removed from the index, is a staged
        # deletion whose edited copy stays on disk as an ignored file.
        self.add_tracked_tree()
        kept = write(os.path.join(self.tree, "scratch", "kept.txt"), "tracked")
        git(self.tree, "add", "--force", "scratch/kept.txt")
        git(self.tree, "commit", "-q", "-m", "force-added file")
        write(kept, "edited")
        git(self.tree, "rm", "-q", "--cached", "scratch/kept.txt")
        write(self.started(), "left by a failed run")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "kept", report)
        with open(kept) as file:
            self.assertEqual(file.read(), "edited")

    def test_the_wait_budget_stops_retries_across_many_blocked_files(self) -> None:
        self.add_tree("-b", "topic")
        blocked = {same(write(os.path.join(self.tree, "scratch", f"{index:02}.txt"))): 0 for index in range(15)}
        delete_file = remove_worktree.delete_file

        def release_after_five_tries(path: str) -> None:
            key = same(path)
            if key in blocked and blocked[key] < len(remove_worktree.RETRY_DELAYS):
                blocked[key] += 1
                raise PermissionError(13, "The file is in use", path)
            delete_file(path)

        with (
            mock.patch.object(remove_worktree, "delete_file", release_after_five_tries),
            mock.patch.object(remove_worktree.time, "sleep") as sleep,
        ):
            code, report = self.run_in_process(self.tree)
        waited = sum(call.args[0] for call in sleep.call_args_list)
        self.assertLessEqual(waited, remove_worktree.RETRY_BUDGET + 1e-9)
        self.assert_kept_intact(code, report, "in use")
        self.assertTrue(os.path.isfile(self.started()))

    def add_tracked_tree(self) -> None:
        """Add a tree on branch topic with tracked files in a folder and at the root."""
        self.add_tree("-b", "topic")
        for name in ("src/one.txt", "src/two.txt", "zz.txt"):
            write(os.path.join(self.tree, name), "tracked")
        git(self.tree, "add", "src", "zz.txt")
        git(self.tree, "commit", "-q", "-m", "tracked files")

    def hold_open(self, path: str):
        """Open a file the way a sync client does. On Windows the handle blocks its delete."""
        handle = open(path, "rb")
        self.addCleanup(handle.close)
        return handle

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to delete an open file")
    def test_a_delete_blocked_part_way_finishes_on_a_later_run_without_force(self) -> None:
        self.add_tracked_tree()
        handle = self.hold_open(os.path.join(self.tree, "zz.txt"))
        with mock.patch.object(remove_worktree.time, "sleep"):
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 1, report)
        self.assertEqual(report["worktrees"][0]["action"], "failed", report)
        self.assertFalse(os.path.exists(os.path.join(self.tree, "src", "one.txt")))
        self.assertTrue(os.path.isfile(os.path.join(self.tree, ".git")))
        handle.close()
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed", report)
        self.assertFalse(os.path.lexists(self.tree))
        self.assertNotIn(os.path.normcase(self.tree), self.registered())
        self.assertEqual(count_all(self.shared), self.shared_count)

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to delete an open file")
    def test_a_lock_released_during_the_wait_lets_the_first_run_finish(self) -> None:
        self.add_tracked_tree()
        handle = self.hold_open(os.path.join(self.tree, "zz.txt"))
        with mock.patch.object(remove_worktree.time, "sleep", side_effect=lambda _: handle.close()) as sleep:
            code, report = self.run_in_process(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed", report)
        self.assertGreater(sleep.call_count, 0)
        self.assertFalse(os.path.lexists(self.tree))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_keeps_a_tree_with_an_edit_beside_deleted_files(self) -> None:
        self.add_tracked_tree()
        os.remove(os.path.join(self.tree, "src", "one.txt"))
        write(os.path.join(self.tree, "zz.txt"), "edited")
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "kept", report)
        self.assertIn("uncommitted or untracked", report["worktrees"][0]["reason"])
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "zz.txt")))

    def test_keeps_an_edit_made_beside_deleted_files_after_the_clean_check(self) -> None:
        self.add_tracked_tree()
        edited = os.path.join(self.tree, "zz.txt")
        unlink = remove_worktree.unlink

        def edit_then_unlink(link: str) -> None:
            if os.path.exists(os.path.join(self.tree, "src", "one.txt")):
                os.remove(os.path.join(self.tree, "src", "one.txt"))
                write(edited, "edited during removal")
            unlink(link)

        with mock.patch.object(remove_worktree, "unlink", edit_then_unlink):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, "zz.txt")
        with open(edited) as file:
            self.assertEqual(file.read(), "edited during removal")

    def test_removes_a_link_whose_target_is_inside_the_tree(self) -> None:
        self.add_tree("-b", "topic")
        inner = os.path.join(self.tree, "scratch", "real")
        write(os.path.join(inner, "x.txt"))
        make_link(os.path.join(self.tree, "scratch", "alias"), inner)
        code, report = self.run_script(self.tree)
        self.assertEqual(code, 0, report)
        self.assertEqual(report["worktrees"][0]["action"], "removed")
        self.assertFalse(os.path.lexists(self.tree))
        self.assertNotIn(os.path.normcase(self.tree), self.registered())
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_a_batch_removes_a_tree_linked_into_a_tree_removed_earlier(self) -> None:
        donor = os.path.join(self.root, "worktrees", "donor")
        dependent = os.path.join(self.root, "worktrees", "dependent")
        self.add_tree("-b", "donor", path=donor)
        modules = os.path.join(donor, "node_modules")
        write(os.path.join(modules, "pkg", "index.js"))
        self.add_tree("-b", "dependent", path=dependent)
        os.makedirs(os.path.join(dependent, "scratch"))
        make_link(os.path.join(dependent, "scratch", "node_modules"), modules)
        code, report = self.run_script("--target", "main", donor, dependent)
        self.assertEqual(code, 0, report)
        self.assertEqual([record["action"] for record in report["worktrees"]], ["removed", "removed"], report)
        missing = report["worktrees"][1]["missing_link_targets"]
        self.assertEqual([same(path) for path in missing], [same(modules)], report)
        self.assertEqual(report["worktrees"][0]["missing_link_targets"], [], report)
        self.assertFalse(os.path.lexists(donor))
        self.assertFalse(os.path.lexists(dependent))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_a_target_missing_before_the_run_is_reported_and_its_link_unlinked(self) -> None:
        self.add_tree("-b", "topic")
        gone = os.path.join(self.root, "gone")
        write(os.path.join(gone, "x.js"))
        os.makedirs(os.path.join(self.tree, "scratch"))
        make_link(os.path.join(self.tree, "scratch", "node_modules"), gone)
        shutil.rmtree(gone)
        for arguments, action in ((("--dry-run",), "would remove"), ((), "removed")):
            with self.subTest(action):
                code, report = self.run_script(*arguments, self.tree)
                record = report["worktrees"][0]
                self.assertEqual(code, 0, report)
                self.assertEqual(record["action"], action, report)
                self.assertEqual([same(path) for path in record["missing_link_targets"]], [same(gone)], report)
        self.assertFalse(os.path.lexists(self.tree))
        self.assertFalse(os.path.lexists(gone))
        self.assertEqual(count_all(self.shared), self.shared_count)

    def test_a_target_that_disappears_during_removal_stops_it(self) -> None:
        self.add_tree("-b", "topic")
        vanishing = os.path.join(self.root, "vanishing")
        write(os.path.join(vanishing, "x.js"))
        os.makedirs(os.path.join(self.tree, "scratch"))
        make_link(os.path.join(self.tree, "scratch", "node_modules"), vanishing)
        unlink = remove_worktree.unlink

        def remove_target(link: str) -> None:
            unlink(link)
            if os.path.isdir(vanishing):
                shutil.rmtree(vanishing)

        with mock.patch.object(remove_worktree, "unlink", remove_target):
            code, report = self.run_in_process(self.tree)
        self.assert_kept_intact(code, report, f"linked target {os.path.realpath(vanishing)}")

    def test_all_keeps_a_locked_tree_and_a_busy_tree(self) -> None:
        locked = os.path.join(self.root, "worktrees", "locked-one")
        busy = os.path.join(self.root, "worktrees", "busy-one")
        self.add_tree("--detach", path=locked)
        self.add_tree("--detach", path=busy)
        git(self.repository, "worktree", "lock", locked)
        write(os.path.join(git(busy, "rev-parse", "--absolute-git-dir"), "MERGE_HEAD"), git(busy, "rev-parse", "HEAD"))
        code, report = self.run_script("--all", "--target", "main", "--idle-hours", "0")
        self.assertEqual(code, 0, report)
        records = {os.path.basename(os.path.normpath(record["path"])): record for record in report["worktrees"]}
        self.assertEqual(records["locked-one"]["action"], "kept", report)
        self.assertEqual(records["locked-one"]["reason"], "it is locked")
        self.assertEqual(records["busy-one"]["action"], "kept", report)
        self.assertIn("MERGE_HEAD", records["busy-one"]["reason"])
        self.assertTrue(os.path.isfile(os.path.join(locked, ".git")))
        self.assertTrue(os.path.isfile(os.path.join(busy, ".git")))
        self.assertEqual(count_all(self.shared), self.shared_count)


if __name__ == "__main__":
    unittest.main()
