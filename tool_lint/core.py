"""Compare tool definitions (JSON) with Python functions, without running the code."""
from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Finding:
    level: str  # "error" or "warning"
    tool: str
    message: str


@dataclass
class Param:
    kind: str | None  # JSON Schema type, or None if we cannot tell
    required: bool
    choices: list | None = None
    positional_only: bool = False


@dataclass
class Function:
    where: str
    params: dict
    takes_any: bool  # has **kwargs


def load_tools(path):
    """Read OpenAI, Anthropic or MCP style tool lists. Raises ValueError if unreadable."""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("tools")
    if not isinstance(data, list) or not data:
        raise ValueError('expected a list of tools, or {"tools": [...]}')
    tools = []
    for number, item in enumerate(data, 1):
        if isinstance(item, dict) and isinstance(item.get("function"), dict):
            item = item["function"]
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError(f"tool #{number} has no name")
        schema = {}
        for key in ("input_schema", "inputSchema", "parameters"):
            if key in item:
                schema = item[key]
                break
        props = schema.get("properties", {}) if isinstance(schema, dict) else None
        required = schema.get("required", []) if isinstance(schema, dict) else None
        if not isinstance(props, dict) or not isinstance(required, list):
            raise ValueError(f"tool '{item['name']}' has a malformed schema")
        tools.append({"name": item["name"], "description": item.get("description"),
                      "properties": props, "required": required})
    return tools


_TYPES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
          "list": "array", "List": "array", "tuple": "array", "Sequence": "array",
          "dict": "object", "Dict": "object", "Mapping": "object"}


def _name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _describe(node):
    """Turn a type hint into (json type or None, list of allowed values or None)."""
    if node is None:
        return None, None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        try:
            return _describe(ast.parse(node.value, mode="eval").body)
        except SyntaxError:
            return None, None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        sides = [s for s in (node.left, node.right)
                 if not (isinstance(s, ast.Constant) and s.value is None)]
        return _describe(sides[0]) if len(sides) == 1 else (None, None)
    if isinstance(node, ast.Subscript):
        outer = _name(node.value)
        inner = node.slice
        parts = inner.elts if isinstance(inner, ast.Tuple) else [inner]
        if outer == "Optional":
            return _describe(inner)
        if outer == "Annotated":
            return _describe(parts[0])
        if outer == "Literal":
            if not all(isinstance(p, ast.Constant) for p in parts):
                return None, None
            values = [p.value for p in parts]
            kinds = {_TYPES.get(type(v).__name__) for v in values}
            return (kinds.pop() if len(kinds) == 1 else None), values
        return _TYPES.get(outer), None
    return _TYPES.get(_name(node)), None


def _signature(node, is_method):
    args = node.args
    positional = args.posonlyargs + args.args
    first_default = len(positional) - len(args.defaults)
    static = any(_name(d) == "staticmethod" for d in node.decorator_list)
    skip = 1 if is_method and not static else 0
    params = {}
    for index, arg in enumerate(positional):
        if index < skip:
            continue
        kind, choices = _describe(arg.annotation)
        params[arg.arg] = Param(kind, index < first_default, choices,
                                index < len(args.posonlyargs))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        kind, choices = _describe(arg.annotation)
        params[arg.arg] = Param(kind, default is None, choices)
    return params


def load_functions(paths):
    """Map function name -> list of Function, from top-level functions and methods."""
    files = []
    for path in map(Path, paths):
        if path.is_dir():
            files += sorted(f for f in path.rglob("*.py")
                            if not any(p.startswith(".") or p in ("venv", "node_modules")
                                       for p in f.relative_to(path).parts))
        elif path.is_file():
            files.append(path)
        else:
            raise ValueError(f"no such file or folder: {path}")
    found = {}

    def visit(body, file, in_class):
        for node in body:
            if isinstance(node, ast.ClassDef):
                visit(node.body, file, True)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found.setdefault(node.name, []).append(Function(
                    f"{file}:{node.lineno}", _signature(node, in_class),
                    node.args.kwarg is not None))

    for file in files:
        try:
            tree = ast.parse(file.read_text(encoding="utf-8-sig"), filename=str(file))
        except (SyntaxError, UnicodeDecodeError) as error:
            raise ValueError(f"cannot read {file}: {error}") from None
        visit(tree.body, file.as_posix(), False)
    return found


def check(tools, functions):
    """Return a list of Finding for every place the tool list and the code disagree."""
    findings = []
    seen = set()
    for tool in tools:
        name = tool["name"]

        def error(message):
            findings.append(Finding("error", name, message))

        def warn(message):
            findings.append(Finding("warning", name, message))

        if name in seen:
            error("listed more than once")
            continue
        seen.add(name)
        if not str(tool["description"] or "").strip():
            warn("has no description")
        matches = functions.get(name, [])
        if not matches:
            error("no function with this name in the code")
            continue
        if len(matches) > 1:
            places = ", ".join(m.where for m in matches)
            warn(f"more than one function has this name, not checked ({places})")
            continue
        function = matches[0]
        listed, required = tool["properties"], tool["required"]

        for extra in [r for r in required if r not in listed]:
            error(f"'{extra}' is marked required but is not in properties")
        for param, schema in listed.items():
            real = function.params.get(param)
            if real is None or real.positional_only:
                if real is not None:
                    error(f"'{param}' cannot be passed by name (positional-only in {function.where})")
                elif not function.takes_any:
                    error(f"lists '{param}', but the function does not accept it ({function.where})")
                continue
            if not isinstance(schema, dict):
                continue
            kind = schema.get("type")
            if isinstance(kind, list):
                others = [k for k in kind if k != "null"]
                kind = others[0] if len(others) == 1 else None
            fits = kind == real.kind or (kind == "integer" and real.kind == "number")
            if isinstance(kind, str) and real.kind and not fits:
                error(f"'{param}' is {kind} in the tool list but {real.kind} in the code")
            enum = schema.get("enum")
            if real.choices is not None and isinstance(enum, list):
                unknown = [v for v in enum if v not in real.choices]
                missing = [v for v in real.choices if v not in enum and v is not None]
                if unknown:
                    error(f"'{param}' offers values the code does not allow: {unknown}")
                if missing:
                    warn(f"'{param}' leaves out values the code allows: {missing}")
            elif real.choices is not None:
                warn(f"'{param}' only allows {real.choices} in the code, but the tool list has no enum")
        for param, real in function.params.items():
            if not real.required:
                continue
            if param not in listed:
                error(f"the function needs '{param}', but the tool list never mentions it ({function.where})")
            elif param not in required:
                error(f"the function needs '{param}', but the tool list marks it optional")
    return findings
