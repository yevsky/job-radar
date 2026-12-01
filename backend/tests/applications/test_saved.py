from fastapi import status
from httpx import AsyncClient

from app.models import JobOffer
from tests.helpers import auth_header

URL = '/saved-jobs'


async def test_save_returns_201_and_lists_it(
    api: AsyncClient, access_token: str, offer: JobOffer
) -> None:
    response = await api.post(
        URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()['job_offer']['id'] == offer.id
    assert response.json()['status'] == 'saved'
    listed = (await api.get(URL, headers=auth_header(access_token))).json()
    assert [s['job_offer']['id'] for s in listed] == [offer.id]


async def test_saved_offer_is_an_application_with_status_saved(
    api: AsyncClient, access_token: str, offer: JobOffer
) -> None:
    await api.post(URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token))

    applications = (await api.get('/applications', headers=auth_header(access_token))).json()

    assert [(a['job_offer']['id'], a['status']) for a in applications] == [(offer.id, 'saved')]


async def test_save_twice_returns_200(api: AsyncClient, access_token: str, offer: JobOffer) -> None:
    await api.post(URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token))

    response = await api.post(
        URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert len((await api.get(URL, headers=auth_header(access_token))).json()) == 1


async def test_save_missing_offer_returns_404(api: AsyncClient, access_token: str) -> None:
    response = await api.post(
        URL, json={'job_offer_id': 999_999}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND


async def test_applied_offer_is_not_listed_as_saved(
    api: AsyncClient, access_token: str, offer: JobOffer
) -> None:
    app_id = (
        await api.post(URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token))
    ).json()['id']
    await api.patch(
        f'/applications/{app_id}', json={'status': 'applied'}, headers=auth_header(access_token)
    )

    assert (await api.get(URL, headers=auth_header(access_token))).json() == []


async def test_unsave_returns_204(api: AsyncClient, access_token: str, offer: JobOffer) -> None:
    await api.post(URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token))

    response = await api.delete(f'{URL}/{offer.id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert (await api.get(URL, headers=auth_header(access_token))).json() == []
    assert (await api.get('/applications', headers=auth_header(access_token))).json() == []


async def test_unsave_not_saved_returns_404(
    api: AsyncClient, access_token: str, offer: JobOffer
) -> None:
    response = await api.delete(f'{URL}/{offer.id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND


async def test_unsave_keeps_an_application_already_sent(
    api: AsyncClient, access_token: str, offer: JobOffer
) -> None:
    await api.post(
        '/applications', json={'job_offer_id': offer.id}, headers=auth_header(access_token)
    )

    response = await api.delete(f'{URL}/{offer.id}', headers=auth_header(access_token))

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert len((await api.get('/applications', headers=auth_header(access_token))).json()) == 1


async def test_saved_offers_are_per_user(
    api: AsyncClient, access_token: str, other_token: str, offer: JobOffer
) -> None:
    await api.post(URL, json={'job_offer_id': offer.id}, headers=auth_header(other_token))

    assert (await api.get(URL, headers=auth_header(access_token))).json() == []


async def test_save_of_an_offer_already_applied_to_says_its_status(
    api: AsyncClient, access_token: str, offer: JobOffer
) -> None:
    """The Save button uses the status to show "Applied" instead of a Saved it can't undo."""
    await api.post(
        '/applications',
        json={'job_offer_id': offer.id, 'status': 'interview'},
        headers=auth_header(access_token),
    )

    response = await api.post(
        URL, json={'job_offer_id': offer.id}, headers=auth_header(access_token)
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()['status'] == 'interview'
