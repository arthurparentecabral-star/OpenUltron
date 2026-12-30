# Ultron em português (pt-BR)

Etapa 2 do plano JARVIS/ULTRON: o Ultron ouve, entende e responde em português
do Brasil, sem perder o modo em inglês.

## Como o idioma é escolhido

1. `ULTRON_LANG` (`pt`, `pt-BR` ou `en`), se estiver definido (por exemplo em
   `~/.openjarvis/cloud-keys.env`).
2. Senão, o idioma de exibição do Windows: um Windows em português liga o
   Ultron em português automaticamente.

O HUD (`/ultron`) segue o idioma do navegador e tem a opção **Português (Brasil)**
em *Language you speak*.

## O que muda em português

| Parte | Português |
|---|---|
| Wake word | "Ultron", "Ô Ultron", "Oi Ultron"; aceita como o Whisper escreve: *Outron*, *Ultram*, *Ultrão*, *Últron*… |
| Reconhecimento (app da bandeja) | Whisper multilíngue: `tiny` para a wake word e `base` para o comando |
| Respostas | O modelo responde em pt-BR e chama você de "senhor" |
| Voz | Edge `pt-BR-AntonioNeural` (grave, masculina) + o efeito metálico do Ultron |
| Comandos instantâneos (sem modelo, ~0,1 s) | "que horas são", "que dia é hoje", "coloca o volume em 40%", "aumenta/abaixa o volume", "muta o som", "pausa a música", "próxima/música anterior", "ajusta o brilho para 30", "bloqueia o computador", "o que tem na minha tela", "abre a calculadora / o bloco de notas / o explorador de arquivos" |
| Dados ao vivo | "previsão do tempo para amanhã em São Paulo" busca o clima; "cotação do dólar", "quem ganhou o jogo", "últimas notícias" fazem busca na web |
| Parar | "para", "pare", "chega", "silêncio" calam a fala; "**para tudo**" aciona a parada de emergência; "**retomar**" libera |
| Confirmações | "sim", "pode", "claro", "manda" / "não", "cancela", "deixa pra lá"; ações críticas exigem "**confirmo**" |
| Ruído | Frases que o Whisper inventa no silêncio ("Obrigado.", "Legendas pela comunidade Amara.org") são ignoradas |

## Desempenho medido (i5-9300H, CPU, int8)

| Modelo Whisper | Tempo por frase | Resultado em português |
|---|---|---|
| tiny | ~0,6 s | bom para detectar "Ultron", fraco para frases |
| **base** (padrão) | **~1,0 s** | acertou todos os comandos de teste |
| small | ~3,2 s | perfeito, mas lento para conversa |

Para mais precisão, use `ULTRON_DESKTOP_STT=small` (cerca de 3× mais lento). No
teste ponta a ponta (voz → wake word → transcrição → comando), cada comando levou
de 1,6 a 1,9 s.

A dica de vocabulário do Whisper (`_STT_HINTS_PT` em `ultron_desktop.py`) usa
**frases de comando**, não palavras soltas. Com a lista de palavras, "que horas
são" virava "que oração"; com as frases, acerta. Se ele errar algo seu com
frequência, acrescente a frase ali.

## Variáveis

| Variável | Padrão | Para quê |
|---|---|---|
| `ULTRON_LANG` | idioma do Windows | `pt` ou `en` |
| `ULTRON_DESKTOP_STT` | `base` (pt) / `base.en` (en) | modelo Whisper do comando |
| `ULTRON_VOICE` | Antonio (pt) / Christopher (en) | qualquer voz Edge |
| `ULTRON_PITCH`, `ULTRON_RATE`, `ULTRON_FX` | `-12Hz`, `-6%`, `1` | grave, velocidade, efeito metálico (0 = limpo, 2 = pesado) |

## Voz offline (Piper) — Etapa 3

O Ultron fala mesmo sem internet. A ordem das vozes é:

1. **Edge `pt-BR-AntonioNeural`** (online, a mais natural), exceto com *Private
   voice* ligado;
2. **Piper `pt_BR-cadu-medium`** (offline, neural): a voz pt-BR mais grave
   medida (128 Hz), rebaixada mais 12% e com o mesmo efeito metálico. Sintetiza
   6 s de fala em ~0,5 s no CPU;
3. **SAPI do Windows** (robótica), só se nenhuma das anteriores estiver disponível.

Vale para o app da bandeja, o HUD (`/v1/ultron/speak`) e as mensagens de voz do
Telegram. *Private voice* na bandeja agora usa o Piper: nenhum texto sai do PC.

| Variável | Padrão | Para quê |
|---|---|---|
| `ULTRON_PIPER_VOICE` | `pt_BR-cadu-medium` / `en_US-ryan-medium` | outra voz Piper |
| `ULTRON_PIPER_PITCH` | `0.88` | quanto mais baixo, mais grave (1.0 = natural) |
| `ULTRON_PIPER_SPEED` | `1.0` | velocidade |

Instalação (já feita neste PC) e vozes:

```powershell
uv pip install --python .venv\Scripts\python.exe "piper-tts>=1.3"
.venv\Scripts\python.exe -m ultron.ultron_piper --download
.venv\Scripts\python.exe -m ultron.ultron_piper --sample amostra.wav "Olá, senhor."
```

O `piper-tts` é **GPL-3.0**. Por isso ele é um extra opcional (`voice-piper`),
chamado só pela API pública, e o Ultron continua Apache-2.0. As vozes ficam em
`~/.openjarvis/piper-voices`.

## Sobre a voz

As vozes são neurais masculinas graves em pt-BR com o efeito metálico em camadas
do Ultron. Elas **não** são cópia da voz de nenhum dublador real. Uma voz Piper
própria pode ser treinada no futuro, mas só com gravações de alguém que autorize
o uso da própria voz.
