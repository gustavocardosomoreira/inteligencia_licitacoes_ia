"""Loopback-only product ASGI fixture for the composed frontend parity suite.

Only the model provider is scripted. No AGY/AG-UI events or history are fabricated.
"""
import asyncio
import json
import os
import re
import socket
import tempfile
from pathlib import Path

os.environ['DATABASE_URL'] = 'sqlite://'

import uvicorn
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.api.agui_endpoints import create_product_agui_router
from app.api.workspace_endpoints import router as workspace_router
from app.core.config import settings
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceConversation, WorkspaceCandidate
from app.investigation.persistence import WorkspaceInvestigation
from app.services.maestro_agent import MaestroAgentService
from app.services.maestro_agui_runtime import MaestroAguiRuntime


class ScriptedModel:
    def __init__(self):
        self.calls = []
        self.released = set()
        self.started = set()

    @staticmethod
    def chunk(text, finish=None):
        return {'choices': [{'delta': {'role': 'assistant', 'content': text}, 'finish_reason': finish}]}

    @staticmethod
    def tool(name, args, call_id):
        return {'choices': [{'delta': {'role': 'assistant', 'tool_calls': [{
            'index': 0, 'id': call_id, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}]}, 'finish_reason': 'tool_calls'}]}

    async def astream_raw(self, messages, **kwargs):
        users = [m for m in messages if m.type == 'human']
        prompt = str(users[-1].content) if users else ''
        match = re.search(r'<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>', prompt, re.S)
        if match:
            prompt = match.group(1)
        names = [t.get('function', {}).get('name') for t in kwargs.get('tools') or []]
        self.calls.append({'prompt': prompt, 'messages': str(messages), 'tools': names,
            'tool_results': [str(m.content) for m in messages if m.type == 'tool']})
        # The final tool result is part of the actual AGY continuation.
        continuation = messages[-1].type == 'tool'
        for tag in ('hold-a', 'hold-cancel'):
            if tag in prompt and not continuation:
                yield self.chunk('partial-' + tag)
                self.started.add(tag)
                async with asyncio.timeout(30):
                    while tag not in self.released:
                        await asyncio.sleep(.03)
                yield self.chunk('-done', 'stop')
                return
        if 'question-' in prompt and not continuation:
            yield self.tool('ask_question', {'Questions': [{'Question': 'Qual caminho?',
                'Options': ['Alpha', 'Beta'], 'IsMultiSelect': False}]}, 'question-call')
        elif 'client-tool' in prompt and not continuation:
            # A delegated tool must reach the actual model via the client's RunAgentInput.
            assert 'client_lookup' in names, f'Client tool missing from model tools: {names}'
            yield self.tool('client_lookup', {}, 'client-call')
        elif 'child-case' in prompt and not continuation and 'invoke_subagent' in names:
            yield self.tool('invoke_subagent', {'Subagents': [{'TypeName': 'deep-document-analysis',
                'Role': 'analista', 'Prompt': 'child-evidence'}]}, 'child-launch')
        elif 'child-evidence' in prompt:
            yield self.chunk('child-evidence-result', 'stop')
        else:
            yield self.chunk('reply:' + prompt, 'stop')


def serve(root):
    settings.AGY_STORAGE_DIR = str(root / 'agy')
    settings.DEEP_ANALYSIS_ENABLED = True
    engine = create_engine(f'sqlite:///{root / "fixture.db"}')
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        for ws, convs, candidate in [('ws', ['a', 'b', 'cancel', 'hitl', 'child', 'raw', 'tool', 'new-source'], 4), ('other', ['z'], 8)]:
            db.add(Workspace(id=ws, descricao_necessidade='scope-' + ws, criterios_json='{}'))
            db.add_all([WorkspaceConversation(id=c, workspace_id=ws, title=c,
                sdk_storage_path=str(root / 'agy' / ws / c)) for c in convs])
            db.add(WorkspaceCandidate(id=candidate, workspace_id=ws,
                numero_controle_pncp=f'fixture-{candidate}', title=f'candidate-{candidate}'))
            db.add(WorkspaceInvestigation(id='inv-' + ws, workspace_id=ws,
                primary_capability='benchmarking', mission='mission-' + ws,
                origin='user_chat', summary_line='fixture'))
        db.commit()
    model = ScriptedModel()
    runtime = MaestroAguiRuntime(service_factory=lambda **kw: MaestroAgentService(llm=model, **kw),
                                 app_data_dir=str(root / 'home'))
    app = FastAPI()
    app.include_router(workspace_router)
    app.include_router(create_product_agui_router(runtime))
    app.router.add_event_handler('shutdown', runtime.close)

    def db_dependency():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = db_dependency

    @app.get('/fixture/state')
    def state():
        return {'calls': model.calls, 'started': sorted(model.started)}

    @app.post('/fixture/release/{tag}')
    def release(tag: str):
        model.released.add(tag)
        return {'released': tag}

    server = uvicorn.Server(uvicorn.Config(app, log_level='warning'))

    @app.post('/fixture/shutdown')
    def shutdown():
        server.should_exit = True
        return {'shutdown': True}

    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        print(f'PARITY_PORT={sock.getsockname()[1]}', flush=True)
        server.run(sockets=[sock])
    engine.dispose()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='maestro-parity-') as directory:
        serve(Path(directory))




