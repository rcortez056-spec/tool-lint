# tool-lint

[![CI](https://github.com/rcortez056-spec/tool-lint/actions/workflows/ci.yml/badge.svg)](https://github.com/rcortez056-spec/tool-lint/actions/workflows/ci.yml)

Your agent only knows its tools from the tool list you give the model. When the code changes and the list does not, the model keeps sending the old arguments and the call fails.

`tool-lint` compares the two and says where they disagree. It reads your Python files without running them. No model, no API key, no network.

## Run it

From a clone, with nothing to install (Python 3.10 or newer):

```
python -m tool_lint examples/tools.json examples/agent.py
```

```
ERROR   send_refund: lists 'amount', but the function does not accept it (examples/agent.py:5)
ERROR   send_refund: the function needs 'amount_usd', but the tool list never mentions it (examples/agent.py:5)
ERROR   send_refund: the function needs 'reason', but the tool list never mentions it (examples/agent.py:5)
ERROR   set_priority: 'ticket_id' is string in the tool list but integer in the code
ERROR   set_priority: 'level' offers values the code does not allow: ['medium']
ERROR   close_ticket: no function with this name in the code
4 tools checked, 6 errors, 0 warnings
```

To install the `tool-lint` command: `pip install .`

On your own project: `tool-lint your_tools.json your_code_folder/`. It exits 0 when there are no errors, 1 when there are, and 2 if it cannot read the input, so it can stop a CI build. Add `--json` for machine output.

## What it checks

- A tool with no function of that name
- A listed argument the function does not accept
- An argument the function needs that the list leaves out or marks optional
- Different types (`str`, `int`, `float`, `bool`, `list`, `dict`)
- `Literal` values that differ from the list's `enum`
- Tools listed twice or with no description

The tool list is a JSON file in the OpenAI, Anthropic or MCP shape.

## Honest limits

- A tool is matched to a function with the same name. If your code maps names another way, those tools are reported as missing.
- Types come from type hints. With no hint, or a custom type such as a Pydantic model, the type is not checked.
- Nested object fields and list item types are not checked.
- Decorators that rename or add arguments are not understood.
- It has been tested with made-up examples only.

For checking how well tool descriptions are written, there are other public linters. This one is about the list and the code staying in step.

## License

MIT
