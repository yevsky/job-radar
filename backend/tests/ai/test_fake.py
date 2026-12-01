import pytest

from app.ai.base import AIProviderError, ChatMessage
from app.ai.fake import FakeAIProvider

MESSAGES = [
    ChatMessage(role='system', content='Answer only with JSON.'),
    ChatMessage(role='user', content='We need a Python developer.'),
]


async def test_returns_responses_in_order() -> None:
    provider = FakeAIProvider(responses=['first', 'second'])
    assert await provider.chat(MESSAGES) == 'first'
    assert await provider.chat(MESSAGES) == 'second'


async def test_repeats_the_last_response_when_the_queue_is_empty() -> None:
    provider = FakeAIProvider(responses=['first', 'last'])
    answers = [await provider.chat(MESSAGES) for _ in range(4)]
    assert answers == ['first', 'last', 'last', 'last']


async def test_without_responses_returns_an_empty_json_object() -> None:
    assert await FakeAIProvider().chat(MESSAGES) == '{}'


async def test_records_the_messages_of_every_call() -> None:
    provider = FakeAIProvider()
    other = [ChatMessage(role='user', content='Hi')]
    await provider.chat(MESSAGES)
    await provider.chat(other, json_mode=False)
    assert provider.calls == [MESSAGES, other]


async def test_recorded_messages_dont_change_when_the_caller_changes_its_list() -> None:
    provider = FakeAIProvider()
    messages = list(MESSAGES)
    await provider.chat(messages)
    messages.append(ChatMessage(role='user', content='One more'))
    assert provider.calls == [MESSAGES]


async def test_failing_fake_raises_and_still_records_the_call() -> None:
    provider = FakeAIProvider(responses=['never returned'], fail=True)
    with pytest.raises(AIProviderError):
        await provider.chat(MESSAGES)
    assert provider.calls == [MESSAGES]


async def test_test_method_reports_health() -> None:
    assert await FakeAIProvider().test() is True
    assert await FakeAIProvider(fail=True).test() is False


def test_name_and_model_are_fake() -> None:
    provider = FakeAIProvider()
    assert provider.name == 'fake'
    assert provider.model == 'fake'
