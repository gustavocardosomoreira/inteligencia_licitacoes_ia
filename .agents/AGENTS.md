# Inteligência de Licitações IA - Agent Rules

## Workstation Environment & Tooling Rules
This workstation does not have `graphify`, `pipx`, or `uv` globally installed or registered in the environment PATH variables.
* **Command Routing**: Execute `graphify` using a conditional check that runs globally if available, or falls back to the virtual environment path to avoid duplicate or failing calls:
  `if (Get-Command graphify -ErrorAction SilentlyContinue) { graphify <args> } else { backend\venv\Scripts\graphify.exe <args> }`
* **Dependency Management**: Install dependencies using a similar conditional fallback:
  `if (Get-Command pip -ErrorAction SilentlyContinue) { pip install <package> } else { backend\venv\Scripts\pip.exe install <package> }`

## Scratch Script Isolation & Path Resolution
Scripts created in the agent's app data brain directory (e.g. under `C:\Users\gustavomoreira\.gemini\antigravity\brain\...\scratch\`) execute outside the main workspace context and will fail to resolve imports.
* **Imports Setup**: Always prefix any scratch script with an absolute path insertion for the backend workspace before importing project code:
  ```python
  import sys
  sys.path.insert(0, r"c:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia\backend")
  ```
