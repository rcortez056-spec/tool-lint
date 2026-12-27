import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tool_lint.__main__ import main
from tool_lint.core import check, load_functions, load_tools

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run(code, properties, required=(), name="f", description="x"):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder, "code.py")
        source.write_text(code, encoding="utf-8")
        listing = Path(folder, "tools.json")
        listing.write_text(json.dumps([{
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(required)}}]), encoding="utf-8")
        return [(f.level, f.message) for f in check(load_tools(listing), load_functions([source]))]


STRING = {"type": "string"}


class ToolLintTests(unittest.TestCase):
    def one(self, found, level, text):
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0][0], level)
        self.assertIn(text, found[0][1])

    def test_matching_tool_is_clean(self):
        self.assertEqual(run("def f(a: str, b: int = 1): pass",
                             {"a": STRING, "b": {"type": "integer"}}, ["a"]), [])

    def test_missing_function(self):
        self.one(run("def g(): pass", {}), "error", "no function")

    def test_parameter_the_function_does_not_accept(self):
        self.one(run("def f(): pass", {"a": STRING}), "error", "does not accept")

    def test_kwargs_accepts_extra_names(self):
        self.assertEqual(run("def f(**kw): pass", {"a": STRING}), [])

    def test_required_parameter_not_listed(self):
        self.one(run("def f(a): pass", {}), "error", "never mentions")

    def test_required_parameter_marked_optional(self):
        self.one(run("def f(a: str): pass", {"a": STRING}), "error", "optional")

    def test_keyword_only_parameters(self):
        self.one(run("def f(*, a: str): pass", {}), "error", "never mentions")

    def test_positional_only_parameter(self):
        self.one(run("def f(a, /): pass", {"a": STRING}, ["a"]), "error", "positional-only")

    def test_type_mismatch(self):
        self.one(run("def f(a: int): pass", {"a": STRING}, ["a"]), "error", "integer in the code")

    def test_integer_schema_fits_float_parameter_only_one_way(self):
        self.assertEqual(run("def f(a: float): pass", {"a": {"type": "integer"}}, ["a"]), [])
        self.one(run("def f(a: int): pass", {"a": {"type": "number"}}, ["a"]), "error", "number")

    def test_optional_and_union_with_none(self):
        for hint in ("Optional[str]", "str | None", "'str'", "Annotated[str, 'x']"):
            code = f"def f(a: {hint} = None): pass"
            self.assertEqual(run(code, {"a": {"type": ["string", "null"]}}), [], hint)

    def test_unknown_hint_is_not_guessed(self):
        self.assertEqual(run("def f(a: Money): pass", {"a": STRING}, ["a"]), [])

    def test_enum_differences(self):
        code = "def f(a: Literal['x', 'y'] = 'x'): pass"
        found = run(code, {"a": {"type": "string", "enum": ["x", "z"]}})
        self.assertEqual([level for level, _ in found], ["error", "warning"])
        self.one(run(code, {"a": STRING}), "warning", "no enum")

    def test_self_is_skipped_but_not_for_static_methods(self):
        self.assertEqual(run("class T:\n def f(self, a: str): pass", {"a": STRING}, ["a"]), [])
        self.assertEqual(run("class T:\n @staticmethod\n def f(a: str): pass",
                             {"a": STRING}, ["a"]), [])

    def test_two_functions_with_one_name_are_not_guessed(self):
        self.one(run("def f(): pass\nclass T:\n def f(self): pass", {}), "warning", "more than one")

    def test_missing_description(self):
        self.one(run("def f(): pass", {}, description=""), "warning", "no description")

    def test_code_is_never_run(self):
        self.assertEqual(run("raise SystemExit('ran')\ndef f(): pass", {}), [])

    def test_openai_and_mcp_shapes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "t.json")
            path.write_text(json.dumps([
                {"type": "function", "function": {"name": "a", "parameters": {}}},
                {"name": "b", "inputSchema": {"properties": {"q": STRING}}}]))
            tools = load_tools(path)
        self.assertEqual([t["name"] for t in tools], ["a", "b"])
        self.assertIn("q", tools[1]["properties"])

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return main(list(args)), out.getvalue()

    def test_example_finds_the_planted_problems(self):
        code, out = self.cli(str(EXAMPLES / "tools.json"), str(EXAMPLES / "agent.py"))
        self.assertEqual(code, 1)
        self.assertIn("4 tools checked, 6 errors, 0 warnings", out)

    def test_bad_input_exits_2(self):
        code, out = self.cli("nope.json", str(EXAMPLES / "agent.py"))
        self.assertEqual(code, 2)
        self.assertIn("tool-lint:", out)


if __name__ == "__main__":
    unittest.main()
