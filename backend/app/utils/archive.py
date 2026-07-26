import io
import zipfile
import py7zr
import rarfile
import unicodedata
import os
from typing import List, Dict, Any

def extrair_arquivos_recursivo(nome_arquivo: str, bytes_arquivo: bytes, depth: int = 0) -> List[Dict[str, Any]]:
    """
    Descompacta arquivos ZIP, 7Z e RAR recursivamente em memória.
    Retorna uma lista de dicionários contendo os metadados e os bytes dos arquivos extraídos.
    """
    arquivos_extraidos = []
    
    # Prevenção contra zip bombs ou loops infinitos
    if depth > 3:
        return arquivos_extraidos

    ext = nome_arquivo.split('.')[-1].lower()

    try:
        # 1. ZIP
        if ext == 'zip' and zipfile.is_zipfile(io.BytesIO(bytes_arquivo)):
            with zipfile.ZipFile(io.BytesIO(bytes_arquivo)) as z:
                for z_info in z.infolist():
                    if z_info.is_dir(): continue
                    # Correção de encoding comum em ZIPs no Windows
                    try: 
                        inner_name = z_info.filename.encode('cp437').decode('cp850')
                    except: 
                        inner_name = z_info.filename
                    
                    flat_name = inner_name.replace('/', '_').replace('\\', '_')
                    arquivos_extraidos.extend(extrair_arquivos_recursivo(flat_name, z.read(z_info.filename), depth + 1))
        
        # 2. 7Z
        elif ext == '7z' and py7zr.is_7zfile(io.BytesIO(bytes_arquivo)):
            with py7zr.SevenZipFile(io.BytesIO(bytes_arquivo), 'r') as z:
                for fname, bio in z.readall().items():
                    if bio:
                        flat_name = fname.replace('/', '_')
                        arquivos_extraidos.extend(extrair_arquivos_recursivo(flat_name, bio.read(), depth + 1))

        # 3. RAR
        elif ext == 'rar' and rarfile.is_rarfile(io.BytesIO(bytes_arquivo)):
            with rarfile.RarFile(io.BytesIO(bytes_arquivo)) as z:
                for z_info in z.infolist():
                    if z_info.is_dir(): continue
                    flat_name = z_info.filename.replace('/', '_')
                    arquivos_extraidos.extend(extrair_arquivos_recursivo(flat_name, z.read(z_info), depth + 1))
        
        # 4. Arquivo Padrão (Fundo da recursão)
        else:
            # Normaliza o nome do arquivo para ASCII, removendo acentos para a Regex não falhar
            clean_name = unicodedata.normalize('NFD', nome_arquivo).encode('ascii', 'ignore').decode('utf-8')
            arquivos_extraidos.append({
                "nome_limpo": clean_name,
                "nome_original": nome_arquivo,
                "bytes": bytes_arquivo
            })

    except Exception as e:
        print(f"Erro ao extrair {nome_arquivo}: {e}")
        # Se falhar a extração, mantém o original caso seja útil
        arquivos_extraidos.append({
            "nome_limpo": unicodedata.normalize('NFD', nome_arquivo).encode('ascii', 'ignore').decode('utf-8'),
            "nome_original": nome_arquivo,
            "bytes": bytes_arquivo
        })

    return arquivos_extraidos


def descompactar_e_salvar_disco(caminho_arquivo: str) -> List[str]:
    """
    Recebe o caminho de um arquivo local. Se for um arquivo compactado (ZIP, 7Z, RAR),
    descompacta todos os seus arquivos internos recursivamente, salva no mesmo diretório
    e retorna a lista de caminhos dos arquivos descompactados suportados (.pdf, .txt, .md, .docx, .doc).
    Se não for compactado, retorna o próprio caminho se for formato suportado.
    """
    ext = caminho_arquivo.split('.')[-1].lower()
    if ext not in ('zip', '7z', 'rar'):
        if ext in ('pdf', 'txt', 'md', 'docx', 'doc'):
            return [caminho_arquivo]
        return []

    try:
        with open(caminho_arquivo, "rb") as f:
            content = f.read()

        extracted = extrair_arquivos_recursivo(os.path.basename(caminho_arquivo), content)
        out_dir = caminho_arquivo + "_unpacked"
        os.makedirs(out_dir, exist_ok=True)

        valid_paths = []
        for item in extracted:
            fn = item["nome_limpo"]
            inner_ext = fn.split('.')[-1].lower()
            if inner_ext in ('pdf', 'txt', 'md', 'docx', 'doc'):
                dest_path = os.path.join(out_dir, fn)
                with open(dest_path, "wb") as out_f:
                    out_f.write(item["bytes"])
                valid_paths.append(dest_path)

        return valid_paths
    except Exception as e:
        print(f"Erro ao descompactar arquivo de disco {caminho_arquivo}: {e}")
        return []

