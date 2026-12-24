# Architecture

## Who does what

**`cli.py`** owns the command line: the commands and options, and the
message shown for each kind of error. It does not know how HTTP works or
how results are laid out.

**`github/`** owns everything about GitHub. `client.py` is the only code
that sends requests. `auth.py` finds a token. `errors.py` turns failed
responses into specific errors (`RateLimitError`, `BadTokenError`,
`AccessDeniedError`, `NetworkError`, `APIError`), so the rest of RepoClue
never looks at status codes or headers.

**`display.py`** owns presentation. It turns GitHub's answer into readable
lines and picks plain symbols on terminals that cannot show `★`.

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

## Decisions

- **Best match by default.** Without a `sort`, GitHub ranks by relevance.
  Sorting by stars lets famous repos that merely mention a word win.
- **403 is not always a rate limit.** GitHub signals a limit with
  `x-ratelimit-remaining: 0`, `retry-after` or a "rate limit" message.
  Any other 403 means access was refused.
- **The cache key ignores the token.** Public search results are the same
  for everyone, and the token must never be written to disk.
- **A rejected token stops the search** with a message naming where the
  token came from. Silently continuing without it would hide the problem.
- **Git Bash on Windows** shows UTF-8, but Python cannot detect that, so
  `cli.py` switches output to UTF-8 when `MSYSTEM` is set.

## Dependencies

- **httpx**: sends HTTP requests to GitHub.
- **platformdirs**: finds the right cache folder on Windows, macOS and Linux.
- **pytest, respx, Ruff** (development only): tests, fake HTTP answers, and lint and formatting.
