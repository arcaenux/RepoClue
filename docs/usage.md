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

## Saved answers (cache)

RepoClue saves each search answer for one hour, so repeating a search is
instant, works offline and does not use up GitHub's limits. Use `--refresh`
to get a fresh answer. Only GitHub's public answers are saved, never a token.

Saved answers live in your system's cache folder:

| System | Folder |
|---|---|
| Windows | `%LOCALAPPDATA%\repoclue\Cache\http` |
| macOS | `~/Library/Caches/repoclue/http` |
| Linux | `~/.cache/repoclue/http` (or `$XDG_CACHE_HOME/repoclue/http`) |

Deleting that folder is always safe.

## GitHub token (optional)

Without a token, GitHub allows 10 searches a minute. With one, 30.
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

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Success, including a search with no results |
| `1` | Something went wrong (bad input, limit reached, network or GitHub error) |
| `2` | The command was typed wrong, e.g. an unknown option |
