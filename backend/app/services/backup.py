import os
import zipfile
import shutil
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class BackupService:
    """
    Serviço de backup — stub para PostgreSQL.

    Em produção com Railway, os backups do PostgreSQL são gerenciados
    pelo serviço de banco de dados gerenciado (automatic backups).
    Este serviço fica disponível para reimplementação futura via
    pg_dump ou API do Railway.
    """

    def __init__(self, drive_folder_id: str = None):
        logger.info(
            "BackupService: PostgreSQL backups are managed by Railway. "
            "This service is a stub until a pg_dump strategy is implemented."
        )

    def executar_backup_completo(self):
        """No-op — Railway managed PostgreSQL has automatic backups."""
        logger.info("BackupService.executar_backup_completo() called — no-op for PostgreSQL.")
