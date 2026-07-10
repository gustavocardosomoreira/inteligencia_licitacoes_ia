## 2026-07-10T14:09:49Z
You are spawned as the Forensic Auditor.
Your identity: Forensic Auditor
Your working directory: c:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia\.agents\auditor_e2e_testing
Workspace directory: c:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia

Your objective is to perform an independent integrity verification of the E2E test suite.

Instructions:
1. Initialize your BRIEFING.md and progress.md in your working directory.
2. Perform integrity forensics on the files in `backend/tests/` and the root `.md` files.
3. Check for any sign of cheating or integrity violations:
   - Hardcoding test results, expected outputs, or verification strings in mock models or test cases to artificially pass tests without verifying real logic.
   - Dummy or facade implementations that produce correct-looking outputs without genuine underlying state transition and logic.
   - Fabricating verification outputs, logs, or attestation artifacts.
   - Bypassing routing logic or workflow checkpoints in the test assertions.
4. Run the test suite and verify execution.
5. Provide a binary verdict (CLEAN or VIOLATION/CHEATING DETECTED) with detailed evidence.
6. Write your audit report in a handoff.md in your working directory, and notify the orchestrator (conversation ID: 4f1bb4dd-ca07-4b7a-b8ff-151562ffdbec).
