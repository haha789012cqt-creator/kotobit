"""Only text fragments enter the model gateway. No file or draft is stored."""

import json

import pytest
from test_ai_history import gateway as gateway
from test_auth_rbac import patch_user, register

API = "/api/ai/translate-document"


def payload(client):
    return {
        "expected_user_id": client.get("/api/auth/me").json()["id"],
        "target_lang": "ja",
        "segments": ["Read the sky", "The North Star stays nearly still."],
        "style": "literal",
        "context": "Astronomy, Polaris = 北極星",
    }


def test_document_fragments_are_reordered_by_id_and_do_not_create_history(client, gateway):
    calls = gateway(
        {"translations": [{"id": 1, "text": "北極星はほとんど動かない。"}, {"id": 0, "text": "空を読む"}]}
    )
    body = payload(client)
    before = client.get("/api/auth/me").json()["ai_used_today"]
    response = client.post(API, json=body)
    assert response.status_code == 200
    assert response.json() == {"translations": ["空を読む", "北極星はほとんど動かない。"]}
    assert "no-store" in response.headers["cache-control"]
    assert len(calls) == 1
    sent = json.loads(calls[0]["messages"][1]["content"])
    assert sent["segments"] == [{"id": i, "text": text} for i, text in enumerate(body["segments"])]
    assert sent["target_lang"] == "ja" and sent["context"] == body["context"] and sent["style"] == "literal"
    assert client.get("/api/auth/me").json()["ai_used_today"] == before + 1
    assert client.get("/api/ai/history").json()["total"] == 0


@pytest.mark.parametrize(
    "malformed",
    [
        [{"id": 1, "text": "a"}],
        [{"id": 0, "text": "a"}, {"id": 0, "text": "b"}],
        [{"id": 0, "text": "a"}, {"id": 2, "text": "b"}],
        [{"id": 0, "text": "a"}, {"id": 1, "text": "    "}],
        [{"id": 0, "text": "a"}, {"id": 1, "text": "broken\x00text"}],
        [{"id": 0, "text": "a"}, {"id": 1, "text": "b" * 9000}],
    ],
)
def test_unusable_batch_releases_reservation(client, gateway, malformed):
    gateway({"translations": malformed})
    response = client.post(API, json=payload(client))
    assert response.status_code == 502
    assert client.get("/api/auth/me").json()["ai_used_today"] == 0
    assert client.get("/api/ai/history").json()["total"] == 0


def test_document_batch_enforces_identity_permission_limits_and_quota(client, gateway):
    calls = gateway({"translations": [{"id": 0, "text": "空"}, {"id": 1, "text": "星"}]})
    peer, info = register(client.app, "18217778072")
    body = payload(peer)
    assert peer.post(API, json=body).status_code == 403
    patch_user(client, info, permissions_override=["ai.translate"], daily_ai_quota_override=1)
    assert peer.post(API, json=payload(client)).status_code == 409
    for bad in (
        {"segments": []},
        {"segments": ["a"] * 25},
        {"segments": ["a" * 1500] * 2},
        {"segments": ["   "]},
        {"target_lang": "es"},
        {"expected_user_id": None},
    ):
        assert peer.post(API, json=body | bad).status_code == 422
    assert calls == []
    assert peer.post(API, json=body).status_code == 200
    assert peer.post(API, json=body).status_code == 429
    assert len(calls) == 1


def test_scan_crop_requires_vision_and_never_enters_history(client, gateway):
    api = "/api/ai/translate-document-image"
    calls = gateway({"original_text": "Deep sea", "detected_lang": "en", "translation": "深海"})
    peer, user = register(client.app, "18217778911")
    data = {"expected_user_id": str(user["id"]), "target_lang": "zh"}
    files = {"image": ("region.jpg", b"\xff\xd8\xffsample", "image/jpeg")}
    patch_user(client, user, permissions_override=["ai.translate"], daily_ai_quota_override=2)
    assert peer.post(api, data=data, files=files).status_code == 403
    patch_user(client, user, permissions_override=["ai.translate", "ai.vision"], daily_ai_quota_override=2)
    assert peer.post(api, data=data | {"expected_user_id": "99999"}, files=files).status_code == 409
    assert (
        peer.post(api, data=data, files={"image": ("wrong.jpg", b"not a jpg", "image/jpeg")}).status_code == 400
    )
    assert not calls
    result = peer.post(api, data=data, files=files)
    assert result.json() == {"original_text": "Deep sea", "translation": "深海"}
    assert len(calls) == 1 and peer.get("/api/auth/me").json()["ai_used_today"] == 1
    assert peer.get("/api/ai/history").json()["total"] == 0
    gateway({"original_text": "", "detected_lang": "en", "translation": ""})
    assert peer.post(api, data=data, files=files).status_code == 502
    assert peer.get("/api/auth/me").json()["ai_used_today"] == 1
