import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.auth import BasicAuthMiddleware


@pytest.fixture()
def client():
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/live")
    def live():
        return {"secret": 1}

    @app.websocket("/ws/live")
    async def ws(socket: WebSocket):
        await socket.accept()
        await socket.send_json({"type": "snapshot"})
        await socket.close()

    app.add_middleware(BasicAuthMiddleware, username="admin", password="s3cret:pass")
    return TestClient(app)


def test_requires_login(client):
    r = client.get("/api/live")
    assert r.status_code == 401
    assert r.headers["www-authenticate"].startswith('Basic realm="')


def test_accepts_correct_credentials(client):
    assert client.get("/api/live", auth=("admin", "s3cret:pass")).json() == {"secret": 1}


@pytest.mark.parametrize("auth", [("admin", "wrong"), ("root", "s3cret:pass"), ("admin", "s3cret")])
def test_rejects_wrong_credentials(client, auth):
    assert client.get("/api/live", auth=auth).status_code == 401


def test_rejects_malformed_header(client):
    assert client.get("/api/live", headers={"Authorization": "Basic !!!"}).status_code == 401
    assert client.get("/api/live", headers={"Authorization": "Bearer abc"}).status_code == 401


def test_health_is_open(client):
    assert client.get("/api/health").status_code == 200


def test_websocket(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live") as ws:
            ws.receive_json()
    with client.websocket_connect("/ws/live", headers={"Authorization": "Basic YWRtaW46czNjcmV0OnBhc3M="}) as ws:
        assert ws.receive_json() == {"type": "snapshot"}
