# Ponte MCP — Etapa 6

O Ultron pode usar servidores **MCP** (Model Context Protocol), como o
**Playwright MCP** da Microsoft e os servidores de referência de
`modelcontextprotocol/servers`. A ponte vem **desligada** e reaproveita o
cliente MCP que o projeto já tinha (`ultron/mcp`).

## Ligar

```powershell
.venv\Scripts\python.exe -m ultron.server.mcp_bridge --init    # cria ~/.openjarvis/ultron-mcp.json
# edite o arquivo: "enabled": true
.venv\Scripts\python.exe -m ultron.server.mcp_bridge --list    # testa: inicia e lista as ferramentas
```

Depois reinicie o Ultron. Os servidores sobem em segundo plano e as ferramentas
aparecem para o modelo como `mcp_<servidor>_<ferramenta>`, por exemplo
`mcp_playwright_browser_snapshot`.

## Segurança

Toda chamada passa pelo mesmo ponto das outras ferramentas: parada de
emergência, níveis de permissão, aprovação e registro. Os resultados são
marcados como **não confiáveis**, como uma página da web.

| Lista no config | Nível |
|---|---|
| `read` | READ |
| `safe` | SAFE (um clique em "Comprar", "Pagar", "Excluir"… sobe para CRITICAL pelo campo `element`) |
| `critical` | CRITICAL ("confirmo") |
| qualquer outra ferramenta | CONFIRM (pergunta antes) |

O `ultron-policy.json` do usuário continua valendo por cima disso: dá para
proibir uma ferramenta MCP com nível `4`.

Padrões do Playwright MCP: ler, capturar a tela e ver o console são READ.
Navegar, clicar, digitar e preencher são SAFE. `browser_evaluate`,
`browser_run_code` e `browser_file_upload` (rodar código e enviar arquivos do
PC) são CRITICAL. O Playwright MCP bloqueia `file:` por conta própria.

## Servidores no exemplo

| Servidor | Como roda | Padrão |
|---|---|---|
| `playwright` | `npx @playwright/mcp@0.0.88` com Edge, perfil próprio em `~/.openjarvis/playwright-mcp-profile` e saída em `~/.openjarvis/playwright-mcp-output` | ligado (quando a ponte está ligada) |
| `time` | `uvx mcp-server-time` | desligado |
| `fetch` | `uvx mcp-server-fetch` | desligado |

Os servidores `filesystem`, `memory` e `git` de referência **não** entram: o
Ultron já tem arquivos (Etapa 5), memória e as próprias ferramentas, e
duplicar só aumentaria a superfície de risco. Com `"only": [..]` num servidor,
apenas essas ferramentas são oferecidas.

Medido aqui: o Playwright MCP sobe em ~3 s (~8 s no primeiro `npx`) e oferece
25 ferramentas. Navegou numa página local e o snapshot encontrou os botões.

As versões são **fixas** no exemplo (`@playwright/mcp@0.0.88`,
`mcp-server-time@2026.12.25`, `mcp-server-fetch@2026.12.25`). Com `@latest`, cada
início baixaria e rodaria a versão mais nova sem revisão. Atualize de propósito.

## Correção no cliente MCP

O `StdioTransport` agora usa **UTF-8** (o MCP exige). No Windows, o padrão era
a página de código local e corrompia texto em português.
