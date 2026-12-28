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

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Success, including a search with no results |
| `1` | Something went wrong (bad input, limit reached, network or GitHub error) |
| `2` | The command was typed wrong, e.g. an unknown option |
