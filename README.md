# RepoClue

Find GitHub repos worth your time, right from your terminal. Today RepoClue
searches GitHub, shows the most relevant repositories first, and explains any
repo at a glance.

```
$ repoclue search "static site generator" --language go --limit 3

Found 533 matching repositories. Showing 3.

sansolovyov/gostatic  ★ 443  ·  Go
Fast static site generator
https://github.com/sansolovyov/gostatic

go-xiaohei/pugo  ★ 319  ·  Go
a static site generator & deployer
https://github.com/go-xiaohei/pugo

brandur/sorg  ★ 529  ·  Go
A Go-based static site generator that compiles brandur.org.
https://github.com/brandur/sorg
```

## Why

Good tools hide on GitHub. Searching the website means a dozen open tabs,
and sorting by stars buries useful projects under famous ones that only
mention your keywords. RepoClue keeps the search in your terminal and
ranks by relevance.

## Install

```bash
pipx install git+https://github.com/arcaenux/RepoClue.git
```

[pipx](https://pipx.pypa.io) installs command-line apps in their own
environment. You need Python 3.11 or newer and Git.

## Try it

```bash
repoclue search "web scraper"
repoclue search "static site generator" --language go
repoclue search "pdf parser" --language python --min-stars 500
```

Run `repoclue search --help` for every option, or see [docs/usage.md](docs/usage.md).
The older short form, `repoclue "web scraper"`, still works.

Point RepoClue at one of your own projects and it looks at the README and
dependency files (nothing else), works out what the project might need, and
finds GitHub repos that could help:

```
$ repoclue match . --need "terminal user interface" --yes

Your project (read on this computer; none of this is sent):
  Languages:  Python (28 files)
  Libraries:  5 found in pyproject.toml
  Has:        tests, automatic checks (CI), a linter, a docs folder, a licence, a README

RepoClue would search GitHub for:
  1. "terminal user interface"  (only Python repos)
     because: You asked for "terminal user interface".
Only these words are sent: no file contents, file paths or project name.

5 repos that could help:

1. Textualize/textual  ★ 37,961  ·  Python  ·  Active
   You asked for "terminal user interface". This repo: "The lean application framework for
   Python. Build sophisticated user interfaces with a simple Python API. Run your apps in
   the terminal and a web…"
   https://github.com/Textualize/textual

2. TomasTomecek/sen  ★ 1,048  ·  Python  ·  Active
   You asked for "terminal user interface". This repo: "Terminal User Interface for
   containers."
   https://github.com/TomasTomecek/sen

3. whyisdifficult/jiratui  ★ 1,738  ·  Python  ·  Active
   You asked for "terminal user interface". This repo: "A Textual User Interface for
   interacting with Atlassian Jira from your shell"
   https://github.com/whyisdifficult/jiratui

4. npcole/npyscreen  ★ 501  ·  Python  ·  Active
   You asked for "terminal user interface". This repo: "User interfaces for the terminal
   without all that mucking about in hyperspace."
   https://github.com/npcole/npyscreen

5. xavierog/moulti  ★ 166  ·  Python  ·  Active
   You asked for "terminal user interface". This repo: "Moulti is a CLI-driven Terminal
   User Interface (TUI) displaying arbitrary outputs inside visual, collapsible blocks
   called steps."
   https://github.com/xavierog/moulti

More about any of them: repoclue inspect owner/name
```

Without `--need`, RepoClue uses its rules (for example: a Python project
with no tests may need a testing framework). It always shows the exact
search words and asks before anything is sent: you can drop a wrong guess, change it or add
your own. `--yes` skips the question.

Found something? Ask what it is, who it is for, whether it is alive, whether
you may use it and how to start:

```
$ repoclue inspect psf/requests

psf/requests  ★ 55,047  ·  Python
https://github.com/psf/requests

What is it     A simple, yet elegant, HTTP library.
               Requests allows you to send HTTP/1.1 requests extremely easily.
               There’s no need to manually add query strings to your URLs, or to
               form-encode your PUT & POST data — but nowadays, just use the
               json method!
Who is it for  Not stated
Is it alive    Active: last push yesterday (2026-12-26).
               Latest release v2.34.2, 7 months ago (2026-05-14).
Can I use it   Apache-2.0
How to start   python -m pip install requests
               (from its README; RepoClue never runs it)
```

A full link works too: `repoclue inspect https://github.com/psf/requests`.

## Using a GitHub token (optional)

RepoClue works without an account. A token raises GitHub's limits from
10 to 30 searches a minute (and from 60 to 5,000 other requests an hour).
RepoClue looks for one automatically, in this order:

1. the `GH_TOKEN` environment variable
2. the `GITHUB_TOKEN` environment variable
3. GitHub's own CLI, if you are logged in with `gh auth login`

If you already use `gh`, there is nothing to set up. RepoClue never prints
or saves your token.

## Roadmap

Not built yet:

- `repoclue browse TOPIC`: full-screen browsing with previews
- `repoclue trending`: repos taking off between two dates

## Contributing and licence

Bug reports and ideas are welcome in [Issues](https://github.com/arcaenux/RepoClue/issues).
See [CONTRIBUTING.md](CONTRIBUTING.md) to help, and
[docs/development.md](docs/development.md) to set up the code.

MIT licence. See [LICENSE](LICENSE).
