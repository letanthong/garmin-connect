# Repository instructions

Follow [PEP 8](https://peps.python.org/pep-0008/) in all Python source and tests. Use four spaces per indentation level, limit code to 79 characters per line, and wrap comments and docstrings at 72 characters. Use `snake_case` for functions and variables, `CapWords` for classes, and `UPPER_CASE` for constants. Group standard library, third-party, and local imports separately.

Run `ruff check src tests` and `ruff format --check src tests` before finishing Python changes. Review naming and readability as well as automated checks.

For every implementation change, add an entry to `docs/release-notes.md` in the same change. Put the newest entry first. Use a heading in the form `## vA.B.C - YYYY-MM-DD HH:MM` with Stockholm local time in 24-hour format. List the updates below the heading with Markdown `-` bullets and summarize each outcome in one short, high-level sentence.
