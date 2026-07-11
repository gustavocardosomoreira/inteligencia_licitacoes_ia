# Inteligência de Licitações IA - Agent Rules

## Workstation Environment & Tooling Rules
This workstation has both local and global Python environments. To execute any Python package (such as `graphify`, `pytest`, `pip`, etc.) in a way that resolves local virtual environment packages first, and falls back to global ones:
* **Command Execution**: Run package modules using a conditional import check:
  `if (backend\venv\Scripts\python.exe -c "import <package_name>" 2>$null) { backend\venv\Scripts\python.exe -m <package_name> <args> } else { python -m <package_name> <args> }`
