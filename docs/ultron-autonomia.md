# Ultron — autonomia controlada do Windows 11 (visão geral)

O que foi acrescentado ao Ultron, etapa por etapa. Nenhuma habilidade antiga
foi removida. Cada etapa tem a própria página.

| Etapa | O que faz | Página |
|---|---|---|
| 1. Segurança | níveis de permissão, "confirmo" para dinheiro e exclusões, comandos destrutivos bloqueados, parada de emergência, registro | [ultron-seguranca.md](ultron-seguranca.md) |
| 2. Português | fala e entende pt-BR (voz Antonio, Whisper em pt, comandos instantâneos em pt) | [ultron-portugues.md](ultron-portugues.md) |
| 3. Voz offline | Piper `pt_BR-cadu` entre a voz Edge e a SAPI | [ultron-portugues.md](ultron-portugues.md#voz-offline-piper--etapa-3) |
| 4. Visão | captura, OCR do Windows, detector de ícones do OmniParser, detecção de mudança, `screen_click` | [ultron-visao.md](ultron-visao.md) |
| 5. Janelas, mouse e arquivos | organizar janelas, rolar, arrastar, gerenciar arquivos (exclusão só para a Lixeira) | [ultron-janelas-arquivos.md](ultron-janelas-arquivos.md) |
| 6. MCP | ponte opcional para Playwright MCP e outros servidores MCP | [ultron-mcp.md](ultron-mcp.md) |
| 7. Tarefas | planejar → agir → verificar, nova tentativa e replanejamento, procedimentos aprendidos | [ultron-tarefas.md](ultron-tarefas.md) |

## Como um pedido passa pelo Ultron

```
voz / chat / Telegram
   │  "para tudo" → parada de emergência (também Ctrl+Alt+End ou mouse no canto)
   ▼
comando instantâneo (hora, volume, abrir app…)  → responde em ~0,1 s
   │
várias ações ou procedimento aprendido?  → executor de tarefas (planeja, age, verifica)
   │
laço normal de ferramentas do modelo
   ▼
_run_tool  ← todas as ferramentas passam por aqui
   ├─ emergência ativa?           → nada roda
   ├─ PROIBIDO (format, rm -rf…)  → bloqueado
   ├─ CRÍTICO (pagar, excluir…)   → espera "confirmo"
   ├─ CONFIRMAR                   → espera "sim"
   └─ executa → resultado mascarado (senhas, códigos) → registro de ações
```

## Repositórios avaliados

| Repositório | Decisão | Motivo |
|---|---|---|
| microsoft/OmniParser | **usado** (só o detector de ícones, via ONNX) | encontra ícones sem nome. Os pesos são AGPL, então são baixados à parte. O legendador Florence-2 não cabe junto do modelo de visão em 4 GB de VRAM |
| microsoft/playwright-mcp | **usado** (opcional, pela ponte MCP) | navegação por snapshot de acessibilidade. Perfil e pasta de saída próprios |
| modelcontextprotocol/servers | **ponte genérica**; `time` e `fetch` no exemplo | `filesystem`, `memory` e `git` duplicariam o que o Ultron já tem |
| OHF-Voice/piper1-gpl | **usado** (extra opcional, GPL-3) | voz neural offline rápida no CPU |
| openai/whisper | não adicionado | o `faster-whisper` (mesmo modelo, mais rápido) já está no projeto |
| pywinauto | não adicionado | o `uiautomation` já usa a mesma API UIA |
| pyautogui | não adicionado | o `SendInput` já é usado; a proteção de canto foi reimplementada como parada de emergência |

## Hardware medido (i5-9300H, GTX 1650 4 GB, 16 GB)

| Peça | Tempo |
|---|---|
| Comando instantâneo em pt | 1,6–1,9 s do áudio até a ação |
| Piper (6 s de fala) | ~0,5 s |
| Captura de 2 monitores | ~0,2 s |
| OCR do Windows (2 monitores) | ~0,8 s |
| Detector de ícones (CPU) | ~0,5 s |
| Verificação de passo (juiz local) | ~4 s (ou ~20 s com `qwen3:4b`) |
| Playwright MCP iniciar | ~3 s |

## Ainda não testado de ponta a ponta

- Tarefas em várias etapas com o **modelo na nuvem**: o OmniRoute estava
  desligado durante os testes. Com ele fora, a tarefa parou e explicou o
  motivo, como deveria. Vale testar com o OmniRoute rodando.
- Microfone real e o HUD (`frontend`) depois das mudanças em pt-BR.
- Reinicie o Ultron para carregar tudo.
