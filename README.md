# RepoClue

Point RepoClue at your project. It finds GitHub repos you didn't know you needed,
and says why each one is there. It can also search GitHub and explain any repo at
a glance, right from your terminal.

> **Beta.** `repoclue match` is new, and its first guesses are often wrong. You see
> them before anything is sent and can drop, change or add your own. Please
> [tell us](https://github.com/arcaenux/RepoClue/issues) what it got wrong.

![RepoClue looks at its own project, shows the words it would search for, then lists five repos with a reason for each](docs/images/match.gif)

*A real run on RepoClue's own code: `repoclue match .`*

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
repoclue            # full screen: type what you are looking for
repoclue match .    # repos that could help the project in this folder
```

For quick answers as plain text, use `search`:

```bash
repoclue search "web scraper"
repoclue search "static site generator" --language go
repoclue search "pdf parser" --language python --min-stars 500
```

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

Run `repoclue search --help` for every option, or see [docs/usage.md](docs/usage.md).
The older short form, `repoclue "web scraper"`, still works.

Point RepoClue at one of your own projects and it looks at the README and
dependency files (with no dependency file, the `import` lines of your code), works out what the project might need, and
finds GitHub repos that could help:

```
$ repoclue match . --need "terminal user interface" --yes

Python project · 7 libraries

RepoClue would search GitHub for:
  1. terminal user interface          You asked for this.
  2. github trending (Python only)    Your project's description mentions
                                      "github repos" near the start.
  3. command line tool (Python only)  Your project's description mentions
                                      "terminal" near the start.
Only these words are sent: no file contents, file paths or project name.

5 repos that could help:

1. TomasTomecek/sen  ★ 1,048  ·  Python  ·  Active
   Terminal User Interface for containers.
   Why: You asked for "terminal user interface".
   https://github.com/TomasTomecek/sen

2. bonfy/github-trending  ★ 1,406  ·  Python  ·  Active
   Tracking the most popular Github repos, update daily(Python version)
   Why: Your project's description mentions "github repos" near the start.
   https://github.com/bonfy/github-trending

3. ArthurSonzogni/FTXUI  ★ 10,996  ·  C++  ·  Active
   :computer: C++ Functional Terminal User Interface. :heart:
   Why: You asked for "terminal user interface".
   https://github.com/ArthurSonzogni/FTXUI

4. anomalyco/opentui  ★ 14,349  ·  TypeScript  ·  Active
   OpenTUI is a library to build terminal user interfaces (TUI)
   Why: You asked for "terminal user interface".
   https://github.com/anomalyco/opentui

5. tox-dev/tox  ★ 3,993  ·  Python  ·  Active
   Command line driven CI frontend and development task automation tool.
   Why: Your project's description mentions "terminal" near the start.
   https://github.com/tox-dev/tox

More about one: repoclue inspect owner/name
Full reasons: add --details
```

Without `--need`, RepoClue uses its rules (for example: a Python project
with no tests may need a testing framework). It always shows the
exact search words first and sends nothing until you agree: you can drop a wrong
guess, change it or add your own. `--yes` skips the question.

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

Rather look around? `browse` is full screen, with a preview of whichever repo you
rest on:

```bash
repoclue browse "terminal user interface"
```

![A list of repos beside a preview of Textual: what it is, whether it is alive, its licence and its install command](docs/images/browse.png)

Three tabs at the top, Search, This project and Inspect, hold everything RepoClue does:
press `tab` to move between them and `?` to see every key. Press `t` to change the colours, `enter` to open a repo in your browser and `c` to
copy its `git clone` command. `repoclue match .` shows your project's suggestions on
the same screen; add `--plain` for text.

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

- `repoclue trending`: repos taking off between two dates

## Contributing and licence

Bug reports and ideas are welcome in [Issues](https://github.com/arcaenux/RepoClue/issues).
See [CONTRIBUTING.md](CONTRIBUTING.md) to help, and
[docs/development.md](docs/development.md) to set up the code.

MIT licence. See [LICENSE](LICENSE).
