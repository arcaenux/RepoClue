# Development

## Setup

You need Python 3.11 or newer and Git.

```bash
git clone https://github.com/arcaenux/RepoClue.git
cd RepoClue
python -m venv .venv
source .venv/Scripts/activate   # Windows (Git Bash)
# source .venv/bin/activate     # macOS / Linux
pip install -e ".[dev]"
```

`-e` (editable) means your changes to `src/` take effect without reinstalling.
`.[dev]` adds the development tools: pytest, pytest-asyncio, respx and Ruff.

## Checks

Run these before every commit. GitHub runs the same checks on every pull
request and every push to main (see `.github/workflows/ci.yml`), on Ubuntu and Windows,
with Python 3.11 and 3.15.

```bash
pytest                 # the tests
ruff check .           # mistakes and import order
ruff format --check .  # formatting (run `ruff format .` to fix it)
```

Tests never use the real internet. `respx` fakes GitHub's answers, and
`tests/conftest.py` hides real tokens, the real `gh` CLI and the real
cache from every test.

## Project layout

```
src/repoclue/
├── __init__.py       # version number
├── cli.py            # commands and options
├── display.py        # prints results, repo reports and match output; only displays
├── repo_report.py    # explains one repo: reads names, READMEs and facts
├── project_scan.py   # reads a project folder privately -> ProjectProfile
├── choose.py         # reads the user's corrections to the guesses
├── needs.py          # loads rules, checks them, turns a project into searches
├── matching.py       # filters, scores and requires a true reason for each match
├── data/
│   ├── needs.toml    # readable rules: project facts -> GitHub searches
│   └── subjects.toml # everyday subjects a README can be about
├── messages.py       # a clear message for each kind of error
├── ui.py             # the full-screen view (browse, match --ui)
├── themes.py         # its colours, and remembering the chosen ones
├── clipboard.py      # copies the clone command
├── text.py           # makes text from GitHub safe for the terminal
├── cache.py          # saves GitHub answers on disk for an hour
└── github/
    ├── client.py     # the only code that talks to GitHub
    ├── auth.py       # finds a token in GH_TOKEN, GITHUB_TOKEN or gh
    └── errors.py     # turns failed responses into clear errors
tests/                # one test file per module, plus end-to-end command tests
docs/                 # usage, architecture and this guide
```

See [architecture.md](architecture.md) for how a search flows through these files.

## Ground rules

- `github/` talks to GitHub; display code only displays.
- Text from GitHub is untrusted: pass it through `clean_text()` before printing.
- Never print, log or save a token. The `Token` type hides its value from `repr`.
- Logic that needs no internet goes in plain functions so it is easy to test.

## Making a change

1. Create a branch: `git switch -c short-description`
2. Make the change and add tests for it.
3. Run the checks above.
4. Commit with a message that says what changed and why.
5. Push the branch and open a pull request against `main`.
