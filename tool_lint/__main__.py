import argparse
import json
import sys
from dataclasses import asdict

from .core import check, load_functions, load_tools


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="tool-lint",
        description="Check that a tool list still matches the Python code behind it.")
    parser.add_argument("tools", help="JSON file with the tool definitions")
    parser.add_argument("code", nargs="+", help="Python files or folders with the functions")
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    args = parser.parse_args(argv)
    try:
        tools = load_tools(args.tools)
        findings = check(tools, load_functions(args.code))
    except (OSError, ValueError) as error:
        print(f"tool-lint: {error}", file=sys.stderr)
        return 2
    errors = sum(f.level == "error" for f in findings)
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f"{f.level.upper():8}{f.tool}: {f.message}")
        print(f"{len(tools)} tools checked, {errors} errors, {len(findings) - errors} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
