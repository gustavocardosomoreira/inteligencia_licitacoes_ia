class AllowConversationDeletionRetention:
    """Test-only retention fake for cases that do not exercise Investigation retention."""

    def preserve_before_delete(self, db, context, workspace_id, conversation_id) -> None:
        return None
