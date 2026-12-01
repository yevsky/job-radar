"""Conversations: create, list, read, rename, delete; nobody sees another user's chats."""

from fastapi import status
from httpx import AsyncClient

from tests.chat.conftest import Headers, Script, say, send


async def test_a_new_conversation_has_no_title(
    api: AsyncClient, chat_id: int, headers: Headers
) -> None:
    body = (await api.get(f'/chat/{chat_id}', headers=headers)).json()
    assert body['title'] is None
    assert body['messages'] == []
    assert body['actions'] == []


async def test_the_first_message_becomes_the_title(
    api: AsyncClient, chat_id: int, headers: Headers, script: Script
) -> None:
    script(say('Hi!'))
    await send(api, headers, chat_id, 'x' * 100)
    await send(api, headers, chat_id, 'Second message')
    body = (await api.get(f'/chat/{chat_id}', headers=headers)).json()
    assert body['title'] == 'x' * 80


async def test_list_is_newest_first(
    api: AsyncClient, headers: Headers, chat_id: int, script: Script
) -> None:
    second = (await api.post('/chat', headers=headers)).json()['id']
    script(say('Hi!'))
    await send(api, headers, chat_id, 'Hello')  # the older one is now the last active
    ids = [row['id'] for row in (await api.get('/chat', headers=headers)).json()]
    assert ids == [chat_id, second]


async def test_rename(api: AsyncClient, headers: Headers, chat_id: int) -> None:
    response = await api.patch(
        f'/chat/{chat_id}', json={'title': '  Python jobs  '}, headers=headers
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.json()['title'] == 'Python jobs'
    assert (await api.get(f'/chat/{chat_id}', headers=headers)).json()['title'] == 'Python jobs'


async def test_a_rename_keeps_the_chats_place_in_the_list(
    api: AsyncClient, headers: Headers, chat_id: int
) -> None:
    newer = (await api.post('/chat', headers=headers)).json()['id']
    await api.patch(f'/chat/{chat_id}', json={'title': 'Renamed'}, headers=headers)
    ids = [row['id'] for row in (await api.get('/chat', headers=headers)).json()]
    assert ids == [newer, chat_id]


async def test_a_renamed_chat_keeps_its_name_after_the_next_message(
    api: AsyncClient, headers: Headers, chat_id: int, script: Script
) -> None:
    await api.patch(f'/chat/{chat_id}', json={'title': 'My name'}, headers=headers)
    script(say('Hi!'))
    await send(api, headers, chat_id, 'Hello')
    assert (await api.get(f'/chat/{chat_id}', headers=headers)).json()['title'] == 'My name'


async def test_a_title_must_have_text_and_fit(
    api: AsyncClient, headers: Headers, chat_id: int
) -> None:
    for title in ['', '   ', 'x' * 81]:
        response = await api.patch(f'/chat/{chat_id}', json={'title': title}, headers=headers)
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


async def test_delete(api: AsyncClient, headers: Headers, chat_id: int) -> None:
    response = await api.delete(f'/chat/{chat_id}', headers=headers)
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert (
        await api.get(f'/chat/{chat_id}', headers=headers)
    ).status_code == status.HTTP_404_NOT_FOUND


async def test_another_users_conversation_is_404(
    api: AsyncClient, chat_id: int, other_headers: Headers
) -> None:
    assert (await api.get('/chat', headers=other_headers)).json() == []
    for response in [
        await api.get(f'/chat/{chat_id}', headers=other_headers),
        await api.delete(f'/chat/{chat_id}', headers=other_headers),
        await api.patch(f'/chat/{chat_id}', json={'title': 'Mine'}, headers=other_headers),
        await api.post(f'/chat/{chat_id}/messages', json={'content': 'Hi'}, headers=other_headers),
        await api.post(f'/chat/{chat_id}/actions/1/confirm', headers=other_headers),
        await api.post(f'/chat/{chat_id}/actions/1/cancel', headers=other_headers),
    ]:
        assert response.status_code == status.HTTP_404_NOT_FOUND
