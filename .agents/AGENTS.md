# Inteligência de Licitações IA - Agent Rules

## Workstation Environment & Tooling Rules
This workstation does not have `graphify`, `pipx`, or `uv` globally installed or registered in the environment PATH variables.
* **Command Routing**: Always execute `graphify` actions using the backend virtual environment executable:
  `backend\venv\Scripts\graphify.exe <command>` (or running `python -m graphify <command>`).
* **Dependency Management**: Use the local environment pip to install dependencies:
  `backend\venv\Scripts\pip.exe install <package>`.

## Scratch Script Isolation & Path Resolution
Scripts created in the agent's app data brain directory (e.g. under `C:\Users\gustavomoreira\.gemini\antigravity\brain\...\scratch\`) execute outside the main workspace context and will fail to resolve imports.
* **Imports Setup**: Always prefix any scratch script with an absolute path insertion for the backend workspace before importing project code:
  ```python
  import sys
  sys.path.insert(0, r"c:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia\backend")
  ```
