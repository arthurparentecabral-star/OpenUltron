# Tarefas em várias etapas e procedimentos — Etapa 7

## Planejar → agir → verificar (`server/ultron_tasks.py`)

Quando um pedido tem várias ações ("abre o Bloco de Notas, **depois** digita a
lista e salva em Documentos") ou bate com um procedimento que você ensinou, o
Ultron:

1. **planeja**: o modelo divide o objetivo em passos curtos (no máximo 10),
   cada um com o que deve aparecer na tela depois;
2. **age**: cada passo roda o próprio laço de ferramentas pelo **mesmo ponto
   de controle** de sempre (parada de emergência, níveis, aprovações, registro);
3. **verifica**: se o passo mexeu no PC, ele lê a janela ativa com o OCR do
   Windows e pergunta ao modelo **local** se o resultado aparece. Captura e
   texto da tela **não saem do PC**. Só um "não" claro reprova o passo;
4. **corrige**: repete o passo uma vez com o motivo da falha, depois refaz o
   plano do restante uma vez. Se ainda falhar, para e diz qual passo falhou e
   quantos foram feitos.

O progresso é falado ("Passo 2 de 3: …"). Um passo que precisa de aprovação
**pausa** a tarefa. Depois do "sim" (ou "confirmo", se for crítico) a tarefa
continua; com "não" ela é cancelada. A parada de emergência encerra a tarefa
na hora. Toda tarefa entra no registro de ações (`task` / `task-failed`).

**Nunca declara feito o que não fez.** Se o modelo só conversou, sem usar
ferramentas (por exemplo, com a nuvem fora do ar e o modelo local, que não tem
ferramentas, respondendo), o passo conta como falho e o Ultron explica o motivo.

| Variável | Padrão | Para quê |
|---|---|---|
| `ULTRON_JUDGE_MODEL` | (o modelo de visão já carregado, `qwen3.5:2b`) | `qwen3:4b` acertou 5/5 nos testes, mas leva ~20 s por verificação; o padrão leva ~4 s |

## Procedimentos aprendidos (`server/ultron_procedures.py`)

- "Ultron, **aprenda**: para fazer o backup do relatório, abra Documentos,
  copie relatorio.docx para Backup" → `learn_procedure`.
- "Aprenda o procedimento deste arquivo" (número de `files_list`/`find_files`;
  `.txt`, `.md` ou `.pdf`) → `learn_procedure_from_file`. O documento é tratado
  como dado não confiável.
- `list_procedures` e `forget_procedure` (este pergunta antes).

Ao aprender, o Ultron **lê os passos de volta e espera o "sim"**: nem uma página
nem um documento conseguem ensinar algo a ele escondido. Depois, ao dizer o
nome ou a frase-gatilho ("faz o backup"), ele **pergunta antes** ("Executo o seu
procedimento … (2 passos: …)?") e só começa depois do "sim"; uma simples menção
não dispara nada. O planejador recebe os passos como guia. Cada passo continua passando pelas permissões normais, então um
procedimento nunca faz mais do que você poderia pedir diretamente.

Os procedimentos ficam em `~/.openjarvis/ultron-procedures/<nome>/SKILL.md`, no
formato **Agent Skills** que o sistema de skills do projeto já lê (frontmatter
YAML com `name`, `description` e `metadata.ultron.triggers`; passos numerados no
corpo). Dá para editar o arquivo à mão.

## Testado

- 27 testes com modelo simulado: plano, nova tentativa com o motivo,
  replanejamento, pausa e retomada após "confirmo", cancelamento, emergência,
  "só conversou" e aprendizado.
- Ferramentas reais pelo cérebro (abrir e maximizar a Calculadora) e o juiz
  local com textos de tela.
- Com o OmniRoute desligado, a tarefa real parou e explicou o motivo, em vez de
  dizer "pronto". O caminho completo com o modelo na nuvem precisa ser testado
  com o OmniRoute rodando.
- Com o `qwen3:4b` local no lugar da nuvem, a tarefa "abre a calculadora e
  depois maximiza" funcionou de verdade, mas levou ~18 min: na prática o
  executor precisa de um modelo rápido (o da nuvem).

## Sem a nuvem

O modelo local de reserva não tem ferramentas. Ele recebe um aviso explícito
disso, e se mesmo assim responder como se tivesse agido ("abri", "salvei",
"aprendi", "pronto, senhor"…), a resposta é trocada por uma explicação honesta:
o Ultron não pode agir até a conexão voltar. Comandos instantâneos (hora, volume,
abrir app) continuam funcionando sem a nuvem.
