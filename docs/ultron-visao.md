# Visão do Ultron — Etapa 4

O Ultron enxerga a tela **localmente**: a captura (a imagem) nunca sai do PC, e
a escolha de ícones e a verificação de passos usam só modelos locais.

**Atenção:** o **texto** que `screen_read` lê (e os títulos de janela de
`window_list`) é entregue ao modelo que está conduzindo a conversa, normalmente o
da nuvem (OmniRoute). Senhas, códigos e cartões são mascarados antes, mas o resto
do texto visível (e-mails, mensagens abertas) vai junto. Para uma pergunta privada
sobre a tela, use o antigo `read_screen`, que responde só com o modelo local.

## Camadas (da mais exata para a mais cara)

| Camada | O que faz | Tempo medido aqui |
|---|---|---|
| UI Automation (`desktop_control`) | nomes e posições reais dos controles | instantâneo |
| OCR do Windows (`vision/ocr.py`) | lê o texto desenhado na tela (pt-BR) | ~0,8 s em 2 monitores |
| Detector de ícones do OmniParser v2 (`vision/icons.py`) | caixas em ícones e botões sem nome | ~0,5 s (CPU, ONNX) |
| Modelo de visão local (Ollama `qwen3.5:2b`) | escolhe qual caixa numerada é o alvo | alguns segundos |

`vision/diff.py` compara a tela antes e depois de cada clique e diz se ela
reagiu. É a base da verificação de cada passo (Etapa 7).

A captura (`vision/capture.py`) usa pixels físicos e cobre todos os monitores,
inclusive o que fica à esquerda (coordenadas negativas). Assim o clique cai
exatamente onde o OCR leu.

## Ferramentas novas do Ultron

- `screen_read`: lê o texto de uma janela (ou `screen` = todas as telas). Nível READ.
- `screen_find`: diz onde está um botão, texto ou ícone. Nível READ.
- `screen_click`: encontra, clica com o mouse real e confere se a tela mudou.
  Nível SAFE. Rótulos de risco (excluir, comprar, pagar, enviar, esvaziar
  lixeira, instalar e outros, em pt e en) **pedem "sim"** antes. Palavras de
  dinheiro ou exclusão sobem para CRITICAL na política central e exigem "confirmo".

A lista de palavras de risco do `desktop_control` e do `browser_control` ganhou
os termos em português (Pix, finalizar compra, excluir permanentemente etc.).

## Instalação (já feita neste PC)

```powershell
uv pip install --python .venv\Scripts\python.exe "openjarvis[vision]"
.venv\Scripts\python.exe -m ultron.vision.icons --prepare
```

O OCR usa os pacotes `winrt-*` (< 1 MB) e o idioma de OCR que o Windows já
tem. Os pesos do OmniParser são **AGPL-3.0**: não vêm com o Ultron. O
`--prepare` baixa os pesos e os converte uma vez para ONNX (76 MB em
`~/.openjarvis/omniparser`). Depois disso, só o `onnxruntime`, que já era
dependência, é necessário. Sem os pesos, a camada de ícones apenas não é usada.

## Por que não pywinauto / pyautogui

O Ultron já usa `uiautomation` (a mesma API UIA do pywinauto) e `SendInput`
(o que o pyautogui chama por baixo). A proteção de canto do pyautogui foi
reimplementada na Etapa 1: o cursor no canto superior esquerdo ativa a parada
de emergência.
