"""Tests du trafic « normal » tiré du dataset de référence (TICKET-84)."""

import httpx
import pandas as pd

from phishing_detection.monitoring import simulate


def test_dataset_urls_samples_from_reference_dataset(monkeypatch):
    frame = pd.DataFrame({"URL": [f"https://site{i}.com" for i in range(50)], "label": 1})
    monkeypatch.setattr("phishing_detection.data.load_dataset", lambda: frame)

    urls = simulate.dataset_urls(10, seed=1)

    assert len(urls) == 10
    assert len(set(urls)) == 10
    assert set(urls) <= set(frame["URL"])
    assert urls == simulate.dataset_urls(10, seed=1)  # tirage reproductible


def test_dataset_urls_caps_at_dataset_size(monkeypatch):
    frame = pd.DataFrame({"URL": ["https://a.com", "https://b.com"], "label": 1})
    monkeypatch.setattr("phishing_detection.data.load_dataset", lambda: frame)

    assert sorted(simulate.dataset_urls(30)) == ["https://a.com", "https://b.com"]


def test_send_to_api_posts_each_url_to_predict():
    received = []

    def handler(request: httpx.Request) -> httpx.Response:
        received.append((request.url.path, request.read()))
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sent = simulate.send_to_api(["https://a.com", "https://b.com"], "http://api:8000/", client)

    assert sent == 2
    assert [path for path, _ in received] == ["/predict", "/predict"]
    assert b'"url":"https://a.com"' in received[0][1].replace(b" ", b"")


def test_default_api_url_reads_api_port_from_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("API_PORT=8001\n", encoding="utf-8")
    monkeypatch.setenv("PHISHING_ENV_FILE", str(env_file))
    monkeypatch.delenv("API_PORT", raising=False)
    monkeypatch.delenv("API_URL", raising=False)

    assert simulate.default_api_url() == "http://localhost:8001"


def test_default_api_url_prefers_api_url(monkeypatch):
    monkeypatch.setenv("API_URL", "http://api:8000")

    assert simulate.default_api_url() == "http://api:8000"
