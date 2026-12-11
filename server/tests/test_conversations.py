from httpx import AsyncClient

from tests.conftest import auth_headers, login


async def create_conversation(client: AsyncClient, tokens: dict) -> dict:
    response = await client.post(
        "/api/ai/conversations", headers=auth_headers(tokens), json={}
    )
    assert response.status_code == 200
    return response.json()["data"]


async def test_conversation_crud(client: AsyncClient):
    tokens = await login(client)
    conversation = await create_conversation(client, tokens)
    assert conversation["title"] == "新会话"

    renamed = await client.patch(
        f"/api/ai/conversations/{conversation['id']}",
        headers=auth_headers(tokens),
        json={"title": "月度排产讨论"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["title"] == "月度排产讨论"

    archived = await client.patch(
        f"/api/ai/conversations/{conversation['id']}",
        headers=auth_headers(tokens),
        json={"archived": True},
    )
    assert archived.json()["data"]["archived"] is True

    visible = await client.get(
        "/api/ai/conversations", headers=auth_headers(tokens)
    )
    assert visible.json()["data"] == []
    with_archived = await client.get(
        "/api/ai/conversations?include_archived=true",
        headers=auth_headers(tokens),
    )
    assert len(with_archived.json()["data"]) == 1

    deleted = await client.delete(
        f"/api/ai/conversations/{conversation['id']}",
        headers=auth_headers(tokens),
    )
    assert deleted.status_code == 200
    assert (
        await client.get(
            f"/api/ai/conversations/{conversation['id']}/messages",
            headers=auth_headers(tokens),
        )
    ).status_code == 404


async def test_conversations_are_private(client: AsyncClient):
    admin = await login(client, "admin")
    common = await login(client, "common")
    conversation = await create_conversation(client, admin)

    response = await client.get(
        f"/api/ai/conversations/{conversation['id']}/messages",
        headers=auth_headers(common),
    )
    assert response.status_code == 404
    assert (
        await client.patch(
            f"/api/ai/conversations/{conversation['id']}",
            headers=auth_headers(common),
            json={"title": "越权"},
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/ai/conversations/{conversation['id']}",
            headers=auth_headers(common),
        )
    ).status_code == 404
    assert (
        await client.get(
            "/api/ai/conversations", headers=auth_headers(common)
        )
    ).json()["data"] == []


async def test_archived_conversation_cannot_continue(client: AsyncClient):
    tokens = await login(client)
    conversation = await create_conversation(client, tokens)
    await client.patch(
        f"/api/ai/conversations/{conversation['id']}",
        headers=auth_headers(tokens),
        json={"archived": True},
    )
    response = await client.post(
        "/api/ai/runs/stream",
        headers=auth_headers(tokens),
        json={"content": "继续", "conversation_id": conversation["id"]},
    )
    assert response.status_code == 409
