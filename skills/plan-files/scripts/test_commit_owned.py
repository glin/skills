"""Disposable Git repositories exercise publication, staging and recovery boundaries."""

import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import stat
import sys
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("commit_owned", Path(__file__).with_name("commit_owned.py"))
owned = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owned)
MESSAGE = b"docs(plan): update owned plan\n\nAgent: fixture (effort high, test)\nAgent-Session: 11111111-2222-4333-8444-555555555555\n"
ARC_OPERATION = "--arc-commit-operation"


class CommitOwnedTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="plan-owned-fixture-", dir=os.environ.get("PLAN_COMMIT_TEST_ROOT"))
        self.addCleanup(self.temporary.cleanup)
        self.workspace = self.root = Path(self.temporary.name)
        self.init_repo()

    def init_repo(self, *options):
        self.git("init", "-q", "-b", "main", *options)
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.com")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.logAllRefUpdates", "true")
        self.write("plan.md", b"old\n")
        self.write("other.md", b"other\n")
        self.git("add", ".")
        self.git("commit", "-qm", "baseline")
        self.baseline = self.git("rev-parse", "HEAD").strip()
        self.blob = self.git("rev-parse", "HEAD:plan.md").strip()
        self.write("plan.md", b"new\n")
        self.files = [["plan.md", owned.digest(b"new\n"), self.blob, "100644", "100644"]]

    def nest_repo(self, object_format="sha1", name="plans"):
        self.root = self.workspace
        self.write(".gitignore", b"/.private/\n")
        relative = f".private/{name}/plan.md"
        self.assertEqual(self.git("check-ignore", relative).strip(), relative)
        self.root = self.workspace / ".private" / name
        self.root.mkdir(parents=True)
        self.init_repo("--object-format=" + object_format)

    def commit_args(self, *extra):
        message = self.workspace / "message.txt"
        message.write_bytes(MESSAGE)
        return ["commit", "--repo", self.root.as_posix(), "--ref", "refs/heads/main", "--baseline", self.baseline,
                "--message", str(message), "--file", *self.files[0], *extra]

    def cli(self, *args):
        return subprocess.run([sys.executable, owned.__file__, *args], cwd=self.workspace, capture_output=True)

    def direct_output(self, operation, *, after_disposal=None):
        dispose = owned.dispose

        def finish(folder, state):
            dispose(folder, state)
            if after_disposal:
                self.assert_clean()
                after_disposal()

        stdout, stderr = io.StringIO(), io.StringIO()
        with (mock.patch.object(owned, "dispose", finish), contextlib.redirect_stdout(stdout),
              contextlib.redirect_stderr(stderr)):
            self.assertEqual(owned.main(self.commit_args(ARC_OPERATION, operation)), 0)
        self.assertEqual(stderr.getvalue(), "")
        new = self.git("rev-parse", "HEAD").strip()
        self.assertNotEqual(new, self.baseline)
        self.assertEqual(self.git("show", ":plan.md"), "new\n")
        self.assert_clean()
        return stdout.getvalue(), new

    def git(self, *args, check=True, data=None, index=None):
        result = owned.git(self.root, *args, check=check, data=data, index=index)
        return result.decode() if check else result

    def write(self, path, data):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def run_commit(self, callback=None):
        with mock.patch.object(owned, "checkpoint", callback or (lambda *args: None)):
            return owned.commit(self.root, "refs/heads/main", self.baseline, self.files, MESSAGE)

    def receipts(self):
        return list((self.root / ".git").glob("plan-commit-*/receipt.json"))

    def receipt(self):
        receipts = self.receipts()
        self.assertEqual(len(receipts), 1)
        return receipts[0], json.loads(receipts[0].read_bytes())

    def failed(self, event, mutate=None):
        def stop(current, state):
            if current == event:
                if mutate:
                    mutate(state)
                raise owned.Refusal("fixture interrupted")
        with self.assertRaises(owned.Refusal):
            self.run_commit(stop)
        receipt, state = self.receipt()
        owned.inventory(receipt.parent, state)
        return receipt, state

    def assert_clean(self):
        self.assertEqual(list((self.root / ".git").glob("plan-commit-*")), [])
        self.assertEqual(self.git("for-each-ref", "--format=%(refname)", "refs/plan-files/recovery"), "")
        self.assertFalse((self.root / ".git/index.lock").exists())

    def foreign_commit(self, state, *, missing=False):
        private = self.root / ".git/foreign.index"
        self.git("read-tree", "HEAD", index=private)
        blob = self.git("hash-object", "-w", "--stdin", data=b"foreign\n").strip()
        self.git("update-index", "--add", "--cacheinfo", "100644", blob, "foreign.md", index=private)
        if missing:
            self.git("update-index", "--force-remove", "plan.md", index=private)
        tree = self.git("write-tree", index=private).strip()
        parent = self.git("rev-parse", "HEAD").strip()
        commit = self.git("commit-tree", tree, "-p", parent, data=b"foreign\n").strip()
        self.git("update-ref", "refs/heads/main", commit, parent)
        private.unlink()
        return commit

    def test_success_disposes_only_owned_scratch_and_keeps_unstaged_work(self):
        self.write("other.md", b"unstaged\n")
        commit = self.run_commit()
        self.assertEqual(self.git("show", f"{commit}:plan.md"), "new\n")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        self.assertEqual((self.root / "other.md").read_bytes(), b"unstaged\n")
        self.assert_clean()

    def test_direct_cli_prints_one_receipt_from_the_published_branch_log(self):
        self.nest_repo()
        operation = "35ec3a89-c248-4f5e-9cef-b466ba0ef8d2"
        self.write("other.md", b"foreign staged\n")
        self.git("add", "other.md")
        result = self.cli(*self.commit_args(ARC_OPERATION, operation))
        new = self.git("rev-parse", "HEAD").strip()
        repository = json.dumps(self.root.resolve().as_posix())
        expected = (f'ARC_PLAN_COMMIT_V1={{"operationId":"{operation}","repository":{repository},'
                    f'"ref":"refs/heads/main","old":"{self.baseline}","new":"{new}"}}{os.linesep}')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected.encode(), b""))
        self.assertEqual(self.git("rev-parse", "HEAD^1").strip(), self.baseline)
        self.assertEqual(self.git("show", ":plan.md"), "new\n")
        self.assertEqual(self.git("show", ":other.md"), "foreign staged\n")
        log = self.root / ".git/logs/refs/heads/main"
        header, subject = log.read_bytes().splitlines()[-1].split(b"\t")
        self.assertEqual(header.split()[:2], [self.baseline.encode(), new.encode()])
        self.assertEqual(subject, f"arc-plan-commit-v1 {operation}".encode())
        self.assert_clean()

    def test_direct_cli_refuses_invalid_or_repeated_operation_arguments(self):
        self.nest_repo()
        operation = "d75846c4-448e-4649-88ef-4c73b7df1580"
        for args in ((ARC_OPERATION, operation.upper()), (ARC_OPERATION, operation.replace("-4649-", "-5649-")),
                     (ARC_OPERATION, operation.replace("-88ef", "-78ef")), (ARC_OPERATION, ""),
                     (ARC_OPERATION,), (f"{ARC_OPERATION}={operation}",), ("--arc-commit", operation),
                     (ARC_OPERATION, operation, ARC_OPERATION, operation)):
            with self.subTest(args=args):
                result = self.cli(*self.commit_args(*args))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        self.assert_clean()

    def test_direct_cli_keeps_bare_hash_without_attributable_publication(self):
        operation = "ba7f26d0-f67b-4144-8923-d87e50eae1b5"
        for case, object_format, args in (("default", "sha1", ()), ("unlogged", "sha1", (ARC_OPERATION, operation)),
                                          ("sha256", "sha256", (ARC_OPERATION, operation)), ("default sha256", "sha256", ())):
            with self.subTest(case=case):
                self.nest_repo(object_format, case)
                log = self.root / ".git/logs/refs/heads/main"
                if case == "unlogged":
                    self.git("config", "core.logAllRefUpdates", "false")
                    log.unlink()
                result = self.cli(*self.commit_args(*args))
                new = self.git("rev-parse", "HEAD").strip()
                self.assertNotEqual(new, self.baseline)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, (new + os.linesep).encode(), b""))
                if case == "unlogged":
                    self.assertFalse(log.exists())
                else:
                    self.assertNotIn(b"arc-plan-commit-v1", log.read_bytes())
                self.assert_clean()

    def test_direct_cli_keeps_bare_hash_when_log_lookup_fails_after_disposal(self):
        self.nest_repo()
        operation = "347c63c6-7b6c-4090-b7d9-13cb37acca56"
        real_text = owned.text
        disposed = False

        def mark_disposed():
            nonlocal disposed
            disposed = True

        def lookup(root, *args, **kwargs):
            if disposed and args[-1] in ("logs/refs/heads/main", "--git-common-dir"):
                raise owned.Refusal("fixture cannot locate reflog")
            return real_text(root, *args, **kwargs)

        with mock.patch.object(owned, "text", lookup):
            output, new = self.direct_output(operation, after_disposal=mark_disposed)
        self.assertEqual(output, new + "\n")

    def test_direct_cli_requires_a_complete_bounded_log_and_exact_header(self):
        operation = "83a69520-35b2-4b91-84f6-73d6e4779a8d"
        limit = 2 * 1024 * 1024
        for case, emits_receipt in (("at-limit", True), ("over-limit", False), ("partial-tail", False),
                                     ("no-timestamp", False), ("no-committer", False), ("crlf", True)):
            with self.subTest(case=case):
                self.nest_repo(name=case)
                log = self.root / ".git/logs/refs/heads/main"

                def change_log():
                    earlier, claimed = log.read_bytes().splitlines(keepends=True)
                    header, tab, subject = claimed.partition(b"\t")
                    if case in ("at-limit", "over-limit"):
                        size = limit + (case == "over-limit")
                        earlier = earlier[:-1] + b"x" * (size - len(earlier) - len(claimed)) + b"\n"
                        self.assertEqual(len(earlier + claimed), size)
                    elif case == "partial-tail":
                        claimed += b"unfinished"
                    elif case == "no-timestamp":
                        claimed = header.rsplit(b" ", 2)[0] + tab + subject
                    elif case == "no-committer":
                        old, new, _ = header.split(b" ", 2)
                        claimed = b" ".join((old, new, *header.rsplit(b" ", 2)[1:])) + tab + subject
                    else:
                        claimed = claimed.removesuffix(b"\n") + b"\r\n"
                    log.write_bytes(earlier + claimed)

                output, new = self.direct_output(operation, after_disposal=change_log)
                if emits_receipt:
                    self.assertTrue(output.startswith("ARC_PLAN_COMMIT_V1="), output)
                    self.assertEqual(json.loads(output.split("=", 1)[1])["new"], new)
                else:
                    self.assertEqual(output, new + "\n")

    def test_direct_cli_rejects_a_log_under_a_redirected_parent(self):
        self.nest_repo()
        operation = "4fe0e661-37c4-4cb1-b8e4-9c59d872a467"
        heads = self.root / ".git/logs/refs/heads"
        redirected = self.root / "redirected-logs"

        def redirect():
            heads.rename(redirected)
            if os.name == "nt":
                link_arg, target_arg = str(heads).replace("'", "''"), str(redirected).replace("'", "''")
                subprocess.run(["powershell", "-NoProfile", "-Command",
                                f"New-Item -ItemType Junction -Path '{link_arg}' -Target '{target_arg}'"],
                               capture_output=True, check=True)
                self.addCleanup(heads.rmdir)
            else:
                heads.symlink_to(redirected, target_is_directory=True)
                self.addCleanup(heads.unlink)

        output, new = self.direct_output(operation, after_disposal=redirect)
        self.assertIn(operation.encode(), (redirected / "main").read_bytes())
        self.assertEqual(output, new + "\n")

    def test_direct_cli_rejects_a_replaced_log_path(self):
        operation = "b0b2a004-78eb-433a-b967-1a5e0b77427b"
        real_regular = owned.regular
        for phase in ("before-open", "after-read"):
            with self.subTest(phase=phase):
                self.nest_repo(name=phase)
                log = (self.root / ".git/logs/refs/heads/main").resolve()
                observed = 0

                def replace_log():
                    replacement = log.with_name("replacement")
                    replacement.write_bytes(log.read_bytes())
                    info = log.stat()
                    os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
                    replacement.replace(log)

                def sample(path):
                    nonlocal observed
                    if path != log:
                        return real_regular(path)
                    observed += 1
                    if phase == "after-read" and observed == 2:
                        replace_log()
                    info = real_regular(path)
                    if phase == "before-open" and observed == 1:
                        replace_log()
                    return info

                with mock.patch.object(owned, "regular", sample):
                    output, new = self.direct_output(operation)
                self.assertEqual(output, new + "\n")

    def test_direct_cli_rejects_a_log_rewritten_during_read(self):
        self.nest_repo()
        operation = "4d267348-40cd-4e1e-9bff-3239b9a61338"
        log = self.root / ".git/logs/refs/heads/main"
        real_fdopen = os.fdopen

        @contextlib.contextmanager
        def rewrite_after_read(*args, **kwargs):
            with real_fdopen(*args, **kwargs) as file:
                def read(*args):
                    data = file.read(*args)
                    info = log.stat()
                    with log.open("r+b") as changed:
                        changed.write(b"1" if data[:1] != b"1" else b"2")
                    os.utime(log, ns=(info.st_atime_ns, info.st_mtime_ns))
                    return data

                yield mock.Mock(wraps=file, read=read)

        with mock.patch.object(owned.os, "fdopen", rewrite_after_read):
            output, new = self.direct_output(operation)
        self.assertEqual(output, new + "\n")

    def test_direct_cli_suppresses_receipts_for_duplicate_branch_log_claims(self):
        self.nest_repo()
        operation = "5e606720-09ae-40bb-a082-818074038ead"
        args = self.commit_args(ARC_OPERATION, operation)
        self.assertTrue(self.cli(*args).stdout.startswith(b"ARC_PLAN_COMMIT_V1="))
        self.baseline = self.git("rev-parse", "HEAD").strip()
        self.files[0][2] = self.git("rev-parse", "HEAD:plan.md").strip()
        result = self.cli(*self.commit_args(ARC_OPERATION, operation))
        new = self.git("rev-parse", "HEAD").strip()
        self.assertNotEqual(new, self.baseline)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, (new + os.linesep).encode(), b""))
        self.assert_clean()

    def test_direct_cli_losing_claim_cannot_mark_the_winners_publication(self):
        self.nest_repo()
        winner, loser = "7d890e22-59fa-438d-bde5-833514cb3b13", "02cc628d-3fa8-4a3d-aed5-4c01ca1d905a"
        args = self.commit_args(ARC_OPERATION, loser)
        attempts = []

        def compete(event, state):
            if event == "before_publish":
                attempts.append(self.cli(*args))
            if event == "published":
                self.foreign_commit(state)

        with mock.patch.object(owned, "checkpoint", compete):
            result = owned.commit(self.root, "refs/heads/main", self.baseline, self.files, MESSAGE, arc_operation=winner)
        self.assertEqual(len(attempts), 1)
        self.assertEqual((attempts[0].returncode, attempts[0].stdout), (1, b""))
        self.assertIn(b"index.lock", attempts[0].stderr)
        self.assertTrue(result.startswith("ARC_PLAN_COMMIT_V1="))
        payload = json.loads(result.split("=", 1)[1])
        self.assertEqual(payload["operationId"], winner)
        self.assertEqual(payload["new"], self.git("rev-parse", "HEAD^1").strip())
        self.assertNotIn(loser.encode(), (self.root / ".git/logs/refs/heads/main").read_bytes())

    def test_direct_cli_emits_no_receipt_on_failed_reconciliation_or_recovery(self):
        self.nest_repo()
        hook = self.root / ".git/hooks/reference-transaction"
        hook.write_bytes(b'#!/bin/sh\n[ "$1" = committed ] || exit 0\nwhile read -r old new ref; do\n'
                         b'  if [ "$ref" = refs/heads/main ]; then printf x >> .git/index.lock; fi\ndone\n')
        hook.chmod(0o755)
        operation = "7086c14d-4b9a-4cf2-b8d6-99199a509fd7"
        result = self.cli(*self.commit_args(ARC_OPERATION, operation))
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"owned index lock changed", result.stderr)
        self.assertNotIn(b"ARC_PLAN_COMMIT_V1=", result.stderr)
        receipt, state = self.receipt()
        self.assertEqual(state["candidate"], self.git("rev-parse", "HEAD").strip())
        self.assertNotEqual(state["candidate"], self.baseline)
        self.assertIn(operation.encode(), (self.root / ".git/logs/refs/heads/main").read_bytes())
        self.assertEqual(self.git("show", ":plan.md"), "old\n")
        lock = self.root / ".git/index.lock"
        lock.write_bytes((receipt.parent / "prepared.index").read_bytes())
        result = self.cli("recover", str(receipt), "--action", "complete")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        self.assertEqual(self.git("show", ":plan.md"), "new\n")
        self.assert_clean()

    def test_current_locked_snapshot_preserves_staging_after_capture(self):
        def stage(event, state):
            if event == "captured":
                self.write("other.md", b"staged late\n")
                self.git("add", "other.md")
                self.write("other.md", b"unstaged later\n")
        self.run_commit(stage)
        self.assertEqual(self.git("show", ":other.md"), "staged late\n")
        self.assertEqual((self.root / "other.md").read_bytes(), b"unstaged later\n")
        self.assert_clean()

    def test_foreign_advance_before_publish_preserves_its_commit(self):
        foreign = []
        def advance(event, state):
            if event == "captured":
                foreign.append(self.foreign_commit(state))
        with self.assertRaises(owned.Refusal):
            self.run_commit(advance)
        receipt, state = self.receipt()
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), foreign[0])
        self.assertEqual(self.git("show", "HEAD:foreign.md"), "foreign\n")
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertEqual(set(p.name for p in receipt.parent.iterdir()),
                         {"receipt.json", "message", "input-0", "candidate.index", "shared.index", "prepared.index"})
        owned.inventory(receipt.parent, state)
        owned.verify_candidate(receipt.parent, state)

    def test_foreign_advance_after_publish_preserves_all_content(self):
        def advance(event, state):
            if event == "published":
                self.foreign_commit(state)
        self.write("other.md", b"staged\n")
        self.git("add", "other.md")
        self.write("other.md", b"unstaged\n")
        self.run_commit(advance)
        self.assertEqual(self.git("show", "HEAD:foreign.md"), "foreign\n")
        self.assertEqual(self.git("show", "HEAD:plan.md"), "new\n")
        self.assertEqual(self.git("show", ":other.md"), "staged\n")
        self.assertEqual((self.root / "other.md").read_bytes(), b"unstaged\n")
        self.assert_clean()

    def test_real_full_index_commit_is_blocked_across_publication(self):
        attempts = []
        def compete(event, state):
            if event == "published":
                result = self.git("commit", "--allow-empty", "-qm", "foreign", check=False)
                attempts.append(result)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"index.lock", result.stderr)
        self.run_commit(compete)
        self.assertNotEqual(attempts[0].returncode, 0)
        self.assertIn(b"index.lock", attempts[0].stderr)
        self.git("commit", "--allow-empty", "-qm", "after release")
        self.assertEqual(self.git("show", "HEAD:plan.md"), "new\n")
        self.assert_clean()

    def test_windows_binary_lock_roundtrips_lf_bytes_and_parses_before_publish(self):
        # A filename supplies a deterministic LF byte in a valid Git index.
        if os.name == "nt":
            # Windows disallows LF filenames. A staged blob object ID supplies LF instead.
            for number in range(1000):
                self.write("other.md", f"{number}\n".encode())
                blob = self.git("hash-object", "other.md").strip()
                if b"\n" in bytes.fromhex(blob):
                    self.git("add", "other.md")
                    break
        else:
            self.write("line\nname", b"line\n")
            self.git("add", "line\nname")
        observed = []
        real_open = os.open
        flags_used = []
        def opening(path, flags, *args, **kwargs):
            if str(path).endswith("index.lock"):
                flags_used.append(flags)
            return real_open(path, flags, *args, **kwargs)
        def inspect(event, state):
            if event == "before_publish":
                lock = Path(state["index"] + ".lock").read_bytes()
                prepared = (Path(state["index"]).parent / state["recovery_ref"].split("/")[-1] / "prepared.index").read_bytes()
                self.assertIn(b"\n", lock)
                self.assertEqual(lock, prepared)
                self.assertEqual(owned.entries(self.root, state["index"] + ".lock")["plan.md"], state["outputs"]["plan.md"])
                observed.append(True)
        with mock.patch.object(owned.os, "open", opening):
            self.run_commit(inspect)
        self.assertEqual(observed, [True])
        if os.name == "nt":
            self.assertTrue(all(flags & os.O_BINARY for flags in flags_used))

    def test_prepublication_failure_retains_inputs_candidate_and_receipt(self):
        receipt, state = self.failed("before_publish")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        self.assertEqual((receipt.parent / "input-0").read_bytes(), b"new\n")
        self.assertEqual((receipt.parent / "message").read_bytes(), MESSAGE)
        self.assertFalse((self.root / ".git/index.lock").exists())
        owned.verify_candidate(receipt.parent, state)

    def test_publication_interruption_retains_lock_then_completes(self):
        receipt, state = self.failed("published")
        self.assertTrue((self.root / ".git/index.lock").exists())
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), state["candidate"])
        owned.recover(receipt)
        self.assertEqual(self.git("show", ":plan.md"), "new\n")
        self.assert_clean()

    def test_actual_replacement_refusal_retains_state_and_recovery_does_not_bypass_it(self):
        real = os.replace
        def deny(source, target):
            if str(target) == str(self.root / ".git/index"):
                raise PermissionError("fixture permission refusal")
            return real(source, target)
        with mock.patch.object(owned.os, "replace", deny):
            with self.assertRaises(owned.Refusal):
                self.run_commit()
            receipt, state = self.receipt()
            snapshot = (self.root / ".git/index").read_bytes()
            with self.assertRaises(PermissionError):
                owned.recover(receipt)
            self.assertEqual((self.root / ".git/index").read_bytes(), snapshot)
            self.assertTrue((self.root / ".git/index.lock").exists())
            self.assertEqual(self.git("rev-parse", "HEAD").strip(), state["candidate"])
        owned.recover(receipt)
        self.assert_clean()

    def test_rollback_only_moves_unchanged_owned_tip_and_preserves_recovery(self):
        receipt, state = self.failed("published")
        owned.recover(receipt, "rollback")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        self.assertEqual(self.git("show", ":plan.md"), "old\n")
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertTrue(receipt.exists())
        self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), state["candidate"])

    def test_recovery_does_not_rollback_a_foreign_tip(self):
        receipt, state = self.failed("published")
        foreign = self.foreign_commit(state)
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt, "rollback")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), foreign)
        self.assertTrue((self.root / ".git/index.lock").exists())
        owned.recover(receipt)
        self.assert_clean()

    def test_reachable_commit_with_missing_current_owned_blob_refuses_disposal(self):
        def remove(event, state):
            if event == "reconciled":
                self.foreign_commit(state, missing=True)
        with self.assertRaises(owned.Refusal):
            self.run_commit(remove)
        receipt, state = self.receipt()
        self.assertEqual(self.git("merge-base", "--is-ancestor", state["candidate"], "HEAD"), "")
        with self.assertRaisesRegex(owned.Refusal, "current branch changed"):
            owned.recover(receipt)
        self.assertTrue(receipt.exists())

    def test_selected_staging_before_publication_refuses_and_preserves_it(self):
        self.write("plan.md", b"foreign staging\n")
        self.git("add", "plan.md")
        self.write("plan.md", b"new\n")
        with self.assertRaisesRegex(owned.Refusal, "staged entry differs.*plan[.]md"):
            self.run_commit()
        self.assertEqual(self.git("show", ":plan.md"), "foreign staging\n")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        self.receipt()

    def test_selected_staging_after_reconcile_retains_receipt(self):
        def stage(event, state):
            if event == "reconciled":
                self.write("plan.md", b"foreign stage\n")
                self.git("add", "plan.md")
        with self.assertRaisesRegex(owned.Refusal, "staged entry changed"):
            self.run_commit(stage)
        receipt, _ = self.receipt()
        self.assertTrue(receipt.exists())
        self.assertEqual(self.git("show", ":plan.md"), "foreign stage\n")

    def test_changed_shared_index_blocks_recovery(self):
        receipt, _ = self.failed("published")
        data = (self.root / ".git/index").read_bytes()
        (self.root / ".git/index").write_bytes(data + b"foreign")
        with self.assertRaisesRegex(owned.Refusal, "shared index changed"):
            owned.recover(receipt)
        self.assertTrue((self.root / ".git/index.lock").exists())

    def test_foreign_lock_is_never_cleared(self):
        lock = self.root / ".git/index.lock"
        lock.write_bytes(b"foreign lock")
        with self.assertRaises(owned.Refusal):
            self.run_commit()
        self.assertEqual(lock.read_bytes(), b"foreign lock")
        self.receipt()

    def test_discard_unprepared_transaction_preserves_foreign_lock_and_staging(self):
        self.write("other.md", b"foreign staged input\n")
        self.git("add", "other.md")
        self.write("other.md", b"foreign working input\n")
        lock = self.root / ".git/index.lock"
        lock.write_bytes(b"foreign lock")
        with self.assertRaises(owned.Refusal):
            self.run_commit()
        receipt, state = self.receipt()
        self.assertNotIn("prepared.index", state["members"])
        index_before = (self.root / ".git/index").read_bytes()
        head_before = self.git("rev-parse", "HEAD")
        other = self.root / ".git/plan-commit-foreign"
        other.mkdir()
        (other / "keep").write_bytes(b"foreign recovery")
        args = ["recover", str(receipt), "--action", "discard",
                "--receipt-sha256", owned.digest(receipt.read_bytes())]
        self.assertEqual(owned.main([*args, "--dry-run"]), 0)
        self.assertTrue(receipt.exists())
        self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), state["candidate"])
        self.assertEqual(owned.main(args), 0)
        self.assertFalse(receipt.parent.exists())
        self.assertNotEqual(self.git("show-ref", "--verify", state["recovery_ref"], check=False).returncode, 0)
        self.assertEqual((self.root / ".git/index").read_bytes(), index_before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head_before)
        self.assertEqual(lock.read_bytes(), b"foreign lock")
        self.assertEqual(self.git("show", ":other.md"), "foreign staged input\n")
        self.assertEqual((self.root / "other.md").read_bytes(), b"foreign working input\n")
        self.assertEqual((other / "keep").read_bytes(), b"foreign recovery")

    def test_discard_requires_exact_receipt_members_and_recovery_ref(self):
        receipt, state = self.failed("captured")
        sha = owned.digest(receipt.read_bytes())
        with self.assertRaisesRegex(owned.Refusal, "receipt identity"):
            owned.recover(receipt, "discard", receipt_sha256="0" * 64)
        member = receipt.parent / "input-0"
        original = member.read_bytes()
        member.write_bytes(b"changed")
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt, "discard", receipt_sha256=sha)
        member.write_bytes(original)
        extra = receipt.parent / "foreign"
        extra.write_bytes(b"keep")
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt, "discard", receipt_sha256=sha)
        extra.unlink()
        self.git("update-ref", state["recovery_ref"], self.baseline, state["candidate"])
        with self.assertRaisesRegex(owned.Refusal, "recovery ref changed"):
            owned.recover(receipt, "discard", receipt_sha256=sha)
        self.assertTrue(receipt.exists())
        self.assertEqual(member.read_bytes(), original)
        self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), self.baseline)

    def test_discard_prepared_after_failed_publication_preserves_foreign_state(self):
        self.write("other.md", b"foreign staged input\n")
        self.git("add", "other.md")
        self.write("other.md", b"foreign working input\n")
        def advance(event, state):
            if event == "before_publish":
                self.foreign_commit(state)
        with self.assertRaises(owned.Refusal):
            self.run_commit(advance)
        receipt, state = self.receipt()
        self.assertEqual(state["phase"], "prepared")
        self.assertNotIn("lock_identity", state)
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.write("other.md", b"later foreign staging\n")
        self.git("add", "other.md")
        self.write("other.md", b"later foreign working input\n")
        index_before = (self.root / ".git/index").read_bytes()
        head_before = self.git("rev-parse", "HEAD")
        retained = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
        other = self.root / ".git/plan-commit-foreign"
        other.mkdir()
        (other / "keep").write_bytes(b"foreign recovery")
        args = ["recover", str(receipt), "--action", "discard-prepared",
                "--receipt-sha256", owned.digest(receipt.read_bytes())]
        self.assertEqual(owned.main([*args, "--dry-run"]), 0)
        self.assertEqual({p.name: p.read_bytes() for p in receipt.parent.iterdir()}, retained)
        self.assertEqual(owned.main(args), 0)
        self.assertFalse(receipt.parent.exists())
        self.assertNotEqual(self.git("show-ref", "--verify", state["recovery_ref"], check=False).returncode, 0)
        self.assertEqual((self.root / ".git/index").read_bytes(), index_before)
        self.assertEqual(self.git("rev-parse", "HEAD"), head_before)
        self.assertEqual(self.git("show", ":other.md"), "later foreign staging\n")
        self.assertEqual((self.root / "other.md").read_bytes(), b"later foreign working input\n")
        self.assertEqual((self.root / "plan.md").read_bytes(), b"new\n")
        self.assertEqual((other / "keep").read_bytes(), b"foreign recovery")

    def interrupted_receipt(self, prepared, *, release=True):
        self.write("other.md", b"captured unrelated staging\n")
        self.git("add", "other.md")
        lock = self.root / ".git/index.lock"
        real_replace = os.replace
        def replace(source, target):
            if Path(target).name == "receipt.json":
                output = json.loads(Path(source).read_bytes())
                if (prepared and output["phase"] == "prepared") or (not prepared and "error" in output):
                    raise PermissionError("fixture receipt replacement refused")
            return real_replace(source, target)
        def contend(event, state):
            if event == "captured" and not prepared:
                lock.write_bytes(b"foreign fixture writer")
        with mock.patch.object(owned.os, "replace", replace):
            with self.assertRaises((owned.Refusal, PermissionError)):
                self.run_commit(contend)
        receipt, state = self.receipt()
        self.assertEqual(state["phase"], "building")
        self.assertTrue((receipt.parent / "receipt.tmp").exists())
        if release:
            # Only the disposable fixture's writer releases its own exact lock.
            if prepared:
                owned.lock_matches(state, incomplete=True).unlink()
            else:
                self.assertEqual(lock.read_bytes(), b"foreign fixture writer")
                lock.unlink()
        return receipt, state

    def interrupted_args(self, receipt):
        return ["recover", str(receipt), "--action", "discard-interrupted",
                "--receipt-sha256", owned.digest(receipt.read_bytes()),
                "--temporary-sha256", owned.digest((receipt.parent / "receipt.tmp").read_bytes())]

    def interrupted_snapshot(self, receipt):
        return (self.git("rev-parse", "HEAD"), (self.root / ".git/index").read_bytes(),
                {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()},
                {p.name: p.read_bytes() for p in receipt.parent.iterdir() if p.is_file()},
                self.git("for-each-ref", "--format=%(refname) %(objectname)"))

    def refuse_interrupted(self, receipt, reason, args=None):
        before = self.interrupted_snapshot(receipt)
        for dry in ([], ["--dry-run"]):
            error = io.StringIO()
            with contextlib.redirect_stderr(error):
                self.assertEqual(owned.main([*(args or self.interrupted_args(receipt)), *dry]), 1)
            self.assertRegex(error.getvalue(), reason)
            self.assertEqual(self.interrupted_snapshot(receipt), before)

    def dispose_interrupted(self, prepared):
        receipt, state = self.interrupted_receipt(prepared)
        self.foreign_commit(state)
        self.write("other.md", b"later unrelated staging\n")
        self.git("add", "other.md")
        self.write("other.md", b"later working bytes\n")
        foreign = self.root / ".git/plan-commit-foreign"
        foreign.mkdir()
        (foreign / "keep").write_bytes(b"foreign recovery bytes")
        before = self.interrupted_snapshot(receipt)
        args = self.interrupted_args(receipt)
        self.assertEqual(owned.main([*args, "--dry-run"]), 0)
        self.assertEqual(self.interrupted_snapshot(receipt), before)
        self.assertEqual(owned.main(args), 0)
        self.assertFalse(receipt.parent.exists())
        self.assertNotEqual(self.git("show-ref", "--verify", state["recovery_ref"], check=False).returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), before[0])
        self.assertEqual((self.root / ".git/index").read_bytes(), before[1])
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}, before[2])
        self.assertEqual(self.git("show", ":other.md"), "later unrelated staging\n")
        self.assertEqual((foreign / "keep").read_bytes(), b"foreign recovery bytes")

    def test_interrupted_prepared_receipt_disposes_after_branch_advance(self):
        self.dispose_interrupted(True)

    def test_interrupted_lock_error_receipt_disposes_after_branch_advance(self):
        self.dispose_interrupted(False)

    def test_interrupted_discard_refuses_foreign_and_live_locks(self):
        for prepared in (True, False):
            with self.subTest(prepared=prepared):
                if not prepared:
                    self.setUp()
                receipt, _ = self.interrupted_receipt(prepared, release=False)
                lock = self.root / ".git/index.lock"
                original = lock.read_bytes()
                self.refuse_interrupted(receipt, "current index lock")
                self.assertEqual(lock.read_bytes(), original)
                with lock.open("wb") as writer:
                    writer.write(b"live foreign writer")
                    writer.flush()
                    self.refuse_interrupted(receipt, "current index lock")
                    self.assertEqual(lock.read_bytes(), b"live foreign writer")

    def test_interrupted_discard_requires_exact_bytes_and_complete_members(self):
        receipt, _ = self.interrupted_receipt(True)
        args = self.interrupted_args(receipt)
        for flag, reason in (("--receipt-sha256", "receipt identity"),
                             ("--temporary-sha256", "temporary receipt identity")):
            bad = list(args)
            bad[bad.index(flag) + 1] = "0" * 64
            self.refuse_interrupted(receipt, reason, bad)
        originals = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
        for name, data in originals.items():
            with self.subTest(name=name):
                path = receipt.parent / name
                if name == "receipt.json":
                    path.write_bytes(data + b" ")
                    self.refuse_interrupted(receipt, "receipt identity", args)
                elif name == "receipt.tmp":
                    path.write_bytes(data[:-5])
                    self.refuse_interrupted(receipt, "interrupted receipt transition")
                else:
                    path.write_bytes(data + b"altered")
                    self.refuse_interrupted(receipt, "Recovery input changed")
                path.write_bytes(data)
                path.unlink()
                if name not in ("receipt.json", "receipt.tmp"):
                    self.refuse_interrupted(receipt, "Unexpected recovery members")
                path.write_bytes(data)
        extra = receipt.parent / "foreign"
        extra.write_bytes(b"retain")
        self.refuse_interrupted(receipt, "Unexpected recovery members")

    def test_interrupted_discard_rejects_other_transitions_and_ownership(self):
        for prepared in (True, False):
            with self.subTest(prepared=prepared):
                if not prepared:
                    self.setUp()
                receipt, state = self.interrupted_receipt(prepared)
                temporary = receipt.parent / "receipt.tmp"
                original = temporary.read_bytes()
                output = json.loads(original)
                changes = [{"phase": "published"}, {"error": "arbitrary lock error"},
                           {"candidate": self.baseline}, {"foreign": "entry"}]
                if prepared:
                    changes.extend([{"lock_identity": [1, 2]}, {"lock_digest": state["lock_digest"]}])
                for update in changes:
                    temporary.write_bytes((json.dumps(dict(output, **update), sort_keys=True, indent=2) + "\n").encode())
                    self.refuse_interrupted(receipt, "interrupted receipt transition")
                temporary.write_bytes(original)
                mutations = [{"phase": "prepared"}, {"lock_write": False}, {"foreign": "entry"}]
                if prepared:
                    mutations.extend([{"lock_identity": None}, {"lock_digest": "f" * 64}])
                else:
                    mutations.append({"lock_identity": [1, 2]})
                for update in mutations:
                    receipt.write_bytes((json.dumps(dict(state, **update), sort_keys=True, indent=2) + "\n").encode())
                    self.refuse_interrupted(receipt, "building receipt|receipt fields|recorded lock ownership")
                receipt.write_bytes((json.dumps(state, sort_keys=True, indent=2) + "\n").encode())

    def test_interrupted_discard_checks_repository_ref_and_candidate(self):
        receipt, state = self.interrupted_receipt(True)
        temporary = receipt.parent / "receipt.tmp"
        output = json.loads(temporary.read_bytes())
        def write_states(update):
            for path, value in ((receipt, state), (temporary, output)):
                path.write_bytes((json.dumps(dict(value, **update), sort_keys=True, indent=2) + "\n").encode())
        for update, reason in (({"root": str(self.root.parent)}, "not a git repository"),
                               ({"index": str(self.root / "foreign.index")}, "owned scratch directory"),
                               ({"ref": "refs/heads/foreign"}, "checked-out branch"),
                               ({"recovery_ref": "refs/plan-files/recovery/foreign"}, "owned scratch directory"),
                               ({"candidate": self.baseline}, "published candidate"),
                               ({"message_hex": b"wrong".hex()}, "message identity"),
                               ({"baselines": {"plan.md": None}}, "baseline entry")):
            with self.subTest(update=update):
                write_states(update)
                self.refuse_interrupted(receipt, reason)
        write_states({})
        self.git("update-ref", state["recovery_ref"], self.baseline, state["candidate"])
        self.refuse_interrupted(receipt, "recovery ref changed")
        self.git("update-ref", state["recovery_ref"], state["candidate"], self.baseline)
        foreign = "refs/tags/foreign-candidate"
        self.git("update-ref", foreign, state["candidate"])
        self.git("symbolic-ref", state["recovery_ref"], foreign)
        self.refuse_interrupted(receipt, "symbolic recovery ref")
        self.assertEqual(self.git("rev-parse", foreign).strip(), state["candidate"])

    def test_interrupted_discard_checks_captured_entries_including_unrelated(self):
        receipt, state = self.interrupted_receipt(True)
        temporary = receipt.parent / "receipt.tmp"
        output = json.loads(temporary.read_bytes())
        originals = {name: (receipt.parent / name).read_bytes()
                     for name in ("candidate.index", "shared.index", "prepared.index")}
        blob = self.git("hash-object", "-w", "--stdin", data=b"wrong retained entry\n").strip()
        for name, path, reason in (("candidate.index", "other.md", "candidate index"),
                                   ("shared.index", "plan.md", "baseline entry"),
                                   ("prepared.index", "plan.md", "prepared entry"),
                                   ("prepared.index", "other.md", "unrelated captured")):
            with self.subTest(name=name, path=path):
                for item, data in originals.items():
                    (receipt.parent / item).write_bytes(data)
                self.git("update-index", "--cacheinfo", "100644", blob, path, index=receipt.parent / name)
                members = dict(state["members"], **{name: owned.digest((receipt.parent / name).read_bytes())})
                for target, value in ((receipt, state), (temporary, output)):
                    changed = dict(value, members=members)
                    if target == temporary:
                        changed["lock_digest"] = members["prepared.index"]
                    target.write_bytes((json.dumps(changed, sort_keys=True, indent=2) + "\n").encode())
                self.refuse_interrupted(receipt, reason)

    def test_interrupted_discard_refuses_publication_and_rechecks_before_deletion(self):
        receipt, state = self.interrupted_receipt(False)
        for ref in ("refs/heads/published", "refs/tags/published", "refs/remotes/origin/published"):
            self.git("update-ref", ref, state["candidate"])
            self.refuse_interrupted(receipt, "published candidate")
            self.git("update-ref", "-d", ref, state["candidate"])
        real = owned.verify_candidate
        def publish(folder, value, **kwargs):
            real(folder, value, **kwargs)
            self.git("update-ref", "refs/heads/published", state["candidate"])
        before = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
        error = io.StringIO()
        with mock.patch.object(owned, "verify_candidate", publish), contextlib.redirect_stderr(error):
            self.assertEqual(owned.main(self.interrupted_args(receipt)), 1)
        self.assertIn("published candidate", error.getvalue())
        self.assertEqual({p.name: p.read_bytes() for p in receipt.parent.iterdir()}, before)
        self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), state["candidate"])

    def test_interrupted_discard_retains_temporary_changed_during_final_validation(self):
        for prepared in (True, False):
            for kind in ("bytes", "directory"):
                with self.subTest(prepared=prepared, kind=kind):
                    self.setUp()
                    receipt, _ = self.interrupted_receipt(prepared)
                    args = self.interrupted_args(receipt)
                    temporary = receipt.parent / "receipt.tmp"
                    before = self.interrupted_snapshot(receipt)
                    changed = temporary.read_bytes() + b"changed"
                    real = owned.verify_candidate
                    calls = 0
                    def mutate(folder, value, **kwargs):
                        nonlocal calls
                        real(folder, value, **kwargs)
                        calls += 1
                        if calls == 2:
                            if kind == "bytes":
                                temporary.write_bytes(changed)
                            else:
                                temporary.unlink()
                                temporary.mkdir()
                                (temporary / "keep").write_bytes(changed)
                    error = io.StringIO()
                    with mock.patch.object(owned, "verify_candidate", mutate), contextlib.redirect_stderr(error):
                        result = owned.main(args)
                    self.assertEqual(calls, 2)
                    after = self.interrupted_snapshot(receipt)
                    members = dict(before[3])
                    if kind == "bytes":
                        members["receipt.tmp"] = changed
                        self.assertIn("temporary receipt identity changed", error.getvalue())
                    else:
                        members.pop("receipt.tmp")
                        self.assertTrue(temporary.is_dir())
                        self.assertEqual((temporary / "keep").read_bytes(), changed)
                        self.assertIn("Expected an ordinary file", error.getvalue())
                    self.assertEqual(after, (*before[:3], members, before[4]))
                    self.assertEqual(result, 1)

    def test_interrupted_discard_retains_inputs_when_lock_appears_during_final_validation(self):
        for prepared in (True, False):
            with self.subTest(prepared=prepared):
                self.setUp()
                receipt, _ = self.interrupted_receipt(prepared)
                args = self.interrupted_args(receipt)
                before = self.interrupted_snapshot(receipt)
                lock = self.root / ".git/index.lock"
                real = owned.verify_candidate
                calls = 0
                def contend(folder, value, **kwargs):
                    nonlocal calls
                    real(folder, value, **kwargs)
                    calls += 1
                    if calls == 2:
                        lock.write_bytes(b"live foreign writer")
                error = io.StringIO()
                with mock.patch.object(owned, "verify_candidate", contend), contextlib.redirect_stderr(error):
                    result = owned.main(args)
                self.assertEqual(calls, 2)
                self.assertEqual(lock.read_bytes(), b"live foreign writer")
                self.assertEqual(self.interrupted_snapshot(receipt), before)
                self.assertEqual(result, 1)
                self.assertIn("current index lock", error.getvalue())

    def test_discard_prepared_refuses_current_locks_interrupted_output_and_publication(self):
        receipt, state = self.failed("before_publish")
        sha = owned.digest(receipt.read_bytes())
        retained = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
        lock = self.root / ".git/index.lock"
        lock.write_bytes(b"foreign lock")
        with self.assertRaisesRegex(owned.Refusal, "index lock"):
            owned.recover(receipt, "discard-prepared", receipt_sha256=sha)
        self.assertEqual(lock.read_bytes(), b"foreign lock")
        lock.unlink()
        temporary = receipt.parent / "receipt.tmp"
        temporary.write_bytes(receipt.read_bytes())
        with self.assertRaisesRegex(owned.Refusal, "interrupted receipt"):
            owned.recover(receipt, "discard-prepared", receipt_sha256=sha)
        self.assertEqual(temporary.read_bytes(), retained["receipt.json"])
        temporary.unlink()
        self.git("update-ref", "refs/heads/published", state["candidate"])
        with self.assertRaisesRegex(owned.Refusal, "published"):
            owned.recover(receipt, "discard-prepared", receipt_sha256=sha)
        self.assertEqual({p.name: p.read_bytes() for p in receipt.parent.iterdir()}, retained)
        self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), state["candidate"])

    def test_discard_prepared_requires_released_preparation_metadata(self):
        receipt, state = self.failed("before_publish")
        for update in ({"phase": "building"}, {"lock_identity": [1, 2]},
                       {"lock_write": False}, {"lock_digest": "0" * 64}):
            with self.subTest(update=update):
                owned.save(receipt.parent, dict(state, **update))
                sha = owned.digest(receipt.read_bytes())
                with self.assertRaisesRegex(owned.Refusal, "released lock ownership"):
                    owned.recover(receipt, "discard-prepared", receipt_sha256=sha)
                self.assertTrue(receipt.exists())
                self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), state["candidate"])

    def test_discard_prepared_checks_captured_baselines_outputs_and_unrelated_entries(self):
        receipt, state = self.failed("before_publish")
        originals = {name: (receipt.parent / name).read_bytes()
                     for name in ("shared.index", "prepared.index")}
        blob = self.git("hash-object", "-w", "--stdin", data=b"changed captured entry\n").strip()
        for name, path, reason in (("shared.index", "plan.md", "baseline entry"),
                                   ("prepared.index", "plan.md", "prepared entry"),
                                   ("prepared.index", "other.md", "unrelated captured")):
            with self.subTest(index=name, path=path):
                for member, data in originals.items():
                    (receipt.parent / member).write_bytes(data)
                index = receipt.parent / name
                self.git("update-index", "--add", "--cacheinfo", "100644", blob, path, index=index)
                changed = json.loads(json.dumps(state))
                changed["members"][name] = owned.digest(index.read_bytes())
                changed["lock_digest"] = changed["members"]["prepared.index"]
                owned.save(receipt.parent, changed)
                sha = owned.digest(receipt.read_bytes())
                with self.assertRaisesRegex(owned.Refusal, reason):
                    owned.recover(receipt, "discard-prepared", receipt_sha256=sha)
                self.assertTrue(receipt.exists())
                self.assertEqual(self.git("rev-parse", state["recovery_ref"]).strip(), state["candidate"])

    def test_discard_refuses_symbolic_recovery_ref_and_preserves_its_target(self):
        receipt, state = self.failed("captured")
        foreign = "refs/tags/foreign-candidate"
        self.git("update-ref", foreign, state["candidate"])
        self.git("symbolic-ref", state["recovery_ref"], foreign)
        with self.assertRaisesRegex(owned.Refusal, "symbolic"):
            owned.recover(receipt, "discard", receipt_sha256=owned.digest(receipt.read_bytes()))
        self.assertEqual(self.git("rev-parse", foreign).strip(), state["candidate"])
        self.assertTrue(receipt.exists())

    def test_discard_refuses_published_candidate_and_prepared_transaction(self):
        receipt, state = self.failed("captured")
        sha = owned.digest(receipt.read_bytes())
        self.git("update-ref", "refs/heads/published", state["candidate"])
        with self.assertRaisesRegex(owned.Refusal, "published"):
            owned.recover(receipt, "discard", receipt_sha256=sha)
        self.assertTrue(receipt.exists())
        self.git("update-ref", "-d", "refs/heads/published", state["candidate"])
        state["lock_identity"] = [1, 2]
        owned.save(receipt.parent, state)
        with self.assertRaisesRegex(owned.Refusal, "unprepared"):
            owned.recover(receipt, "discard", receipt_sha256=owned.digest(receipt.read_bytes()))
        self.assertTrue(receipt.exists())

    def test_changed_owned_lock_blocks_recovery(self):
        receipt, _ = self.failed("published")
        lock = self.root / ".git/index.lock"
        lock.write_bytes(b"foreign lock")
        with self.assertRaisesRegex(owned.Refusal, "lock changed"):
            owned.recover(receipt)
        self.assertEqual(lock.read_bytes(), b"foreign lock")

    def test_unexpected_member_blocks_all_deletion(self):
        def add(event, state):
            if event == "reconciled":
                folder = Path(state["index"]).parent / state["recovery_ref"].split("/")[-1]
                (folder / "foreign").write_bytes(b"keep")
        with self.assertRaisesRegex(owned.Refusal, "Unexpected recovery members"):
            self.run_commit(add)
        receipt, state = self.receipt()
        self.assertTrue((receipt.parent / "input-0").exists())
        self.assertEqual((receipt.parent / "foreign").read_bytes(), b"keep")

    def test_junction_member_is_not_followed(self):
        receipt, state = self.failed("published")
        target = self.root / "target"
        target.mkdir()
        (target / "keep").write_bytes(b"safe")
        link = receipt.parent / "foreign-link"
        if os.name == "nt":
            link_arg, target_arg = str(link).replace("'", "''"), str(target).replace("'", "''")
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            f"New-Item -ItemType Junction -Path '{link_arg}' -Target '{target_arg}'"],
                           capture_output=True, check=True)
            self.addCleanup(lambda: subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True))
        else:
            link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt)
        self.assertEqual((target / "keep").read_bytes(), b"safe")
        self.assertTrue((receipt.parent / "input-0").exists())

    def test_false_completion_of_unpublished_candidate_cannot_delete(self):
        receipt, state = self.failed("before_publish")
        with self.assertRaises((owned.Refusal, FileNotFoundError)):
            owned.recover(receipt)
        self.assertTrue(receipt.exists())
        owned.verify_candidate(receipt.parent, state)

    def test_normalized_git_blobs_and_executable_mode(self):
        self.write(".gitattributes", b"plan.md text eol=lf\n")
        self.write("plan.md", b"new\r\n")
        self.files[0][1] = owned.digest(b"new\r\n")
        self.files[0][4] = "100755"
        self.run_commit()
        self.assertEqual(self.git("show", "HEAD:plan.md"), "new\n")
        self.assertTrue(self.git("ls-tree", "HEAD", "plan.md").startswith("100755"))

    def test_exact_inputs_and_provenance_are_required(self):
        for mutation in (lambda: self.files[0].__setitem__(1, "wrong"),
                         lambda: self.files[0].__setitem__(2, "wrong"),
                         lambda: self.files[0].__setitem__(0, "../plan.md")):
            original = [list(item) for item in self.files]
            mutation()
            with self.assertRaises(owned.Refusal):
                self.run_commit()
            self.files = original
        with self.assertRaises(owned.Refusal):
            owned.commit(self.root, "refs/heads/main", self.baseline, self.files, b"no provenance\n")
        self.assert_clean()

    def test_new_file_uses_explicit_absence(self):
        self.write("new.md", b"added\n")
        self.files = [["new.md", owned.digest(b"added\n"), "absent", "absent", "100644"]]
        self.run_commit()
        self.assertEqual(self.git("show", "HEAD:new.md"), "added\n")
        self.assert_clean()

    def test_split_index_preserves_unrelated_staging(self):
        self.git("update-index", "--split-index")
        self.write("other.md", b"split staged\n")
        self.git("add", "other.md")
        self.run_commit()
        self.assertEqual(self.git("show", ":other.md"), "split staged\n")
        self.assert_clean()

    def test_recovery_after_index_replace_before_receipt_update(self):
        real = owned.save
        def interrupt(folder, state):
            if state["phase"] == "reconciled":
                raise KeyboardInterrupt("replacement completed before receipt update")
            return real(folder, state)
        with mock.patch.object(owned, "save", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_commit()
        receipt, state = self.receipt()
        self.assertEqual(state["phase"], "published")
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertEqual(self.git("show", ":plan.md"), "new\n")
        owned.recover(receipt)
        self.assert_clean()

    def test_partial_lock_write_and_fsync_failure_keep_complete_recovery(self):
        real_write = os.write
        real_fsync = os.fsync
        for fault in ("partial", "fsync"):
            with self.subTest(fault=fault):
                calls = []
                def write(fd, data):
                    if not calls:
                        calls.append(True)
                        return real_write(fd, data[:8])
                    raise OSError("fixture partial write")
                def fsync(fd):
                    lock = self.root / ".git/index.lock"
                    if lock.exists() and os.fstat(fd).st_ino == lock.stat().st_ino:
                        raise OSError("fixture fsync failure")
                    return real_fsync(fd)
                with mock.patch.object(owned.os, "write", write if fault == "partial" else real_write), \
                     mock.patch.object(owned.os, "fsync", fsync if fault == "fsync" else real_fsync):
                    with self.assertRaises((owned.Refusal, OSError)):
                        self.run_commit()
                receipt, state = self.receipt()
                self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
                owned.inventory(receipt.parent, state)
                self.assertEqual(set(state["members"]), {"message", "input-0", "candidate.index", "shared.index", "prepared.index"})
                if (self.root / ".git/index.lock").exists():
                    owned.recover(receipt, "rollback")
                # Retained recovery belongs to this case, separate from the next case.
                if fault == "partial":
                    self.setUp()

    def test_unpublished_hard_interruption_recovers_only_owned_partial_lock(self):
        real_write = os.write
        def write(fd, data):
            return real_write(fd, data[:8])
        def interrupt(event, state):
            if event == "lock_write_progress":
                raise KeyboardInterrupt("fixture stopped during lock write")
        with mock.patch.object(owned.os, "write", write):
            with self.assertRaises(KeyboardInterrupt):
                self.run_commit(interrupt)
        receipt, state = self.receipt()
        owned.inventory(receipt.parent, state)
        self.assertEqual((self.root / ".git/index.lock").stat().st_size, 8)
        owned.recover(receipt, "rollback")
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        self.assertTrue(receipt.exists())

    def test_rollback_retry_after_its_ref_cas_checks_index_and_lock(self):
        receipt, state = self.failed("published")
        def interrupt(event, state):
            if event == "rollback_ref_restored":
                raise KeyboardInterrupt("fixture stopped after rollback CAS")
        with mock.patch.object(owned, "checkpoint", interrupt):
            with self.assertRaises(KeyboardInterrupt):
                owned.recover(receipt, "rollback")
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        original = (self.root / ".git/index").read_bytes()
        (self.root / ".git/index").write_bytes(original + b"foreign")
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt, "rollback")
        (self.root / ".git/index").write_bytes(original)
        owned.recover(receipt, "rollback")
        self.assertFalse((self.root / ".git/index.lock").exists())
        self.assertTrue(receipt.exists())

    def test_disposal_resumes_after_ref_and_member_removal(self):
        for event in ("disposal_ref_removed", "disposal_member_removed"):
            with self.subTest(event=event):
                receipt, state = self.failed("reconciled")
                def interrupt(current, state):
                    if current == event:
                        raise KeyboardInterrupt("fixture disposal interrupted")
                with mock.patch.object(owned, "checkpoint", interrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        owned.recover(receipt)
                (receipt.parent / "foreign").write_bytes(b"keep")
                remaining = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
                with self.assertRaises(owned.Refusal):
                    owned.recover(receipt)
                self.assertEqual({p.name: p.read_bytes() for p in receipt.parent.iterdir()}, remaining)
                (receipt.parent / "foreign").unlink()
                owned.recover(receipt)
                self.assert_clean()
                if event == "disposal_ref_removed":
                    self.setUp()

    def test_false_disposal_phase_does_not_grant_deletion(self):
        receipt, state = self.failed("before_publish")
        state["phase"] = "disposing"
        owned.save(receipt.parent, state)
        before = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt)
        self.assertEqual({p.name: p.read_bytes() for p in receipt.parent.iterdir()}, before)

    def test_partial_disposal_receipt_cannot_claim_a_foreign_member(self):
        receipt, state = self.failed("reconciled")
        foreign = receipt.parent.parent / "foreign-recovery-input"
        foreign.write_bytes(b"keep")
        state["phase"] = "disposing"
        state["members"]["../foreign-recovery-input"] = owned.digest(b"keep")
        owned.save(receipt.parent, state)
        before = {p.name: p.read_bytes() for p in receipt.parent.iterdir()}
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt)
        self.assertEqual(foreign.read_bytes(), b"keep")
        self.assertEqual({p.name: p.read_bytes() for p in receipt.parent.iterdir()}, before)

    def test_interrupted_receipt_output_is_exact_or_retained(self):
        receipt, state = self.failed("published")
        output = receipt.parent / "receipt.tmp"
        output.write_bytes(b"foreign partial output")
        before = output.read_bytes()
        with self.assertRaises(owned.Refusal):
            owned.recover(receipt)
        self.assertEqual(output.read_bytes(), before)
        # A completed write of the current persisted receipt is independently recognizable.
        output.write_bytes(receipt.read_bytes())
        owned.recover(receipt)
        self.assert_clean()

    def test_baseline_case_alias_refuses_before_scratch(self):
        self.files[0] = ["PLAN.md", owned.digest(b"new\n"), "absent", "absent", "100644"]
        with self.assertRaisesRegex(owned.Refusal, "aliases"):
            self.run_commit()
        self.assertEqual(self.git("ls-tree", "HEAD", "plan.md").split()[2], self.blob)
        self.assert_clean()

    def test_canonical_root_allows_linked_ancestors_but_not_selected_links(self):
        link = self.root / "access"
        if os.name == "nt":
            result = subprocess.run(["powershell", "-NoProfile", "-Command",
                                     f"New-Item -ItemType Junction -Path '{link}' -Target '{self.root}'"], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.addCleanup(lambda: subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True))
        else:
            link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(owned.Refusal):
            owned.commit(self.root, "refs/heads/main", self.baseline,
                         [["access/plan.md", owned.digest(b"new\n"), "absent", "absent", "100644"]], MESSAGE)
        owned.commit(link, "refs/heads/main", self.baseline, self.files, MESSAGE)
        self.assert_clean()

    def test_index_permissions_survive_replacement_and_recovery(self):
        if os.name == "nt":
            # Check the portable mode handoff. Native POSIX permission behavior needs POSIX.
            with mock.patch.object(owned.os, "chmod", wraps=os.chmod) as chmod:
                self.run_commit()
            self.assertTrue(any(str(call.args[0]).endswith("index.lock") for call in chmod.call_args_list))
        else:
            os.chmod(self.root / ".git/index", 0o660)
            receipt, state = self.failed("published")
            owned.recover(receipt)
            self.assertEqual(stat.S_IMODE((self.root / ".git/index").stat().st_mode), 0o660)

    def install_hooks(self):
        references = Path(os.environ.get("PLAN_COMMIT_REFERENCE_ROOT", Path(__file__).parent.parent / "references"))
        hooks = self.root / ".githooks"
        hooks.mkdir()
        for name in ("pre-commit", "commit-msg"):
            target = hooks / name
            target.write_bytes((references / name).read_bytes())
            target.chmod(0o755)
        self.git("config", "core.hooksPath", ".githooks")
        return hooks

    def test_configured_reference_hooks_and_message_arguments_use_private_index(self):
        hooks = self.install_hooks()
        reference = hooks / "pre-commit-reference"
        reference.write_bytes((hooks / "pre-commit").read_bytes())
        (hooks / "pre-commit").write_bytes(b'#!/bin/sh\nsh .githooks/pre-commit-reference || exit 30\n[ "$(git show :plan.md)" = new ] || exit 31\nprintf private > hook-pre\n')
        prepare = hooks / "prepare-commit-msg"
        prepare.write_bytes(b'#!/bin/sh\n[ "$#" = 2 ] && [ "$2" = message ] && [ -f "$1" ] || exit 32\nprintf prepare > hook-prepare\n')
        prepare.chmod(0o755)
        with (hooks / "commit-msg").open("ab") as output:
            output.write(b'\n[ "$#" = 1 ] && [ -f "$1" ] || exit 33\nprintf message > hook-message\n')
        self.write("other.md", b"foreign staged\n")
        self.git("add", "other.md")
        self.run_commit()
        for name in ("pre", "prepare", "message"):
            self.assertTrue((self.root / ("hook-" + name)).exists())
        self.assertEqual(self.git("show", ":other.md"), "foreign staged\n")
        self.assert_clean()

    def test_hook_rejection_and_message_or_index_mutation_refuse_publication(self):
        hooks = self.install_hooks()
        for body in (b'exit 42\n', b'printf changed >> "$1"\n', b'git update-index --force-remove plan.md\n'):
            target = hooks / "prepare-commit-msg"
            target.write_bytes(b"#!/bin/sh\n" + body)
            target.chmod(0o755)
            with self.assertRaises(owned.Refusal):
                self.run_commit()
            self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.baseline)
        self.assertEqual(len(self.receipts()), 3)

    def test_provenance_matches_standalone_copied_hook(self):
        hooks = self.install_hooks()
        messages = [MESSAGE, MESSAGE.replace(b"fixture", b"unknown-model"),
                    MESSAGE.replace(b"fixture", b"fixture (custom)"),
                    MESSAGE.replace(b"11111111-2222-4333-8444-555555555555", b"11111111222243338444555555555555"),
                    MESSAGE.replace(b"11111111-2222-4333-8444-555555555555", b"{11111111-2222-4333-8444-555555555555}"),
                    MESSAGE.replace(b"fixture (effort high, test)", b"unknown"),
                    MESSAGE.replace(b"Agent-Session:", b"\nAgent-Session:")]
        for message in messages:
            self.write("message.txt", message)
            result = self.git("hook", "run", "commit-msg", "--", str(self.root / "message.txt"), check=False)
            try:
                owned.validate_message(self.root, message)
                admitted = True
            except owned.Refusal:
                admitted = False
            self.assertEqual(admitted, result.returncode == 0, message)


if __name__ == "__main__":
    unittest.main()
