import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "carrycwd.py"


class RealGitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="carrycwd-")
        self.addCleanup(self.temp.cleanup)
        # Use the physical path even under macOS /var or Windows short-name aliases.
        self.base = Path(self.temp.name).resolve(strict=True)
        self.origin = self.base / "primary tree"
        self.other = self.base / "feature tree"
        self.origin.mkdir()
        self.suffix = Path("apps") / "mobile app"
        app = self.origin / self.suffix
        app.mkdir(parents=True)
        (app / "README.md").write_text("fixture", encoding="utf-8")
        self.env = dict(os.environ, PYTHONUTF8="1")
        self.git(self.origin, "init", "-q", "-b", "main")
        self.git(self.origin, "add", ".")
        self.git(self.origin, "commit", "-qm", "base fixture")
        self.head = self.git(self.origin, "rev-parse", "HEAD").strip()
        self.git(self.origin, "worktree", "add", "-q", "-b", "feature/mobile", str(self.other))

    def git(self, cwd, *args):
        return subprocess.check_output(
            ["git", "-C", str(cwd), "-c", "user.name=CarryCwd Test",
             "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false", *args],
            text=True, env=self.env, timeout=15)

    def cli(self, *args, source=None, explicit=True, env=None):
        source = source or (self.origin / self.suffix)
        return subprocess.run([sys.executable, "-B", str(CLI),
                               *(["--from", str(source)] if explicit else []), *args],
                              cwd=source, env=env or self.env, capture_output=True,
                              text=True, encoding="utf-8", timeout=20)

    def test_branch_preserves_subproject_spaces_and_returns_actual_head(self):
        result = self.cli("--branch", "feature/mobile", "--expect-head", self.head, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads(result.stdout)
        self.assertEqual(Path(receipt["cwd"]), self.other / self.suffix)
        self.assertEqual(Path(receipt["worktree"]), self.other)
        self.assertEqual(receipt["project"], self.suffix.as_posix())
        self.assertEqual((receipt["branch"], receipt["head"]), ("feature/mobile", self.head))
        self.assertEqual(self.git(self.origin, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.other, "status", "--porcelain"), "")

    def test_plain_output_defaults_to_current_directory(self):
        result = self.cli("--worktree", str(self.other), explicit=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.other / self.suffix))
        self.assertEqual(result.stderr, "")

    def test_nested_unicode_path_round_trips(self):
        sub = self.suffix / "caf\u00e9"
        (self.origin / sub).mkdir()
        (self.other / sub).mkdir()
        result = self.cli("--branch", "feature/mobile", "--json", source=self.origin / sub)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(json.loads(result.stdout)["cwd"]), self.other / sub)

    def test_absent_subproject_does_not_fall_back(self):
        (self.other / self.suffix / "README.md").unlink()
        (self.other / self.suffix).rmdir()
        result = self.cli("--branch", "feature/mobile")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("Not falling back", result.stderr)

    def test_nonregistered_repository_and_unchecked_branch_refused(self):
        outsider = self.base / "unrelated"
        outsider.mkdir()
        self.git(outsider, "init", "-q")
        self.git(self.origin, "branch", "not-checked-out")
        for args in (("--worktree", str(outsider)), ("--branch", "not-checked-out")):
            result = self.cli(*args)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")

    def test_detached_worktree_can_be_selected_by_path(self):
        self.git(self.other, "switch", "-q", "--detach")
        result = self.cli("--worktree", str(self.other), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(json.loads(result.stdout)["branch"])

    def test_wrong_commit_is_refused(self):
        result = self.cli("--branch", "feature/mobile", "--expect-head", "0" * 40)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("not the requested commit", result.stderr)

    def test_project_nested_repo_is_refused(self):
        self.git(self.other / self.suffix, "init", "-q")
        result = self.cli("--branch", "feature/mobile")
        self.assertEqual(result.returncode, 2)
        self.assertIn("nested repository", result.stderr)

    def test_git_environment_cannot_silently_retarget_source(self):
        polluted = dict(self.env, GIT_DIR=str(self.origin / ".git"), GIT_WORK_TREE=str(self.origin))
        result = self.cli("--branch", "main", source=self.other / self.suffix, env=polluted)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.origin / self.suffix))

    def test_symlink_outside_destination_is_refused(self):
        src = self.origin / "extras"
        src.mkdir()
        outside = self.base / "outside"
        outside.mkdir()
        try:
            (self.other / "extras").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"creating an isolated symlink is unavailable: {exc}")
        result = self.cli("--branch", "feature/mobile", source=src)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
