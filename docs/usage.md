# Usage

## Search

```
repoclue search QUERY [--language LANGUAGE] [--min-stars N]
                      [--sort {best-match,stars,forks,updated}] [-l LIMIT] [--refresh]
```

`QUERY` is one or more words. Quotes are optional: `repoclue search web scraper`
and `repoclue search "web scraper"` do the same thing.

The short form `repoclue QUERY` still works and means the same as
`repoclue search QUERY`. To search for a word that is also a command name,
use the full form, for example `repoclue search search`.

Running `repoclue` with nothing after it shows a short help with examples.

### Options

| Option | What it does | Default |
|---|---|---|
| `QUERY` | Words to search for (up to 256 characters) | required |
| `--language` | Only repos in this language, e.g. `python`, `go` | any |
| `--min-stars` | Only repos with at least this many stars | none |
| `--sort` | `best-match`, `stars`, `forks` or `updated` | `best-match` |
| `-l`, `--limit` | How many results to show, 1 to 100 | 5 |
| `--refresh` | Ask GitHub again instead of using a saved answer | off |
| `--version` | Show the installed version (use before `search`) | |

`best-match` is GitHub's relevance ranking. Sorting by `stars` can push
famous repos that only mention your words above the ones you want.

### Examples

```bash
repoclue search "web scraper"
repoclue search "static site generator" --language go
repoclue search "pdf parser" --language python --min-stars 500
repoclue search "data pipeline" --sort updated --limit 10
```

### Example output

```
$ repoclue search "pdf parser" --language python --min-stars 500 --limit 3

Found 15 matching repositories. Showing 3.

euske/pdfminer  ★ 5,262  ·  Python
Python PDF Parser (Not actively maintained). Check out pdfminer.six.
https://github.com/euske/pdfminer

pdfminer/pdfminer.six  ★ 7,066  ·  Python
Community maintained fork of pdfminer - we fathom PDF
https://github.com/pdfminer/pdfminer.six

CosmosShadow/gptpdf  ★ 3,551  ·  Python
Using GPT to parse PDF
https://github.com/CosmosShadow/gptpdf
```

If your terminal cannot show `★` and `·`, RepoClue writes `5,262 stars  -  Python` instead.

## Inspect

```
repoclue inspect REPO [--refresh]
```

Explains one repo at a glance. `REPO` can be `owner/name` or a GitHub link:
`https://github.com/owner/name`, with or without `https://`, `.git` or extra
parts such as `/tree/main`, or `git@github.com:owner/name.git`.

| Line | Where it comes from |
|---|---|
| **What is it** | The repo's description, then the first real paragraph of its README, without badges, images, HTML or headings. |
| **Who is it for** | Only what the repo says: a README sentence that names a group of people (such as "for data scientists"), or topics such as `beginners`. Otherwise `Not stated`. |
| **Is it alive** | `Active` if pushed to in the last 6 months, `Quiet` if not, `Archived` if the owner made it read-only. The real dates are always shown. A quiet repo may simply be finished. |
| **Can I use it** | Its licence, or a warning when there is none. |
| **How to start** | An install command shown in its README that names the project, such as `pip install requests`. RepoClue never runs it. |

`--refresh` asks GitHub again instead of using an answer saved in the last hour.

Each inspect makes up to 3 requests (the repo, its README, its latest release).
Without a token GitHub allows 60 an hour, so about 20 new repos an hour;
repeats within the hour are free.

### Example output

A popular repo:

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

An archived one:

```
$ repoclue inspect atom/atom

atom/atom  ★ 60,638  ·  JavaScript
https://github.com/atom/atom

What is it     The hackable text editor
               Atom and all repositories under Atom will be archived on December
               15, 2022. Learn more in our official announcement
Who is it for  Not stated
Is it alive    Archived: the owner made it read-only. Last push 3 years ago
               (2023-01-03).
               Latest release v1.60.0, 4 years ago (2022-03-08).
Can I use it   MIT
How to start   Its README shows no install command.
```

## Match

```
repoclue match [FOLDER] [--need TEXT]... [--plain|--ui] [-y|--yes] [--details] [--refresh]
```

Looks at one project folder on this computer, works out what it might need,
and finds GitHub repos that could help. `FOLDER` defaults to the current
folder.

**What it reads.** Only the README and dependency files (`pyproject.toml`,
`requirements*.txt`, `package.json`, `Cargo.toml`), and only their names and
extensions for everything else. It never opens `.env` files or
secrets, and skips `.git`, `node_modules`, virtual environments and build
folders. The project's name, paths and file contents are never sent.

If a project has no dependency file, RepoClue learns its libraries from the
`import` lines of its Python, JavaScript or TypeScript files instead. It keeps
only the library names, skips files named like settings, keys or secrets, and
shows "(from import lines)" so you know. With a dependency file, it opens no
source code at all.

**What it sends.** At most five GitHub searches, made only from generic
words. RepoClue shows the exact words and why, and asks before sending
anything (see below). `--yes` skips the question; without `--yes`, a pipe or no keyboard
answers means nothing is sent.

| Option | What it does |
|---|---|
| `--need "TEXT"` | Search for something you need, e.g. `--need "read scanned PDFs"`. Can be repeated; searched first, in every language, and the best result for each comes first. |
| `-y`, `--yes` | Search without asking first. Makes fewer, safer guesses, because nobody checks them. |
| `--plain` | Print the results as text instead of opening the full screen. |
| `--ui` | Always use the full screen. Only needed with `--yes` or `--details`, which print text. |
| `--details` | Show more: everything that was read, full reasons and why each repo matters. |
| `--refresh` | Ask GitHub again instead of using saved answers. |

**Correcting its guesses.** RepoClue sees words, not meaning, so some guesses
are wrong. Under the list, type:

| You type | What happens |
|---|---|
| Enter | Search for these |
| `-2` | Drop number 2; the next best guess, if there is one, takes its place |
| `2: play music offline` | Change number 2 |
| `play music offline` | Add something you need (use commas between several) |
| `?` | Show this list of answers |
| `q` | Stop; nothing is sent |

After every change the list is shown again, so you always see the exact words
before they are sent.

**Rules.** Built-in rules live in `src/repoclue/data/needs.toml` and are
checked against the project's languages, libraries, README words and missing
features (such as no tests or no linter). A rule never puts a library's name
in the search words; it searches for what the library is for. Needs closest
to what your project is for are searched first. Advice that fits almost any
project, such as a linter, gets at most one search and one result.

A second list, `subjects.toml`, holds everyday subjects such as recipes,
churches or invoices, so projects without a special rule are recognised too. A
subject counts only if your README opens with it or keeps coming back to it, and
at most two are searched.

A third list, `topics.toml`, is a safety net of technical topics such as bots,
compilers, robots or web APIs. When the first two find fewer than three things,
it looks at the start of your README, your project's own description and the
libraries it uses (their names are never sent). What your README says first counts most.

**Results.** Forks, archived repos, the project itself, libraries the project
already uses and duplicates are removed. New repos with 50 or more stars and no
forks are left out too, because that is a common sign of bought popularity;
`search` and `inspect` show a warning instead. So are adult content and, for the
built-in rules, repos with fewer than 10 stars or made only for a platform your
project does not use. At most five repos are shown, picked to help in different
ways. `--details` adds a line on why it matters, where there is one. Every
repo must have a true reason with two halves: a fact about your project and a
fact from the repo's own description or topics. If no repo has one, RepoClue
says so instead of padding the list.

### Example output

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

## Full screen: `repoclue`, `browse` and `match`

```bash
repoclue browse "web scraper"
repoclue browse "web scraper" --language go --min-stars 100
repoclue                       # type the words on the screen
repoclue match .               # your project's suggestions on the same screen
```

`browse` takes `--language`, `--min-stars` and `--refresh`, like `search`.
`match` first shows the searches it would make and sends nothing until you press
`enter`. On that page:

| Key | What it does |
|---|---|
| `enter` | search GitHub for these words |
| `x` | drop the chosen one |
| `e` | change its words |
| `a` | add something you need |

From the results, `esc` goes back to the words.

Three tabs at the top hold everything RepoClue can do, so you never have to leave to
run another command:

| Tab | What it is for | Same as |
|---|---|---|
| `1` Search | look for repos by words | `repoclue browse` |
| `2` This project | repos that could help the project in this folder | `repoclue match .` |
| `3` Inspect | explain one repo, by name or link | `repoclue inspect` |

`tab` goes to the next one, even while you are typing, and `shift+tab` goes back. You
can also press the number or click. Each tab keeps its place while you visit another.

The other keys:

In a script, a pipe or a redirect there is no screen to draw on, so `match` prints
text and `repoclue` on its own prints short help.

| Key | What it does |
|---|---|
| `↑` `↓` (or `k` `j`, or the mouse) | choose a repo |
| `enter` | open it on GitHub in your browser |
| `c` | copy its `git clone` command |
| `space` | read further down the preview, then back to the top |
| `l` (or click a language) | show one language only; asks GitHub nothing |
| `m` | load 30 more search results (GitHub stops at 1,000) |
| `/` | search GitHub for something else; `esc` goes back |
| `r` | try again after a problem |
| `?` | show every key (`f1` while typing) |
| `t` | next colours: Warm dark, Warm light, Paper, Ink |
| `q` | quit (`ctrl+q` while typing) |

`●` is a repo pushed to in the last 6 months, `○` is a quieter one. The colours
you choose are remembered in `settings.json` in your system's settings folder.

Each preview needs one request for the README, made only when you rest on a repo.
Without a token GitHub allows 60 of those an hour.

The first start after installing can take up to half a minute on Windows, with
nothing on the screen yet. After that it takes a few seconds.

The screen needs a real terminal. In Git Bash on Windows, use Windows Terminal or
put `winpty` before the command.

## Saved answers (cache)

RepoClue saves each answer from GitHub for one hour, so repeating a search
or inspect is instant, works offline and does not use up GitHub's limits.
"No README" and "no releases" are remembered too. Use `--refresh`
to get a fresh answer. Only GitHub's public answers are saved, never a token.

Saved answers live in your system's cache folder:

| System | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\repoclue\Cache\http` |
| macOS | `~/Library/Caches/repoclue/http` |
| Linux | `~/.cache/repoclue/http` (or `$XDG_CACHE_HOME/repoclue/http`) |

Deleting that folder is always safe.

## GitHub token (optional)

Without a token, GitHub allows 10 searches a minute and 60 other requests
an hour. With one, 30 and 5,000. A token also lets `inspect` see private
repos it has access to.
RepoClue looks for a token in `GH_TOKEN`, then `GITHUB_TOKEN`, then
GitHub's own CLI (`gh auth token`) if it is installed and logged in.
It never prints or saves the token.

## Messages

Errors go to the error stream (stderr), so they never end up mixed into
results you redirect to a file.

| You see | What it means |
|---|---|
| `Error: Search query cannot be empty.` | Give at least one word. |
| `Error: Limit must be between 1 and 100.` | GitHub returns at most 100 results per request. |
| `Error: Search text is N characters; GitHub allows 256.` | Use fewer words. Filters such as `--language` do not count. |
| `GitHub's request limit was reached. Try again at HH:MM (in about N seconds).` | Wait until then. Without a token, a tip explains how one raises the limit. |
| `GitHub rejected the token from GH_TOKEN. ...` | The token is wrong, expired or revoked. Fix it, or unset that variable to search without one. |
| `GitHub refused access: ...` | GitHub said no for a reason other than a limit. Its own message follows. |
| `GitHub returned an error (422): ...` | GitHub could not run the search, for example because of an invalid query. |
| `Could not reach GitHub. Check your internet connection and try again.` | No connection, or GitHub is unreachable. Cached searches still work. |
| `No repositories matched. Try fewer words or remove a filter.` | The search worked but found nothing. |
| `Error: 'X' is not a GitHub repo. ...` | `inspect` needs `owner/name` or a GitHub link. Nothing was sent. |
| `There is no public repo called owner/name on GitHub. ...` | Check the spelling. A private repo needs a token that can see it. |
| `Error: 'X' is not a folder.` | `match` needs a folder that exists. |
| `The full-screen view needs a real terminal; ...` | `browse` and `match --ui` cannot be piped or sent to a file. |
| `Nothing was sent. To search without being asked, add --yes.` | `match` could not ask because no keyboard was attached. |
| `RepoClue could not tell what this project is about in this project. ...` | No rule fits; describe what you need with `--need`. |
| `RepoClue's rules file has a mistake: ...` | The installed `needs.toml` is invalid; the message names the rule. |

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Success, including a search with no results |
| `1` | Something went wrong (bad input, limit reached, network or GitHub error) |
| `2` | The command was typed wrong, e.g. an unknown option |
