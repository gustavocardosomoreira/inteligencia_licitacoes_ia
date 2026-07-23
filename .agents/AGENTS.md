# Inteligência de Licitações IA - Agent Rules

## Workstation Environment & Tooling Rules
This workstation has both local and global Python environments. To execute Python packages (such as `pytest`, `pip`, etc.):
* **Command Execution**: Always use the virtual environment's python interpreter directly:

  `backend\venv\Scripts\python.exe -m <package_name> <args>`

## Feature Development & Testing Rules
* **Test Coverage Expansion**: When implementing any new feature, always evaluate and verify if unit/integration test coverage needs to be expanded to cover the new functionality and edge cases.

