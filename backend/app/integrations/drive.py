import os
import io
from typing import Optional
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload, MediaFileUpload

# Escopos necessários para ler/escrever arquivos no Drive
SCOPES = ['https://www.googleapis.com/auth/drive.file']

class GoogleDriveClient:
    """
    Cliente para integração com a API do Google Drive para upload de backups.
    Espera-se que o usuário coloque um arquivo `credentials.json` (Service Account)
    na pasta `backend/`.
    """
    def __init__(self, credentials_path: str = "credentials.json"):
        self.credentials_path = os.path.abspath(os.path.join(os.getcwd(), '..', credentials_path))
        self.service = self._authenticate()

    def _authenticate(self):
        """Autentica via Service Account e constrói o serviço do Drive."""
        if not os.path.exists(self.credentials_path):
            print(f"[Aviso] Arquivo de credenciais não encontrado em: {self.credentials_path}")
            print("Por favor, crie uma Service Account no Google Cloud e baixe o credentials.json.")
            return None
        
        try:
            creds = service_account.Credentials.from_service_account_file(
                self.credentials_path, scopes=SCOPES)
            service = build('drive', 'v3', credentials=creds)
            return service
        except Exception as e:
            print(f"Erro ao autenticar no Google Drive: {e}")
            return None

    def upload_arquivo(self, file_path: str, file_name: str, folder_id: Optional[str] = None) -> Optional[str]:
        """
        Faz o upload de um arquivo físico para o Google Drive.
        Se um arquivo com o mesmo nome existir (no caso do BD), ele pode criar uma nova versão
        ou sobrepor dependendo da lógica. Aqui, faremos o upload simples.
        Retorna o ID do arquivo no Google Drive.
        """
        if not self.service:
            print("Serviço do Google Drive inativo. Upload abortado.")
            return None

        if not os.path.exists(file_path):
            print(f"Arquivo não encontrado para upload: {file_path}")
            return None

        file_metadata = {'name': file_name}
        if folder_id:
            file_metadata['parents'] = [folder_id]

        media = MediaFileUpload(file_path, resumable=True)

        try:
            arquivo_drive = self.service.files().create(
                body=file_metadata,
                media_body=media,
                fields='id'
            ).execute()
            
            print(f"Upload concluído: {file_name} (ID: {arquivo_drive.get('id')})")
            return arquivo_drive.get('id')
        except Exception as e:
            print(f"Erro ao fazer upload de {file_name}: {e}")
            return None
