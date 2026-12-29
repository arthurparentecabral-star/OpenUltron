# Janelas, mouse e arquivos — Etapa 5

## Janelas e mouse (`server/window_control.py`)

| Ferramenta | Nível | O que faz |
|---|---|---|
| `window_list` | READ | janelas abertas (título, app, estado), a ativa primeiro |
| `window_action` | SAFE | `focus`, `minimize`, `maximize`, `restore`, `snap_left`, `snap_right`, `minimize_all`; `close` **pergunta antes** |
| `mouse_scroll` | SAFE | roda real do mouse sobre a janela (cima/baixo/esquerda/direita) |
| `mouse_drag` | SAFE | arrasta um item até outro, achando os dois pelo nome/texto (UIA → OCR → ícones); soltar na **Lixeira** ou em alvo de risco pergunta antes |

As janelas são arrumadas com chamadas Win32 diretas (meia tela pela área de
trabalho do monitor da janela), então funciona em qualquer app e na hora.
"Fechar" envia `WM_CLOSE`, o mesmo que o X: o app ainda pode perguntar se quer
salvar. Cada movimento do mouse respeita a parada de emergência; um arrasto
interrompido solta o botão.

## Arquivos (`server/files_control.py`)

Só dentro de Área de Trabalho, Documentos, Downloads, Imagens, Vídeos e
Músicas (e as cópias do OneDrive). Os itens são escolhidos pelo **número** da
última listagem (`files_list` ou `find_files`), então o modelo nunca monta
caminhos. `..`, outros discos e arquivos de segredo (senhas, chaves, `.env`)
ficam de fora. O caminho é conferido de novo na hora de agir.

| Ferramenta | Nível | Regra |
|---|---|---|
| `files_list` | READ | numera os itens (pastas primeiro, mais novos antes) |
| `files_create_folder` | SAFE | nomes inválidos do Windows recusados |
| `files_copy` | SAFE | **nunca sobrescreve** |
| `files_rename` | CONFIRM | pede "sim"; mantém a extensão; não transforma arquivo em programa (`.exe`, `.bat`…) |
| `files_delete` | **CRITICAL** | pede "**confirmo**"; vai **só para a Lixeira** (dá para restaurar). O Ultron não tem exclusão permanente |

A exclusão usa `SHFileOperationW` com `FOF_ALLOWUNDO`. Se o Windows só puder
apagar para sempre (disco sem Lixeira), ele mesmo mostra o aviso
(`FOF_WANTNUKEWARNING`).

## Perguntas críticas com texto do módulo

Ferramentas que sempre perguntam antes (`MODULE_CONFIRMS`) agora mantêm a
pergunta precisa do módulo, mesmo quando a ação é crítica. Nesse caso a frase
ganha "É uma ação crítica: diga “confirmo”", e um "sim" simples não basta.

Teste opcional que usa a Lixeira de verdade:

```powershell
$env:ULTRON_REAL_RECYCLE_TEST = "1"; uv run --no-sync --with pytest python -m pytest tests/server/test_ultron_files_windows.py -k recycle
```
