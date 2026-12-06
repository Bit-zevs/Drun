import tempfile
import unittest
from pathlib import Path

from drun.workspace import Workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.workspace = Workspace(self.root)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_write_and_read_nested_file(self):
        written = self.workspace.write("notes/today.txt", "hello")
        self.assertEqual(written, str(Path("notes/today.txt")))
        self.assertEqual(self.workspace.read("notes/today.txt"), "hello")

    def test_rejects_path_outside_workspace(self):
        with self.assertRaises(ValueError):
            self.workspace.path("../outside.txt")

    def test_loads_instructions_from_nested_directory_and_root(self):
        (self.root / "AGENTS.md").write_text("root rules", encoding="utf-8")
        nested = self.root / "project"
        nested.mkdir()
        (nested / "AGENTS.override.md").write_text("project rules", encoding="utf-8")

        result = self.workspace.instructions("project/source.py")

        self.assertEqual(result["AGENTS.md"], "root rules")
        self.assertEqual(result[str(Path("project/AGENTS.override.md"))], "project rules")

    def test_tree_excludes_git_and_cache_directories(self):
        visible = self.root / "src"
        visible.mkdir()
        (visible / "app.py").write_text("pass", encoding="utf-8")
        (self.root / ".git").mkdir()
        (self.root / "__pycache__").mkdir()

        result = self.workspace.tree(".")

        self.assertIn("src/", result)
        self.assertIn(str(Path("src/app.py")), result)
        self.assertNotIn(".git/", result)
        self.assertNotIn("__pycache__/", result)

    def test_discovers_and_loads_skill(self):
        skill_dir = self.root / ".agents" / "skills" / "daily-brief"
        skill_dir.mkdir(parents=True)
        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text(
            "---\nname: daily-brief\ndescription: Prepare a daily summary\n---\nInstructions",
            encoding="utf-8",
        )

        catalog = self.workspace.skills()

        self.assertIn("daily-brief", catalog)
        self.assertEqual(self.workspace.skill("daily-brief"), skill_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
