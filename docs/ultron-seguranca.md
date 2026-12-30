# Ultron: níveis de permissão e parada de emergência

Este documento descreve a camada de segurança central do Ultron (Etapa 1 do plano
JARVIS/ULTRON). Ela fica **por cima** das verificações que cada módulo já fazia
(cliques arriscados, campos de senha, sites não nomeados), sem substituí-las.

## Níveis de permissão

Toda ferramenta chamada pelo modelo passa por `ultron_policy.classify()` antes de
rodar (em `ultron_brain._run_tool_raw`).

| Nível | Nome | Exemplos | O que acontece |
|---|---|---|---|
| 0 | READ | ler a tela, listar arquivos, clima, e-mail | executa |
| 1 | SAFE | abrir app, clicar em "OK", lembrete, volume | executa |
| 2 | CONFIRM | fechar app, mover arquivo, esquecer um fato, **qualquer ferramenta desconhecida** | pergunta; "sim", "pode", "yes" bastam |
| 3 | CRITICAL | clicar/pressionar algo com **pagar, comprar, Pix, transferir, investir, excluir, apagar, desinstalar, esvaziar lixeira** | pergunta; **só "confirmo" / "I confirm" executa** |
| 4 | FORBIDDEN | digitar `format c:`, `rm -rf`, `del /s`, `vssadmin delete`, desligar o Defender, `reg delete`, `bcdedit`... | recusado sempre |

Detalhes:

- O nível 3 é decidido pelo **rótulo do alvo** (o botão, o link, a tecla), não pelo
  texto digitado. Digitar "comprar pão" num bloco de notas não é crítico; clicar
  em "Comprar agora" é.
- **Exceção: texto que é um comando.** Digitar um comando que apaga, move, desliga,
  mata processos, mexe em usuários/serviços/registro ou baixa e executa código
  (`del`, `Remove-Item`, `rm`, `shutdown`, `taskkill`, `iwr … | iex`, `curl … | sh`,
  `Start-Process … -Verb RunAs`…) é nível 3, onde quer que seja digitado. Só conta
  quando o comando está no começo da linha (ou depois de `;`, `|`, `&`), então um
  texto comum como "Delete the duplicates later" não é afetado.
- **Terminais:** qualquer texto digitado numa janela de terminal (cmd, PowerShell,
  Windows Terminal, WSL…) é lido de volta exatamente e espera um "sim", porque ali
  ele roda como comando.
- **Teclas:** cada combinação é normalizada antes de ser avaliada (`shift+del`,
  `Del + Shift` e `shift+delete` são a mesma coisa), então um atalho perigoso não
  escapa com outra grafia. Qualquer forma de "delete" é nível 3.
- **Cliques aprovados:** depois do "sim", o Ultron localiza o alvo de novo e só
  clica se ele ainda estiver lá (mesmo rótulo; um ícone sem nome, no mesmo lugar).
  Se a janela mudou, ele avisa e não clica.
- No nível 3, um "sim" simples recebe a resposta "esta ação é crítica, diga
  'confirmo'", e a ação continua esperando.
- Ferramentas que já pedem confirmação com texto próprio (`close_app`, `power`,
  `move_file`, `clean_temp_files`, `set_startup_app`) continuam usando a pergunta
  delas. As outras são seguradas pela política **antes** de o módulo rodar. Depois
  do seu "sim", a ação é executada uma única vez, sem uma segunda pergunta.
- Toda aprovação, recusa e bloqueio fica no log de ações (`~/.openjarvis/ultron.db`,
  tabela `actions`, também em `GET /v1/ultron/actions`). Aprovações críticas
  aparecem como `approved-critical:<ação>`.

### Personalizar

Crie `~/.openjarvis/ultron-policy.json` (é recarregado automaticamente quando muda):

```json
{
  "levels": { "open_website": 2, "lock_pc": 4 },
  "critical_words": ["leil[aã]o", "dar lance"],
  "forbidden_patterns": ["\\bregedit\\b"]
}
```

- `levels`: nível (0 a 4) por nome de ferramenta.
- `critical_words`: expressões regulares extras que tornam um clique crítico.
- `forbidden_patterns`: expressões regulares extras que nunca podem ser digitadas.

## Parada de emergência

Interrompe **tudo** em todos os processos do Ultron (app da bandeja e servidor):
corta a fala, descarta aprovações pendentes, encerra o plano antes do próximo
passo e faz cada tecla, clique ou caractere digitado em andamento falhar na hora.

| Como acionar | Detalhe |
|---|---|
| **Ctrl+Alt+End** | Funciona em qualquer janela. Troque com `ULTRON_PANIC_KEYS`, ex.: `ctrl+shift+f12` |
| **Mouse no canto superior esquerdo** | Segurar ~0,6 s na tela principal. Desligue com `ULTRON_CORNER_STOP=0` |
| **Voz / chat** | "para tudo", "parar tudo", "emergência", "aborta tudo", "stop everything", "emergency stop" |
| **Bandeja / widget** | Item "EMERGENCY STOP"; o orbe fica **amarelo** enquanto a parada está ativa |
| **API** | `POST /v1/ultron/emergency` com `{"action": "stop"}` |

A parada **fica travada**: nada volta a funcionar sozinho. Para liberar, diga ou
digite "retomar" / "resume", use "Resume actions" na bandeja ou
`POST /v1/ultron/emergency {"action": "resume"}`. O estado atual pode ser
consultado em `GET /v1/ultron/emergency`.

Um "stop" ou "para" simples continua apenas calando a fala, como antes.

> Com o Ultron em português (veja `ultron-portugues.md`), "para tudo" e
> "retomar" funcionam também por voz. Em inglês, use "stop everything" e "resume".

### Como funciona

- `src/ultron/server/ultron_emergency.py`: chave global com um `threading.Event`
  por processo e um arquivo-sinal `~/.openjarvis/EMERGENCY_STOP` compartilhado.
- Cada processo roda um observador leve (`GetAsyncKeyState` e `GetCursorPos` a
  cada 40 ms, sem dependência nova). Ele também percebe quando o outro processo
  puxa ou libera a chave.
- `desktop_control` verifica a chave antes de cada tecla, clique e caractere
  digitado.

## Arquivos

- `src/ultron/server/ultron_policy.py`: níveis e regras
- `src/ultron/server/ultron_emergency.py`: parada de emergência
- `src/ultron/server/ultron_brain.py`: integração (bloqueio, aprovação, rotas HTTP)
- `src/ultron/ultron_desktop.py`: voz, bandeja e orbe
- Testes: `tests/server/test_ultron_policy.py`, `test_ultron_emergency.py`,
  `test_ultron_policy_flow.py`
