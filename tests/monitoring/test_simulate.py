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
