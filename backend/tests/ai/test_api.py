from fastapi import status
from httpx import AsyncClient

from app.ai.fake import FakeAIProvider
from tests.conftest import UseProvider
from tests.helpers import auth_header

URL = '/admin/ai-provider'


async def test_admin_sees_provider_model_and_that_it_works(
    api: AsyncClient, admin_token: str, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider())

    response = await api.get(URL, headers=auth_header(admin_token))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {'provider': 'fake', 'model': 'fake', 'base_url': None, 'ok': True}


async def test_admin_sees_a_provider_that_doesnt_answer(
    api: AsyncClient, admin_token: str, use_provider: UseProvider
) -> None:
    use_provider(FakeAIProvider(fail=True))

    response = await api.get(URL, headers=auth_header(admin_token))

    assert response.json()['ok'] is False
