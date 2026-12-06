"""Single production execution path. Legacy engines are comparison-only."""
from spatial_harness.core import Workspace
from spatial_harness.models.providers import MODEL_BACKENDS

async def execute_backend(name: str, ws: Workspace, task: str, timeout: int,
                          on_event=None, engine="opencode") -> dict:
    if engine != "opencode":
        raise ValueError("Production tasks use OpenCode; use the separate comparison command for legacy engines")
    if name not in MODEL_BACKENDS:
        raise ValueError("Select an API model provider for OpenCode")
    from spatial_harness.agent.coding_runtime import run
    return await run(ws, name, task, timeout, on_event, engine="opencode")
