import httpx
import pytest
import respx

from repoclue.display import format_results
from repoclue.github.client import GitHubClient
from repoclue.github.errors import RateLimitError


@respx.mock
def test_search_basic():
    respx.get("https://api.github.com/search/repositories").mock(
        return_value=httpx.Response(
            200,
            json={"total_count": 1, "items": [{"full_name": "a/b"}]},
        )
    )

    with GitHubClient() as client:
        result = client.search_repositories("web scraper")

    assert result["total_count"] == 1
    assert len(result["items"]) == 1


@respx.mock
def test_search_qualifiers():
    respx.get("https://api.github.com/search/repositories").mock(
        return_value=httpx.Response(
            200,
            json={"total_count": 0, "items": []},
        )
    )

    with GitHubClient() as client:
        client.search_repositories("web scraper", language="python", min_stars=100)

        sent_url = str(respx.calls.last.request.url)
        assert "language%3Apython" in sent_url
        assert "stars%3A%3E%3D100" in sent_url


def test_search_empty_query():
    with GitHubClient() as client:
        with pytest.raises(ValueError):
            client.search_repositories("")


@respx.mock
def test_rate_limit():
    # A 429 always means "too many requests". The client turns it into
    # RateLimitError, so cli.py never has to look at status codes.
    respx.get("https://api.github.com/search/repositories").mock(return_value=httpx.Response(429))

    with GitHubClient() as client:
        with pytest.raises(RateLimitError):
            client.search_repositories("anything")


def test_format_results(capsys):
    # capsys is a pytest fixture — pytest passes it in automatically when you
    # name it as a parameter. It captures everything printed during the test.
    # After calling format_results, capsys.readouterr() gives you a snapshot
    # of stdout and stderr as plain strings you can assert against.
    fake_result = {
        "total_count": 1,
        "items": [
            {
                "full_name": "alice/awesome-repo",
                "stargazers_count": 42,
                "description": "A test repository.",
                "html_url": "https://github.com/alice/awesome-repo",
            }
        ],
    }

    format_results(fake_result)

    captured = capsys.readouterr()
    assert "alice/awesome-repo" in captured.out
    assert "https://github.com/alice/awesome-repo" in captured.out


@respx.mock
def test_default_sort_is_best_match():
    route = respx.get("https://api.github.com/search/repositories").mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    with GitHubClient() as client:
        client.search_repositories("web scraper")
    params = route.calls.last.request.url.params
    assert "sort" not in params
    assert "order" not in params


@respx.mock
def test_sort_by_stars_when_asked():
    route = respx.get("https://api.github.com/search/repositories").mock(
        return_value=httpx.Response(200, json={"total_count": 0, "items": []})
    )
    with GitHubClient() as client:
        client.search_repositories("web scraper", sort="stars")
    params = route.calls.last.request.url.params
    assert params["sort"] == "stars"
    assert params["order"] == "desc"
