"""Tests de l'arrêt propre du rechargement automatique (TICKET-63)."""

import asyncio
from threading import Event
from unittest.mock import MagicMock

from phishing_detection.inference import main


def test_shutdown_while_waiting(monkeypatch):
    """Arrête la tâche sans attendre le prochain intervalle."""

    monkeypatch.setattr(main, "RELOAD_INTERVAL_SECONDS", 30)

    manager = MagicMock()

    async def scenario():
        stop_event = asyncio.Event()

        task = asyncio.create_task(
            main.reload_champion_periodically(
                manager,
                stop_event,
            )
        )

        await asyncio.sleep(0)

        stop_event.set()

        await asyncio.wait_for(task, timeout=2)

        assert task.done()
        assert not task.cancelled()

        manager.refresh.assert_not_called()

    asyncio.run(scenario())


def test_shutdown_waits_for_active_reload(monkeypatch):
    """Attend la fin du rechargement avant de terminer la tâche."""

    monkeypatch.setattr(main, "RELOAD_INTERVAL_SECONDS", 0.01)

    manager = MagicMock()

    loading_started = Event()
    allow_loading = Event()
    loading_finished = Event()

    def slow_refresh():
        loading_started.set()

        if not allow_loading.wait(timeout=5):
            raise TimeoutError("Rechargement trop long")

        loading_finished.set()

    manager.refresh.side_effect = slow_refresh

    async def scenario():
        stop_event = asyncio.Event()

        task = asyncio.create_task(
            main.reload_champion_periodically(
                manager,
                stop_event,
            )
        )

        try:
            started = await asyncio.to_thread(
                loading_started.wait,
                5,
            )

            assert started

            stop_event.set()

            await asyncio.sleep(0.05)

            assert not task.done()
            assert not loading_finished.is_set()

        finally:
            stop_event.set()
            allow_loading.set()

            await asyncio.wait_for(task, timeout=5)

        assert task.done()
        assert not task.cancelled()
        assert loading_finished.is_set()

        manager.refresh.assert_called_once()

    asyncio.run(scenario())