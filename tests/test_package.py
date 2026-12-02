"""Rules every file in the package keeps: size limits and neutrality."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "frc_dev"
TEXT = [*PACKAGE.rglob("*.py"), ROOT / "README.md", ROOT / "DESIGN.md", ROOT / "AGENTS.md"]
# /home/lvuser is the robot's own account (WPILib's log folder on the robot), not anyone's machine.
MACHINE_PATH = re.compile(r"[A-Za-z]:\\Users\\|/home/(?!lvuser/)[a-z]|/Users/[A-Za-z]")


def too_long(source, module_limit=600, function_limit=120):
    """Lines over the limits in one module's source: the module itself, then each function."""
    found = []
    if len(source.splitlines()) > module_limit:
        found.append("module")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno - node.lineno + 1 > function_limit:
            found.append(node.name)
    return found


class Size(unittest.TestCase):
    def test_modules_and_functions_stay_small(self):
        """Catches a module over 600 lines or a function over 120 lines."""
        for path in PACKAGE.rglob("*.py"):
            self.assertEqual(too_long(path.read_text(encoding="utf-8")), [], path.name)

    def test_control_size_check_can_fail(self):
        """Control: a 121-line function must be caught, so the check above can fail."""
        body = "def f():\n" + "    x = 1\n" * 120
        self.assertEqual(too_long(body), ["f"])


class Neutral(unittest.TestCase):
    def test_no_machine_paths(self):
        """Catches a path from someone's machine left in the code or docs."""
        for path in TEXT:
            self.assertIsNone(MACHINE_PATH.search(path.read_text(encoding="utf-8")), path.name)

    def test_control_machine_path_is_caught(self):
        """Control: a home-folder path must match, so the check above can fail."""
        self.assertIsNotNone(MACHINE_PATH.search(r"C:\Users\someone\robot"))
        self.assertIsNotNone(MACHINE_PATH.search("/home/someone/robot"))
        self.assertIsNone(MACHINE_PATH.search("/home/lvuser/logs"))


if __name__ == "__main__":
    unittest.main()
