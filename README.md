# Verificação de conformidade de planos de ensino com base em RAG e GenAI

Código do Trabalho de Conclusão de Curso de William Andrade da Silva (Bacharelado em
Sistemas de Informação, FACOM/UFU, campus Monte Carmelo), com orientação do
Prof. Dr. Victor Sobreira.

O sistema confere um plano de ensino de graduação contra a **ficha da disciplina** e as
**normas do curso**. Para cada critério do checklist, o resultado é **Aprovado** ou
**Pendente**, e cada problema vem com o trecho do plano (e a página) e o trecho da norma
que o sustenta.

## Como funciona: a IA lê, o código decide

1. **Extração.** Um modelo de linguagem lê o plano e anota fatos (horários de aula,
   carga horária, atendimento, atividades avaliativas, recuperação, cronograma), cada
   um com o trecho de onde saiu. O código confere se o trecho existe no plano; o que não
   confere é descartado.
2. **Verificação.** Regras em código (`verificacao/medidas.py`) aplicam um catálogo de
   verificações cadastrado como dado (`data/*/verificacoes_*.json`). Cada parâmetro do
   catálogo precisa aparecer no trecho citado da norma.
3. **Cruzamento entre planos.** Os fatos ficam gravados por semestre, o que permite
   conferir, por exemplo, o atendimento total de um docente em todas as disciplinas.

## Instalação rápida

Você precisa de **Python 3.12+**, **Docker** e uma **chave da OpenAI** (cada plano
custa cerca de US$ 0,01 com o modelo padrão).

```bash
git clone https://github.com/William4ndrade/TCC.git
cd TCC
python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp config.example.json config.json
docker compose up -d postgres
```

Inicie o servidor (deixe este terminal aberto):

```bash
export OPENAI_API_KEY="sua-chave"   # Windows: set OPENAI_API_KEY=sua-chave
python app.py
```

Na primeira vez, o modelo de embeddings (cerca de 460 MB) é baixado automaticamente.

Em **outro terminal**, com o ambiente ativado, prepare o banco. O script cadastra as
normas do curso e os catálogos de verificação, baixa as fichas das disciplinas e alguns
planos públicos do site da FACOM:

```bash
source venv/bin/activate
python scripts/preparar.py --fichas
```

## Testar

1. Abra <http://127.0.0.1:5002/verificar>.
2. Em **Semestre**, digite `2022/2`.
3. Envie um dos planos baixados, por exemplo
   `data/BSI_MC_2022_2/planos/sistemas-distribuidos.pdf`.

O relatório sai em alguns segundos, com o veredito por critério, os problemas, as
observações e o que não pôde ser medido. Para conferir o atendimento total dos
docentes, envie todos os planos do semestre juntos.

Também é possível usar a API:

```python
import requests

with open("data/BSI_MC_2022_2/planos/sistemas-distribuidos.pdf", "rb") as f:
    r = requests.post("http://127.0.0.1:5002/api/verify",
                      files={"file": f},
                      data={"semester": "2022/2", "course": "BSI", "check_links": "0"})
print(r.json()["secoes"])
```

## Problemas comuns

| Sintoma | Solução |
|---|---|
| `connection refused` na porta 5433 | O Postgres não está no ar: `docker compose up -d postgres` |
| Porta 5433 ou 5002 já em uso | Troque a porta em `docker-compose.yml` e em `config.json` (`database.port` ou `server.port`) |
| Erro de chave da API | Confira `OPENAI_API_KEY` no terminal em que o `app.py` foi iniciado |
| Outro provedor de LLM | Ajuste `providers.default` em `config.json` (há adaptadores para Anthropic, Gemini, Ollama, LM Studio e outros compatíveis com a API da OpenAI) |

## Testes automatizados

```bash
pytest -q
```

Alguns testes usam planos reais que não estão no repositório; sem eles, esses testes
são pulados.

## Estrutura

```
app.py              servidor Flask e API
verificacao/        extração estruturada, regras, calendário e motor de verificação
utils/              leitura de PDF, segmentação, verificadores de documento, links
providers/          adaptadores de LLM
db/                 esquema e repositórios (PostgreSQL + pgvector)
embeddings/         serviço de embeddings
scripts/            preparação, cadastro, download de dados, lote e avaliação
templates/, static/ interface web
tests/              testes automatizados
data/               catálogos de verificação e normas do curso
```

## Dados da avaliação

Os planos de 2024/2, as planilhas de revisão do Colegiado e o gabarito usados na
avaliação do TCC não fazem parte deste repositório, porque contêm dados nominais de
docentes e revisores. Os planos públicos baixados por `scripts/preparar.py --fichas`
servem para testar o sistema.
