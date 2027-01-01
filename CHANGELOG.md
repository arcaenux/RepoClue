# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0b4] - 2027-01-01

A fourth beta: everything RepoClue does is now in the full-screen view.

### Changed

- `repoclue match` opens the full screen at once. It shows the searches it would make
  there, where you can drop, change or add to them before anything is sent, and go back
  to them from the results. Before, it asked as plain text first.

### Added

- Three tabs, always in view: Search, This project and Inspect. Press `tab` (even while
  typing), `1`, `2` or `3`, or click. Each tab keeps its place while you visit another.
- Inspect a repo on the screen by typing `owner/name` or pasting its link.
- `?` shows every key.

## [0.2.0b3] - 2027-01-01

A third beta: the full-screen view now opens by default.

### Added

- `repoclue match --plain` prints the results as text.

### Changed

- `repoclue` on its own opens the full screen instead of printing short help. The full
  help is still `repoclue --help`.
- `repoclue match` opens the full screen once you agree to the search words. With
  `--yes` or `--details`, or in a script or pipe, it prints text as before.

## [0.2.0b2] - 2027-01-01

A second beta, with a full-screen view. `match` still guesses wrong often: when we
judged it on ten of our own projects, five clearly got at least two useful repos in
the top three.

### Added

- `repoclue browse [TOPIC]`: search full screen, with a preview of each repo saying
  what it is, who it is for, whether it is alive and how to start. Filter by
  language, load more, open a repo in your browser or copy its clone command.
- `repoclue match --ui` shows a project's suggestions on the same screen.
- Four sets of colours, changed with `t` and remembered.

### Changed

- `match` lists general advice, such as a linter, after repos that fit your project.
- `repoclue browse` is now a command. To search for that word, use
  `repoclue search browse`.

### Fixed

- "Who is it for" no longer mistakes "user interfaces" for people, or quotes advice
  to contributors.
- `match` no longer takes a web framework's "router" for network hardware, or offers
  repos made for CodeIgniter, CakePHP, Yii, WooCommerce, PrestaShop or Shopify to
  projects that do not use them.
- "What is it" no longer repeats a README sentence the description already says.
- `match` shows each repo's link again without `--details`, so you can open it.

## [0.2.0b1] - 2027-01-01

A beta. `match` is new and its guesses are often wrong: in our last check on 89
public projects, the first guess was right about 6 times in 10. You see every
guess first and can drop or change it before anything is sent.

### Added

- `repoclue match [FOLDER]` looks at a project's README, dependency files and file
  names (never secrets; in source code, only import lines, and only when there is
  no dependency file), turns what it finds into at most five GitHub
  searches and shows the exact words before sending anything. Results are filtered
  and ranked, and every result has a true reason joining a fact about the project
  with a fact from the repo. Uses built-in rules in `needs.toml` and everyday
  subjects in `subjects.toml` and technical topics in `topics.toml`; `--need TEXT`
  adds your own search. Before searching you can drop, change or add to its
  guesses; `--yes` skips the question and makes fewer, safer guesses.
  Screens are short by default; `--details` shows links and full reasons.
- `repoclue inspect REPO` explains one repo at a glance: what it is, who it is for,
  whether it is alive, its licence and how to start. Takes `owner/name` or a GitHub link.
- `repoclue search QUERY` command. The old form, `repoclue QUERY`, still works.
- `--refresh` to ignore saved answers. Search answers are now saved for one hour,
  so repeated searches are instant, work offline and spare GitHub's limits.
- A warning about new repos with many stars but no forks, a common sign of fake
  popularity. `match` leaves them out and says how many.
- Optional GitHub token support, found in `GH_TOKEN`, `GITHUB_TOKEN` or `gh auth token`.
- Running `repoclue` with no arguments shows short help with examples.
- `--version`.
- Each result now shows its language.
- Tests and Ruff run on GitHub for every pull request and push to main, on Ubuntu and
  Windows with Python 3.11 and 3.15.

### Changed

- Results are ranked by relevance (`--sort best-match`) by default instead of by stars.
- Search words no longer need quotes: `repoclue search web scraper` works.
- Error messages are clearer and go to stderr instead of stdout.

### Fixed

- A 403 that is not a rate limit is no longer reported as one.
- Rate limit messages now say when to try again.
- Text from GitHub is cleaned of terminal control characters before display.
- No crash or garbled text on Windows terminals that cannot show `★`, or in Git Bash.
- Removed hidden byte-order marks from three source files.

## [0.1.0] - 2026-11-17

### Added

- Search public GitHub repositories from the command line with `repoclue QUERY`.
- Filter results by programming language with `--language`.
- Filter results by minimum star count with `--min-stars`.
- Sort results by stars, forks, or last update with `--sort`.
- Limit the number of results with `--limit` (1-100).
- Print each repository's full name, star count, description, and URL.
- Show a clear message and exit with code 1 for empty queries, GitHub API errors, rate limits, and network failures.

[Unreleased]: https://github.com/arcaenux/RepoClue/compare/v0.2.0b4...HEAD
[0.2.0b4]: https://github.com/arcaenux/RepoClue/compare/v0.2.0b3...v0.2.0b4
[0.2.0b3]: https://github.com/arcaenux/RepoClue/compare/v0.2.0b2...v0.2.0b3
[0.2.0b2]: https://github.com/arcaenux/RepoClue/compare/v0.2.0b1...v0.2.0b2
[0.2.0b1]: https://github.com/arcaenux/RepoClue/compare/v0.1.0...v0.2.0b1
[0.1.0]: https://github.com/arcaenux/RepoClue/releases/tag/v0.1.0
