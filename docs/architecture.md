# Architecture

## Who does what

**`cli.py`** owns the command line: the commands and options. It does not know how HTTP works or
how results are laid out.

**`github/`** owns everything about GitHub. `client.py` is the only code
that sends requests. `auth.py` finds a token. `errors.py` turns failed
responses into specific errors (`RateLimitError`, `BadTokenError`,
`AccessDeniedError`, `NotFoundError`, `NetworkError`, `APIError`), so the rest of RepoClue
never looks at status codes or headers.

**`repo_report.py`** explains one repo. It reads a repo name or link,
pulls the useful parts out of a README, and packs every answer into a
`RepoReport`: plain facts with no printing, so `match` and the full-screen
view can reuse it later. It needs no internet.

**`project_scan.py`** reads one project folder privately and returns a
`ProjectProfile`: languages, libraries, own names, README words and clear
gaps. It opens only allowlisted files (READMEs and dependency files).
`code_imports.py` is the one exception: without a dependency file, it keeps the
library names on the import lines of source code.

**`needs.py`** loads the readable rules in `data/needs.toml`, checks them, and
turns a `ProjectProfile` (plus any `--need` text) into at most five `Need`s:
the exact search words, the true fact behind them and the evidence a result
must mention.

**`matching.py`** filters candidates (no forks, archived repos, the project
itself, libraries already used or duplicates), scores the rest using the
weights at the top of the file, and keeps only repos with a true reason made
of two halves: a project fact and a repo fact. It needs no internet.

**`display.py`** owns presentation. It turns GitHub's answer into readable
lines and picks plain symbols on terminals that cannot show `★`.

**`ui.py`** is the full-screen view, used by `browse` and `match`. It has a tab
for each of Search, This project and Inspect. It is a
Textual app that reuses `RepoReport` for its preview. It is imported only when it
is needed, because Textual is slow to load. **`themes.py`** holds its colours and
remembers the chosen set; **`clipboard.py`** copies the clone command.

**`messages.py`** turns an error into a clear message, so the command line and the
full-screen view say the same thing.

**`text.py`** makes untrusted text safe to print. **`cache.py`** saves
answers on disk. Neither needs the internet, so both are easy to test and
any future screen can reuse them.

## How a search flows

```
repoclue "web scraper"          (or: repoclue search "web scraper")

cli.py       main()             no arguments? print short help and stop
                                old form? treat it as `search`
cli.py       run_search()       find_token(): GH_TOKEN, GITHUB_TOKEN, gh, or none
github/      search_repositories()
client.py                       check the query; add language:/stars: filters
cache.py     Cache.get()        saved answer under an hour old? use it
client.py    _get()             otherwise GET /search/repositories
errors.py    error_for()        failed? raise the matching error
cache.py     Cache.set()        save the successful answer
display.py   format_results()   clean each value, print name, stars,
                                language, description and link
cli.py                          on an error: print a clear message to
                                stderr and exit with code 1
```

## How an inspect flows

```
repoclue inspect https://github.com/psf/requests

repo_report.py parse_repo()     link or owner/name -> ("psf", "requests");
                                anything else stops here, nothing is sent
cli.py       run_inspect()      find_token()
client.py    get_repository()   GET /repos/psf/requests (follows renames);
                                404 -> "no public repo called ..."
client.py    get_readme()       GET /repos/.../readme, decoded; 404 -> None
client.py    get_latest_release() GET /repos/.../releases/latest; 404 -> None
                                (each answer, including a 404, cached an hour)
repo_report.py build_report()   summary, audience, install command, licence,
                                activity -> RepoReport
display.py   format_report()    clean every value, wrap under five labels
```

## How a match flows

```
repoclue match . [--need "terminal user interface"] [--yes]

project_scan.py scan_project()   walk names/extensions; open only README and
                                 dependency files (without one, import lines
                                 of source code); skip secrets,
                                 .git, node_modules, venvs and build folders
needs.py       find_needs()      --need text first, then needs.toml rules
                                 and subjects.toml, closest needs first;
                                 topics.toml fills in when they find little
display.py     format_profile()  show what was learned, on this computer only
display.py     format_plan()     show exact search words
choose.py      read_answer()     drop, change or add needs, then show them again
                                 (--yes skips the question; piped input sends nothing)
github/        search_repositories()  at most 5 searches, 20 candidates each
matching.py    rank_matches()    filter, score with WEIGHTS, require a true
                                 two-part reason, cap at 5 results
display.py     format_matches()  description, reason, link, stars, language,
                                 activity (--details adds fuller reasons)
```

## How the full-screen view flows

```
repoclue browse "web scraper"

cli.py   need_screen()         no real terminal? stop, nothing is sent
ui.py    start_search()        show "Searching GitHub"
ui.py    fetch_page()          ask for 30 repos on another thread
ui.py    fill_list()           draw the rows that pass the language filter
ui.py    choose()              show what the search already told us, at once
ui.py    fetch_details()       rest 0.35 seconds on a repo? fetch its README;
                               moving on first cancels it
repo_report.py build_report()  README -> what, who for, how to start
```

`match` uses the same screen, with two steps in front:

```
ui.py    scan()                read the folder on another thread; guess the needs
ui.py    draw_plan()           show the exact words; x, e and a go through
                               choose.py read_answer(), as the text question does
ui.py    fetch_matches()       only after Enter: one search per need, then
                               matching.py rank_matches() picks the best few
```

## Decisions

- **Three visible tabs, not typed commands.** RepoClue has three jobs, so all three
  stay in view and nobody has to remember a command. `tab` works while typing, because
  numbers would be typed into the search box. Each tab keeps its place.
- **The screen never waits.** Every request runs on its own daemon thread, so keys
  keep working and quitting is instant even on a dead connection.
- **A preview costs one request.** The search answer already holds the stars,
  licence and last push, so only the README is fetched.
- **The screen opens github.com and nothing else.** Links and clone commands are
  built from the checked `owner/name`, never taken from GitHub's text.

- **Best match by default.** Without a `sort`, GitHub ranks by relevance.
  Sorting by stars lets famous repos that merely mention a word win.
- **403 is not always a rate limit.** GitHub signals a limit with
  `x-ratelimit-remaining: 0`, `retry-after` or a "rate limit" message.
  Any other 403 means access was refused.
- **The cache key ignores the token.** Public search results are the same
  for everyone, and the token must never be written to disk.
- **A rejected token stops the search** with a message naming where the
  token came from. Silently continuing without it would hide the problem.
- **`inspect` only reports what the repo says.** "Who is it for" needs a
  README sentence that names a group of people; an install command must
  name the project (a README's `apt install libgtk-3-0` installs build
  tools, not the project). Otherwise RepoClue says so instead of guessing.
- **Quiet is not dead.** A repo not pushed to in 6 months is `Quiet`, with
  its real dates, because a small finished tool needs no changes.
- **Git Bash on Windows** shows UTF-8, but Python cannot detect that, so
  `cli.py` switches output to UTF-8 when `MSYSTEM` is set.
- **`match` reads only what it is allowed to.** Only allowlisted README and
  dependency file names are opened; secrets are known by name only. Source
  code is opened only when there is no dependency file, and only the library
  names on import lines are kept. The folder name, paths and contents never leave the computer.
- **`match` never sends a library name.** A rule may use a dependency to
  recognise a project, but its search words describe what the library is for.
  Evidence is checked on this computer, so it may name a library.
- **No true reason, no result.** A popular repo without the rule's evidence in
  its own description or topics is not shown. An honest "Nothing strong
  found" beats padding the list.
- **Scoring weights live in one place** (`matching.WEIGHTS`) so they can be
  adjusted without reading the filter code. Evidence and topic matches count
  most; stars, activity, licence and GitHub's rank only break ties.
- **`match` picks a varied set.** Each result chosen for a need makes the next
  one for that need worth less, and general advice (a linter, tests, CI) gets one
  place at the end of the list, because what fits every project says little about this one.

## Dependencies

- **httpx**: sends HTTP requests to GitHub.
- **textual**: draws the full-screen view and handles its keys and mouse.
- **platformdirs**: finds the right cache and settings folders on Windows, macOS and Linux.
- **pytest, pytest-asyncio, respx, Ruff** (development only): tests, tests of the screen, fake HTTP answers, and lint and formatting.
