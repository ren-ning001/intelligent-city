from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

import backend.app.agent_service as agent_module
from backend.app.agent_service import AgentService
from backend.app.config import Settings
from backend.app.conversation_store import ConversationStore
from backend.app.models import Coordinate, RouteResult


def _settings(tmp_path, monkeypatch, key: str = "test-key") -> Settings:
    monkeypatch.setenv("DEEPSEEK_API_KEY", key)
    return Settings(
        _env_file=None,
        datasets_dir=tmp_path / "Datasets",
        dsh_home=tmp_path / "dsh",
    )


def _route() -> RouteResult:
    return RouteResult(
        distance_m=123.0,
        estimated_duration_min=2.0,
        network_type="walk",
        visited_points=[
            Coordinate(latitude=30.2500, longitude=120.1500),
            Coordinate(latitude=30.2510, longitude=120.1510),
        ],
        geometry={
            "type": "LineString",
            "coordinates": [[120.1500, 30.2500], [120.1510, 30.2510]],
        },
        segments=[],
    )


class FakeSession:
    def __init__(self, payloads: list[dict[str, Any]], answer: str) -> None:
        self.payloads = payloads
        self.answer = answer
        self.inputs: list[str] = []

    def run(self, input_message: str, on_notification=None):
        self.inputs.append(input_message)
        for payload in self.payloads:
            if on_notification is not None:
                on_notification(
                    SimpleNamespace(method="session.event", payload=payload)
                )
        return SimpleNamespace(
            session_id="fake-session",
            final_response=self.answer,
            finish_reason="completed",
        )


class FakeHarness:
    route_payload: dict[str, Any] | None = None

    def __init__(self, *args, **kwargs) -> None:
        self.sessions: dict[str, FakeSession] = {}

    def _session(self, session_id: str) -> FakeSession:
        if session_id not in self.sessions:
            payloads = [
                {
                    "event": {
                        "type": "tool/call",
                        "data": {
                            "callId": "call-1",
                            "name": "mcp__zyourroad__publish_tourism_itinerary",
                            "arguments": "{}",
                        },
                    }
                },
                {
                    "event": {
                        "type": "tool/result",
                        "data": {
                            "message": {
                                "source": {"callId": "call-1"},
                                "content": [
                                    {
                                        "type": "text",
                                        "text": json.dumps(
                                            self.route_payload,
                                            ensure_ascii=False,
                                        ),
                                    }
                                ],
                            }
                        },
                    }
                },
            ]
            self.sessions[session_id] = FakeSession(payloads, "已发布路线")
        return self.sessions[session_id]

    def start_session(self, session_id: str) -> FakeSession:
        return self._session(session_id)

    def resume_session(self, session_id: str) -> FakeSession:
        return self._session(session_id)

    def close(self) -> None:
        pass


def test_agent_startup_checks_report_missing_key(
    tmp_path,
    monkeypatch,
) -> None:
    settings = _settings(tmp_path, monkeypatch, key="")
    service = AgentService(settings, ConversationStore(settings))

    checks = service.startup_checks()

    assert checks["ready"] is False
    assert checks["deepseek_configured"] is False
    assert checks["dsh_patch_present"] is True
    assert checks["sdk_importable"] is True
    assert any("DeepSeek" in issue for issue in checks["issues"])
    with pytest.raises(RuntimeError, match="DeepSeek"):
        service.chat("你好", "session-missing-key")
    messages = service.conversations.messages("session-missing-key")
    assert [item["role"] for item in messages] == ["user", "system"]
    assert "DeepSeek" in messages[-1]["content"]


def test_agent_chat_collects_published_route(
    tmp_path,
    monkeypatch,
) -> None:
    settings = _settings(tmp_path, monkeypatch)
    service = AgentService(settings, ConversationStore(settings))
    monkeypatch.setattr(agent_module, "DeepSeekHarness", FakeHarness)
    route = _route()
    FakeHarness.route_payload = route.model_dump()

    response = service.chat("规划一条路线", "session-fake")

    assert response.session_id == "fake-session"
    assert response.finish_reason == "completed"
    assert response.answer == "已发布路线"
    assert response.route is not None
    assert response.route.distance_m == 123.0
    messages = service.conversations.messages("session-fake")
    assert [item["role"] for item in messages] == ["user", "agent"]
    events = service.conversations.events("session-fake")
    assert len(events) == 2
    snapshot = service.conversations.latest_route_snapshot("session-fake")
    assert snapshot is not None
    assert snapshot["route"]["distance_m"] == 123.0
    service.close()
