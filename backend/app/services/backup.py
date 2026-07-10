import os
import zipfile
import shutil
from datetime import datetime
from app.integrations.drive import GoogleDriveClient

class BackupService:
    """
    Serviço responsável por preparar e orquestrar os backups físicos 
    para proteção on-site (Google Drive).
    """
    def __init__(self, drive_folder_id: str = None):
        """
        drive_folder_id: O ID da pasta no Google Drive onde os backups serão salvos.
        (Opcional, se não fornecido, salva na raiz do Drive da conta de serviço)
        """
        self.drive_client = GoogleDriveClient()
        self.drive_folder_id = drive_folder_id
        
        # Caminhos dos diretórios de dados
        base_dir = os.path.abspath(os.path.join(os.getcwd(), '..', 'data'))
        self.db_path = os.path.join(base_dir, 'db', 'sqlite.db')
        self.cache_dir = os.path.join(base_dir, 'cache')
        self.temp_dir = os.path.join(base_dir, 'temp') # Usado para criar o ZIP antes do upload

    def _zipar_diretorio(self, folder_path: str, output_path: str):
        """Comprime um diretório inteiro em um arquivo ZIP."""
        if not os.path.exists(folder_path):
            print(f"Diretório {folder_path} não existe para zipar.")
            return None
            
        shutil.make_archive(output_path.replace('.zip', ''), 'zip', folder_path)
        return output_path

    def executar_backup_completo(self):
        """
        Rotina principal que será acionada pelo servidor (ex: todo dia à meia-noite).
        Faz o upload do Banco de Dados e de um ZIP do diretório de Cache de arquivos.
        """
        print("Iniciando rotina de Backup on-site...")
        data_hoje = datetime.now().strftime("%Y%m%d_%H%M")
        
        # 1. Backup do Banco de Dados (SQLite)
        if os.path.exists(self.db_path):
            nome_db = f"sqlite_backup_{data_hoje}.db"
            print(f"Enviando banco de dados: {nome_db}")
            self.drive_client.upload_arquivo(self.db_path, nome_db, self.drive_folder_id)
        
        # 2. Backup do Cache (Zip)
        if os.path.exists(self.cache_dir):
            os.makedirs(self.temp_dir, exist_ok=True)
            caminho_zip = os.path.join(self.temp_dir, f"cache_backup_{data_hoje}.zip")
            
            print(f"Compactando diretório de cache em {caminho_zip}...")
            self._zipar_diretorio(self.cache_dir, caminho_zip)
            
            print(f"Enviando cache zipado...")
            self.drive_client.upload_arquivo(caminho_zip, f"cache_backup_{data_hoje}.zip", self.drive_folder_id)
            
            # Limpa o arquivo zip temporário para não ocupar disco inútil
            if os.path.exists(caminho_zip):
                os.remove(caminho_zip)
                
        print("Rotina de backup finalizada.")
