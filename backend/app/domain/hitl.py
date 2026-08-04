from typing import List, Dict, Any
from pydantic import BaseModel

class HitlCheckpointInterrupt(Exception):
    def __init__(
        self,
        pergunta: str,
        opcoes: List[str],
        checkpoint_id: str,
        conversation_history: List[Dict[str, Any]],
        pending_tool_call_id: str
    ):
        super().__init__(pergunta)
        self.pergunta = pergunta
        self.opcoes = opcoes
        self.checkpoint_id = checkpoint_id
        self.conversation_history = conversation_history
        self.pending_tool_call_id = pending_tool_call_id


class HitlState(BaseModel):
    checkpoint_id: str
    pergunta: str
    opcoes: List[str]
    conversation_history: List[Dict[str, Any]]
    pending_tool_call_id: str
