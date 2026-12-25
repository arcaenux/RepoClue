import httpx
import respx

from repoclue.cache import Cache, make_key
from repoclue.github.client import GitHubClient

SEARCH_URL = "https://api.github.com/search/repositories"
EMPTY = {"total_count": 0, "items": []}


class FakeClock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def test_saved_value_comes_back(tmp_path):
    cache = Cache(tmp_path)
    cache.set("k", {"a": 1})
    assert cache.get("k", max_age=60) == {"a": 1}


def test_missing_key(tmp_path):
    assert Cache(tmp_path).get("nope", max_age=60) is None


def test_old_value_expires(tmp_path):
    clock = FakeClock()
    cache = Cache(tmp_path, clock=clock)
    cache.set("k", 1)
    clock.now += 61
    assert cache.get("k", max_age=60) is None


def test_value_from_the_future_is_ignored(tmp_path):
    # If the computer's clock was moved back, do not trust the entry.
    clock = FakeClock()
    cache = Cache(tmp_path, clock=clock)
    cache.set("k", 1)
    clock.now -= 3600
    assert cache.get("k", max_age=60) is None


def test_corrupt_file_is_a_miss_not_a_crash(tmp_path):
    cache = Cache(tmp_path)
    (tmp_path / "k.json").write_text("{not json", encoding="utf-8")
    assert cache.get("k", max_age=60) is None


def test_unwritable_cache_is_ignored(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    Cache(blocker / "sub").set("k", 1)  # parent is a file: cannot create folder


def test_key_ignores_param_order():
    assert make_key("/p", {"a": 1, "b": 2}) == make_key("/p", {"b": 2, "a": 1})
    assert make_key("/p", {"a": 1}) != make_key("/p", {"a": 2})


@respx.mock
def test_second_search_uses_cache(tmp_path):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=EMPTY))
    cache = Cache(tmp_path)
    for _ in range(2):
        with GitHubClient(cache=cache) as client:
            client.search_repositories("x")
    assert route.call_count == 1


@respx.mock
def test_refresh_asks_github_again_and_updates_cache(tmp_path):
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=EMPTY))
    cache = Cache(tmp_path)
    with GitHubClient(cache=cache) as client:
        client.search_repositories("x")
    with GitHubClient(cache=cache, refresh=True) as client:
        client.search_repositories("x")
    assert route.call_count == 2


@respx.mock
def test_errors_are_not_cached(tmp_path):
    route = respx.get(SEARCH_URL).mock(
        side_effect=[httpx.Response(429), httpx.Response(200, json=EMPTY)]
    )
    cache = Cache(tmp_path)
    with GitHubClient(cache=cache) as client:
        try:
            client.search_repositories("x")
        except Exception:
            pass
        assert client.search_repositories("x") == EMPTY
    assert route.call_count == 2


def test_token_is_never_written_to_cache(tmp_path):
    with respx.mock:
        respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json=EMPTY))
        with GitHubClient(token="secret-token-value", cache=Cache(tmp_path)) as client:
            client.search_repositories("x")
    for file in tmp_path.iterdir():
        assert "secret-token-value" not in file.read_text(encoding="utf-8")
