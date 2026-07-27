#!/usr/bin/env python3
"""
Export PC Migration Pack Script
Gera um arquivo comprimido (.zip) contendo todos os dados necessários para transferir o projeto para outro PC:
1. Banco de Dados SQLite (data/db/sqlite.db - com chaves de API e workspaces)
2. Arquivos baixados do PNCP (backend/storage/downloads/)
3. Skills e Agentes do projeto (.agents/)
4. Skills e Plugins do Antigravity/Gemini (~/.gemini/ config)
5. Variáveis de ambiente (.env)
"""

import os
import shutil
import tarfile
import zipfile
from datetime import datetime

def export_migration_pack():
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    export_dir = os.path.join(project_root, "migration_export")
    os.makedirs(export_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = os.path.join(export_dir, f"licitacoes_ia_migration_pack_{timestamp}.zip")
    
    print(f"📦 Criando pacote de migração para outro PC em:\n{zip_filename}\n")
    
    with zipfile.ZipFile(zip_filename, "w", zipfile.ZIP_DEFLATED) as zipf:
        # 1. Banco de Dados SQLite
        db_path = os.path.join(project_root, "data", "db", "sqlite.db")
        if os.path.exists(db_path):
            print("  [✓] Adicionando Banco de Dados SQLite (data/db/sqlite.db)...")
            zipf.write(db_path, "data/db/sqlite.db")
        else:
            print("  [!] Banco de dados sqlite.db não encontrado em data/db/")
            
        # 2. Arquivos baixados do PNCP
        downloads_dir = os.path.join(project_root, "backend", "storage", "downloads")
        if os.path.exists(downloads_dir):
            print("  [✓] Adicionando PDFs e anexos do PNCP (backend/storage/downloads)...")
            for root, _, files in os.walk(downloads_dir):
                for f in files:
                    full_path = os.path.join(root, f)
                    rel_path = os.path.relpath(full_path, project_root)
                    zipf.write(full_path, rel_path)
                    
        # 3. Diretorio de Skills do Projeto (.agents)
        agents_dir = os.path.join(project_root, ".agents")
        if os.path.exists(agents_dir):
            print("  [✓] Adicionando Skills e Agentes do Projeto (.agents)...")
            for root, _, files in os.walk(agents_dir):
                for f in files:
                    full_path = os.path.join(root, f)
                    rel_path = os.path.relpath(full_path, project_root)
                    zipf.write(full_path, rel_path)
                    
        # 4. Arquivo de Configuração .env (se existir)
        env_file = os.path.join(project_root, "backend", ".env")
        if os.path.exists(env_file):
            print("  [✓] Adicionando backend/.env...")
            zipf.write(env_file, "backend/.env")
            
        # 5. Skills e Plugins Globais Gemini (~/.gemini)
        user_home = os.path.expanduser("~")
        gemini_dir = os.path.join(user_home, ".gemini")
        if os.path.exists(gemini_dir):
            print("  [✓] Adicionando Plugins e Skills Globais Gemini (~/.gemini)...")
            for root, _, files in os.walk(gemini_dir):
                # Ignorar logs grandes ou cache temporário
                if any(ignored in root for ignored in ["/logs/", "/cache/", "/brain/"]):
                    continue
                for f in files:
                    full_path = os.path.join(root, f)
                    rel_path = os.path.join("gemini_global_config", os.path.relpath(full_path, gemini_dir))
                    zipf.write(full_path, rel_path)
                    
    file_size_mb = os.path.getsize(zip_filename) / (1024 * 1024)
    print(f"\n🎉 Pacote de migração gerado com sucesso! ({file_size_mb:.2f} MB)")
    print(f"📍 Caminho do arquivo: {zip_filename}")
    print("\nInstruções para o novo PC:")
    print(" 1. Copie o arquivo .zip para o novo PC.")
    print(" 2. Descompacte o conteúdo na raiz da pasta do projeto inteligencia_licitacoes_ia.")
    print(" 3. Se desejar restaurar as skills globais do Gemini no novo PC, mova a pasta 'gemini_global_config' para '~/.gemini'.")

if __name__ == "__main__":
    export_migration_pack()
