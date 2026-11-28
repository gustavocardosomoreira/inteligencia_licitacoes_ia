# LocalRuntime — validação focal com backend e PostgreSQL reais

Data: 2026-11-28. Oportunidade 1 exclusivamente. Branch codex/maestro-local-runtime-substitution, HEAD 8f3a87ab9fca3603a5e991165759e197f58b6c5f, patch experimental não commitado preservado.

## Veredito

Integração parcialmente validada: composer, referências, envio, identidade e recuperação de mensagens de usuário funcionaram contra API/DB reais. Aceite da substituição ainda inconclusivo: os dois providers locais rejeitaram autenticação, nenhum turno produziu resposta assistente persistida. Não há evidência discriminante de regressão do LocalRuntime nesta execução. Não se trata de aprovação da migração.

## Ambiente e método

- PostgreSQL 16 novo em Docker, imagem postgres:16-alpine, container maestro-real-sol62-20261128, porta 18765 exclusivamente loopback, DB maestro_validation. Migração python -m alembic upgrade head concluída até f181b2c3d4e5.
- Backend real Python 3.14 / uvicorn main:app --host 127.0.0.1 --port 18766; google-antigravity 0.1.23; AGY_STORAGE_DIR absoluto dentro do diretório de evidências. GET /health: status ok, database ready, agy_storage ready. Sem E2E_TEST_MODE.
- Frontend real Vite na porta 18767 (npm run dev -- --host 127.0.0.1 --port 18767 --strictPort), VITE_API_URL apontando à API local. Chromium Playwright, sem interceptar fetch/HTTP/SSE, sem doubles. A abertura do workspace usa a ação loadWorkspace real do store; seleção de conversa, referências e envio usam controles visíveis.
- Inserção SQL exclusivamente no DB descartável de workspace sintético pronto e dois candidatos sintéticos (1 Elevador, 2 Plataforma), para evitar descoberta PNCP. Conversas criadas pela API. Nenhuma alteração no histórico do elevador existente. Configuração de providers limitada ao DB/processo próprios; somente um provider habilitado por rodada, sem fallback configurado, timeout 25s, retries/max_retries 0. A recuperação AGY ainda provocou chamadas adicionais (oito tentativas registradas ao todo; quatro por provider).
- Credenciais existentes herdadas sem imprimir ou persistir valores: MIMO_API_KEY mapeada para XIAOMI_MIMO_API_KEY no processo; DEEPSEEK_API_KEY herdada pelo LiteLLM. Não consultado DB do usuário, Railway ou outros ambientes. Não solicitado uso de ferramentas externas ao agente nos prompts.

## Checks

| Check | Resultado | Evidência |
|---|---|---|
| Inicialização e migração reais | PASS | migrations.log, health HTTP 200 |
| Composer A com referência e B com duas referências/instrução distinta | PASS | requests.json e deep-requests.json; candidate_ids [1] e [1,2], conversation_id correto, texto preservado |
| SSE real | PARCIAL | quatro POST /chat/stream HTTP 200, SDK criou duas trajetórias reais em disco; todos os turnos falharam, nenhum delta textual de sucesso comprovado |
| NORMAL B durante A, admissão e drenagem | NÃO VERIFICADO | não houve POST /queue; B foi enviado diretamente após readiness de falha de A em ambas as rodadas. A terminou ~100ms antes de B iniciar no MiMo e ~89ms antes no DeepSeek (final-db-state.txt). Não inferir regressão de fila. |
| Turnos distintos, readiness após falha | PASS (erro) | quatro IDs distintos; outcome_status failed e execution_ready_at preenchido para todos |
| Persistência real do usuário, identidade, duplicatas | PASS | API /conversations/{id}/chat e SQL workspace_chats concordam: duas mensagens user em cada conversa testada, zero assistant, conversa secundária vazia; sdk_conversation_id distinto |
| Troca de conversa e reload do histórico de usuário | PASS | node reload.mjs exit 0; REAL e DEEP aparecem uma vez cada e somente na conversa correta; conversa secundária vazia; reload recupera A/B reais; reload-history.png |
| Resposta assistente concluída e persistida | FALHOU (provider) | normal.mjs exit 1 aguardando admissão; deep-normal.mjs exit 1 aguardando resposta final; nenhuma resposta no SQL/API |
| CANCEL A com B pendente, B pausada e C liberando B antes de C | NÃO EXECUTADO | ausência de provider funcional e execução curta controlável; não simulada |
| Comparação X3 | CONTEXTO ANTERIOR | queue-and-baseline demonstra perda de parcial em troca de workspace também na base X3; não reatribuída à biblioteca. Nenhuma comparação X3 nova nesta rodada. |

## Impedimentos concretos

MiMo xiaomi_mimo/mimo-v2.5: quatro chamadas falharam, HTTP 401 observado no registro llm_call_logs. Também observado erro AGY de recuperação: ValueError: chat() requires a non-empty message string. Got: None (maestro_agent.py:1942), após falha do provider. Não isolado como defeito independente nem atribuído ao frontend.

Alternativa deepseek/deepseek-chat, habilitada exclusivamente no DB descartável: quatro chamadas falharam; LiteLLM BadRequestError / DeepseekException, authentication_error, Authentication Fails, API key invalid (identificador parcial omitido). Consulta adicional somente GET http://127.0.0.1:11434/api/tags com timeout 2s: HttpClient.Timeout; nenhum Ollama utilizável comprovado. Nenhum outro provider com credencial de ambiente conhecida foi identificado. Não houve chamada bem-sucedida, nem prova de streaming de resposta assistente.

A primeira automação aguardou POST /queue por 10s, expirou (normal.mjs:42); a segunda registrou endpoint real em vez de supor fila e aguardou resposta final por 85s, expirou (deep-normal.mjs:46). São falhas de pré-condição do cenário, não testes positivos da fila.

## Evidências e encerramento

Diretório .scratch/maestro-agentic-migration/runs/real-backend-sol62: normal.mjs, deep-normal.mjs, reload.mjs e logs, requests, históricos e filas JSON, final-db-state.txt, db-counts.txt, screenshots, migrações e armazenamento AGY. Logs backend redigidos para remover valores de credenciais e fragmento de chave reportado pelo provider. O DB foi descartado após exportar evidências por API e SQL.

Comandos de teste: node normal.mjs (1), node deep-normal.mjs (1), node reload.mjs (0), docker exec ... psql (contagens/turnos), git diff --check (0). Encerrados PIDs próprios 7044 (uvicorn) e 17108 (Vite), container próprio docker stop maestro-real-sol62-20261128 com --rm. Portas 18765/18766/18767 sem listeners após encerramento; n8n preexistente preservado. Nenhum upgrade, alteração de produto, commit, merge, push ou deploy. Novos arquivos exclusivamente no diretório de evidências, checkpoint e este relatório. Os checks anteriores com fixtures permanecem evidência distinta.

Próximo passo indispensável para concluir a oportunidade: repetir apenas os cenários A/B normal e CANCEL/B/C com provider local válido e confirmar respostas assistente via API/DB e reload. Não abrir novo escopo nem corrigir produto com base nessas falhas de autenticação.
