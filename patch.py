import sys

with open("backend/app/services/turn_activity.py", "r", encoding="utf-8") as f:
    content = f.read()

# start_turn
start_turn_old = """    def start_turn(
        self,
        workspace_id: str,
        *,
        conversation_id: Optional[str] = None,
        turn_id: Optional[str] = None,
    ) -> str:
        resolved_turn_id = turn_id or uuid.uuid4().hex"""
start_turn_new = """    def start_turn(
        self,
        workspace_id: str,
        *,
        conversation_id: Optional[str] = None,
        turn_id: Optional[str] = None,
    ) -> str:
        active_turn = self.db.query(WorkspaceTurn).filter(
            WorkspaceTurn.workspace_id == workspace_id,
            WorkspaceTurn.outcome_status.in_(["running", "waiting_for_input"])
        ).first()
        if active_turn:
            raise ValueError("O workspace já possui um turn ativo.")

        resolved_turn_id = turn_id or uuid.uuid4().hex"""
content = content.replace(start_turn_old, start_turn_new)

# finish_turn
finish_turn_old = """    def finish_turn(
        self,
        workspace_id: str,
        turn_id: str,
        *,
        status: str = "completed",
        conversation_id: Optional[str] = None,
    ) -> Optional[WorkspaceTurn]:
        safe_status = status if status in {"completed", "failed", "cancelled", "awaiting_input"} else "completed"
        turn = self.db.query(WorkspaceTurn).filter_by(
            id=turn_id,
            workspace_id=workspace_id,
        ).one_or_none()
        if turn is not None:
            turn.completed_at = datetime.now(timezone.utc)
            turn.outcome_status = safe_status
            turn.conversation_id = self._conversation_id(workspace_id, conversation_id) or turn.conversation_id
            self.db.commit()
        return turn"""
finish_turn_new = """    def finish_turn(
        self,
        workspace_id: str,
        turn_id: str,
        *,
        status: str = "completed",
        conversation_id: Optional[str] = None,
        checkpoint_id: Optional[str] = None,
        checkpoint_question: Optional[str] = None,
        checkpoint_options: Optional[list[Any]] = None,
    ) -> Optional[WorkspaceTurn]:
        safe_status = status if status in {"completed", "failed", "cancelled", "waiting_for_input"} else "completed"
        if safe_status == "waiting_for_input" and not checkpoint_id:
            raise ValueError("checkpoint_id is required when status is waiting_for_input")
            
        turn = self.db.query(WorkspaceTurn).filter_by(
            id=turn_id,
            workspace_id=workspace_id,
        ).one_or_none()
        if turn is not None:
            turn.completed_at = datetime.now(timezone.utc)
            turn.outcome_status = safe_status
            turn.conversation_id = self._conversation_id(workspace_id, conversation_id) or turn.conversation_id
            turn.checkpoint_id = checkpoint_id
            turn.checkpoint_question = checkpoint_question
            turn.checkpoint_options_json = json.dumps(checkpoint_options) if checkpoint_options is not None else None
            self.db.commit()
        return turn"""
content = content.replace(finish_turn_old, finish_turn_new)

# serialize_turn
serialize_turn_old = """    outcome_status = (
        turn.outcome_status
        if isinstance(turn.outcome_status, str)
        and turn.outcome_status in {"running", "completed", "failed", "cancelled", "awaiting_input"}
        else "failed"
    )
    return {
        "id": turn.id,
        "workspace_id": turn.workspace_id,
        "conversation_id": turn.conversation_id,
        "started_at": turn.started_at,
        "completed_at": turn.completed_at,
        "outcome_status": outcome_status,
    }"""
serialize_turn_new = """    outcome_status = (
        turn.outcome_status
        if isinstance(turn.outcome_status, str)
        and turn.outcome_status in {"running", "completed", "failed", "cancelled", "waiting_for_input", "awaiting_input"}
        else "failed"
    )
    payload = {
        "id": turn.id,
        "workspace_id": turn.workspace_id,
        "conversation_id": turn.conversation_id,
        "started_at": turn.started_at,
        "completed_at": turn.completed_at,
        "outcome_status": outcome_status,
    }
    if turn.checkpoint_id:
        payload["checkpoint_id"] = turn.checkpoint_id
        payload["checkpoint_question"] = turn.checkpoint_question
        try:
            payload["checkpoint_options"] = json.loads(turn.checkpoint_options_json or "[]")
        except:
            payload["checkpoint_options"] = []
    return payload"""
content = content.replace(serialize_turn_old, serialize_turn_new)

with open("backend/app/services/turn_activity.py", "w", encoding="utf-8") as f:
    f.write(content)

