#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import time
import socket
import ctypes
import signal
import threading
import subprocess
import sqlite3
from pathlib import Path

# Cores ANSI
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
RED = "\033[91m"
RESET = "\033[0m"
BOLD = "\033[1m"


def build_backend_environment(root_dir, environ=None):
    """Build the backend environment, with a zero-config local database.

    Production remains PostgreSQL-only: this fallback is scoped to the local
    orchestrator and never runs in the Railway container.
    """
    environment = dict(os.environ if environ is None else environ)
    if environment.get("DATABASE_URL"):
        return environment

    data_dir = Path(root_dir) / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    database_path = (data_dir / "local.db").resolve().as_posix()
    environment["DATABASE_URL"] = f"sqlite:///{database_path}"
    return environment


def _legacy_sqlite_revision(database_path):
    """Return the highest schema revision implied by an unversioned legacy DB."""
    if not database_path.exists():
        return None

    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        version = None
        if "alembic_version" in tables:
            version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        if "workspaces" not in tables:
            return None
        workspace_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(workspaces)")
        }
        chat_columns = set()
        if "workspace_chats" in tables:
            chat_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(workspace_chats)")
            }
        schema_complete = (
            "sdk_storage_path" in workspace_columns
            and "reasoning" in chat_columns
            and "workspace_conversation_leases" in tables
        )
        if version and schema_complete:
            return None
        # Stamp the baseline and let the idempotent project migrations repair
        # any columns/tables added by a previous create_all or partial startup.
        return "16deba2d2515"


def migrate_local_database(root_dir, environment, venv_python):
    """Bring a local SQLite database to Alembic head before starting Uvicorn."""
    database_url = environment.get("DATABASE_URL", "")
    if not database_url.startswith("sqlite:///"):
        return

    database_path = Path(database_url.removeprefix("sqlite:///"))
    if not database_path.is_absolute():
        database_path = (Path(root_dir) / database_path).resolve()
    backend_dir = Path(root_dir) / "backend"
    alembic_command = [venv_python, "-m", "alembic", "-c", "alembic.ini"]
    command_environment = {**os.environ, **environment}
    legacy_revision = _legacy_sqlite_revision(database_path)
    if legacy_revision:
        subprocess.run(
            [*alembic_command, "stamp", legacy_revision],
            cwd=backend_dir,
            env=command_environment,
            check=True,
        )
    subprocess.run(
        [*alembic_command, "upgrade", "head"],
        cwd=backend_dir,
        env=command_environment,
        check=True,
    )

def enable_ansi_support():
    """Habilita o suporte a cores ANSI no console do Windows se necessário."""
    if os.name == 'nt':
        try:
            kernel32 = ctypes.windll.kernel32
            # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            hOut = kernel32.GetStdHandle(-11) # STD_OUTPUT_HANDLE
            if hOut != -1:
                mode = ctypes.c_ulong()
                if kernel32.GetConsoleMode(hOut, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(hOut, mode.value | 0x0004)
            hErr = kernel32.GetStdHandle(-12) # STD_ERROR_HANDLE
            if hErr != -1:
                mode = ctypes.c_ulong()
                if kernel32.GetConsoleMode(hErr, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(hErr, mode.value | 0x0004)
        except Exception:
            pass

def log(prefix, message, color=CYAN):
    """Exibe logs formatados com o prefixo colorido."""
    print(f"{color}{BOLD}[{prefix}]{RESET} {message}")

def is_port_in_use(port):
    """Verifica se uma porta local está em uso."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', port)) == 0

def stream_output(process, prefix, color):
    """Lê a saída do subprocesso linha a linha e imprime com o prefixo correto."""
    try:
        for line in iter(process.stdout.readline, ''):
            if not line:
                break
            clean_line = line.rstrip()
            try:
                print(f"{color}[{prefix}]{RESET} {clean_line}")
            except UnicodeEncodeError:
                # Trata erros de codificação de caracteres especiais no console Windows
                encoding = sys.stdout.encoding or 'utf-8'
                safe_line = clean_line.encode(encoding, errors='replace').decode(encoding)
                print(f"{color}[{prefix}]{RESET} {safe_line}")
    except Exception as e:
        log("Erro", f"Falha ao ler stream de {prefix}: {e}", RED)
    finally:
        try:
            process.stdout.close()
        except Exception:
            pass

def kill_process_tree(pid):
    """Encerra uma árvore de processos no Windows de forma forçada e recursiva."""
    if os.name == 'nt':
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False
            )
        except Exception as e:
            log("Erro", f"Falha ao executar taskkill para o PID {pid}: {e}", RED)

def main():
    enable_ansi_support()
    log("Orchestrator", "Iniciando verificação de ambiente local...", CYAN)

    root_dir = os.path.dirname(os.path.abspath(__file__))
    backend_dir = os.path.join(root_dir, "backend")
    frontend_dir = os.path.join(root_dir, "frontend")

    # 1. Validação do Backend
    venv_python = os.path.join(backend_dir, "venv", "Scripts", "python.exe") if os.name == 'nt' else os.path.join(backend_dir, "venv", "bin", "python")
    if not os.path.exists(venv_python):
        log("Erro", f"Ambiente virtual do Python não encontrado em: {venv_python}", RED)
        log("Erro", "Por favor, configure o ambiente virtual executando os passos do README do backend.", RED)
        sys.exit(1)

    # 2. Validação do Frontend
    node_modules = os.path.join(frontend_dir, "node_modules")
    if not os.path.exists(node_modules):
        log("Erro", f"Pasta node_modules não encontrada em: {node_modules}", RED)
        log("Erro", "Por favor, acesse a pasta 'frontend' e execute 'npm install' antes de rodar o orchestrator.", RED)
        sys.exit(1)

    # 3. Validação de Portas
    backend_port = 8000
    frontend_port = 5173

    if is_port_in_use(backend_port):
        log("Erro", f"Porta do Backend ({backend_port}) já está em uso!", RED)
        log("Erro", "Certifique-se de fechar outros servidores FastAPI/uvicorn em execução.", RED)
        sys.exit(1)

    if is_port_in_use(frontend_port):
        log("Erro", f"Porta do Frontend ({frontend_port}) já está em uso!", RED)
        log("Erro", "Certifique-se de fechar outros servidores Vite em execução.", RED)
        sys.exit(1)

    log("Orchestrator", f"Portas {backend_port} e {frontend_port} livres. Iniciando serviços...", GREEN)

    processes = []
    threads = []

    backend_env = build_backend_environment(root_dir)
    if not os.environ.get("DATABASE_URL"):
        log(
            "Orchestrator",
            "DATABASE_URL não definido; usando data/local.db para desenvolvimento local.",
            YELLOW,
        )

    try:
        migrate_local_database(root_dir, backend_env, venv_python)
    except subprocess.CalledProcessError as exc:
        log("Erro", f"Falha ao atualizar o schema local: {exc}", RED)
        sys.exit(1)

    # 4. Iniciar Backend
    backend_cmd = [venv_python, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(backend_port), "--reload"]
    log("Orchestrator", f"Iniciando FastAPI Backend em http://127.0.0.1:{backend_port}...", GREEN)
    try:
        backend_proc = subprocess.Popen(
            backend_cmd,
            cwd=backend_dir,
            env=backend_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        processes.append(("Backend", backend_proc))
    except Exception as e:
        log("Erro", f"Falha ao iniciar o Backend: {e}", RED)
        sys.exit(1)

    # 5. Iniciar Frontend
    npm_command = "npm.cmd" if os.name == 'nt' else "npm"
    frontend_cmd = [
        npm_command,
        "run",
        "dev",
        "--",
        "--host",
        "127.0.0.1",
        "--port",
        str(frontend_port),
        "--strictPort",
    ]
    log("Orchestrator", f"Iniciando Vite Frontend em http://localhost:{frontend_port}...", GREEN)
    try:
        frontend_proc = subprocess.Popen(
            frontend_cmd,
            cwd=frontend_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        processes.append(("Frontend", frontend_proc))
    except Exception as e:
        log("Erro", f"Falha ao iniciar o Frontend: {e}", RED)
        # Limpa o backend iniciado antes de sair
        if os.name == 'nt':
            kill_process_tree(backend_proc.pid)
        else:
            backend_proc.terminate()
        sys.exit(1)

    # 6. Criar threads para ler a saída em tempo real
    t_backend = threading.Thread(
        target=stream_output, 
        args=(backend_proc, "Backend", GREEN),
        daemon=True
    )
    t_frontend = threading.Thread(
        target=stream_output, 
        args=(frontend_proc, "Frontend", YELLOW),
        daemon=True
    )

    t_backend.start()
    t_frontend.start()
    threads.extend([t_backend, t_frontend])

    log("Orchestrator", "Pressione Ctrl+C para encerrar ambos os servidores.", CYAN)

    # 7. Aguardar interrupção e monitorar processos
    try:
        while True:
            # Verifica se algum processo morreu inesperadamente
            for name, proc in processes:
                exit_code = proc.poll()
                if exit_code is not None:
                    log("Erro", f"O processo do {name} terminou inesperadamente com código de saída {exit_code}.", RED)
                    raise KeyboardInterrupt
            time.sleep(1)
    except KeyboardInterrupt:
        log("Orchestrator", "Interrupção detectada. Finalizando servidores...", CYAN)
    finally:
        # Cleanup robusto
        for name, proc in processes:
            if proc.poll() is None:
                log("Orchestrator", f"Encerrando {name} (PID {proc.pid})...", CYAN)
                if os.name == 'nt':
                    kill_process_tree(proc.pid)
                else:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        log("Orchestrator", "Todos os servidores locais foram finalizados com sucesso.", GREEN)

if __name__ == "__main__":
    main()
