"""Small helpers for exercising the public AGY tool lifecycle hooks in tests."""

from google.antigravity import types as agy_types
from google.antigravity.hooks import hooks as agy_hooks


async def dispatch_native_tool_completion(
    config, tool_name: str, call_id: str, status: str
):
    if status == "error":
        hook_type = agy_hooks.OnToolErrorHook
        data = agy_types.ToolExecutionError(
            "intentional test tool failure",
            tool_name=tool_name,
            call_id=call_id,
        )
    else:
        hook_type = agy_hooks.PostToolCallHook
        data = agy_types.ToolResult(name=tool_name, id=call_id)

    hook = next((item for item in config.hooks if isinstance(item, hook_type)), None)
    assert hook is not None, f"missing configured {hook_type.__name__}"
    assert await hook.run(context=None, data=data) is None
