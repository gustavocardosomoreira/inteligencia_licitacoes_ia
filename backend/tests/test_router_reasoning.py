from langchain_core.messages import AIMessage, ToolMessage

from app.llm.router import convert_to_litellm_messages, extract_reasoning_deltas


def test_reasoning_normalization_exposes_only_displayable_structured_blocks():
    delta = {
        "reasoning_content": "Plano inicial. ",
        "reasoning_details": [
            {"type": "reasoning.text", "text": "Comparando critérios. "},
            {"type": "reasoning.summary", "summary": "Resumo verificável."},
            {"type": "reasoning.encrypted", "data": "ciphertext", "id": "secret-id"},
        ],
    }

    assert extract_reasoning_deltas(delta) == [
        "Plano inicial. ",
        "Comparando critérios. ",
        "Resumo verificável.",
    ]


def test_tool_continuation_preserves_reasoning_details_without_flattening_private_blocks():
    reasoning_details = [
        {"type": "reasoning.text", "text": "Vou consultar a ferramenta."},
        {"type": "reasoning.encrypted", "data": "opaque", "id": "reasoning-1"},
    ]
    messages = [
        AIMessage(
            content="",
            tool_calls=[{"id": "call-1", "name": "buscar", "args": {"q": "água"}, "type": "tool_call"}],
            additional_kwargs={
                "reasoning_details": reasoning_details,
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "buscar", "arguments": "{\"q\":\"água\"}"},
                }],
            },
        ),
        ToolMessage(content="resultado", tool_call_id="call-1"),
    ]

    converted = convert_to_litellm_messages(messages)

    assert converted[0]["role"] == "assistant"
    assert converted[0]["reasoning_details"] == reasoning_details
    assert converted[0]["tool_calls"][0]["id"] == "call-1"
    assert converted[1] == {"role": "tool", "content": "resultado", "tool_call_id": "call-1"}
