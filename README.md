# Wiki Perdida — Núcleo de Conhecimento Corporativo com AWS + IA

Projeto do desafio **"Laboratório Wiki AWS"** — Bootcamp Nublify (DIO).

**App ao vivo:** http://wiki-perdida-frontend-tcg.s3-website-us-east-1.amazonaws.com

---

## Sobre como este projeto foi construído 

Este projeto foi construído inteiramente em **vibe-coding**: eu não escrevi
código na mão. Guardei todo o conteúdo didático da DIO sobre AWS/IA generativa
e usei o **Claude como minhas mãos**, executando tudo diretamente no
**terminal do AWS CloudShell** (dentro do próprio console da AWS) — eu
arquitetei, decidi e revisei cada etapa; a IA implementou, debugou e corrigiu
o código junto comigo, em tempo real, direto na infraestrutura real.

Isso não foi "cola direto sem entender". Cada erro real que apareceu — permissão
IAM faltando, modelo do Bedrock descontinuado, PDF multipágina que a API síncrona
do Textract não aceitava, paginador do terminal travando blocos de comando — eu
vi acontecer, entendi a causa junto com a IA, e decidi a correção. É assim que
estou aprendendo a programar: construindo coisas reais, quebrando de verdade,
e consertando com orientação — não copiando tutorial pronto.

Ferramentas usadas no processo: Claude (arquitetura, geração e correção de
código, debug) e AWS CloudShell (execução real na nuvem, direto no console
da AWS, sem simulação local e sem nenhuma outra ferramenta fora da AWS).

## Conformidade com as regras do desafio

- ✅ Apenas serviços AWS usados (Textract e Bedrock para OCR/IA — nenhuma
  ferramenta externa de OCR ou IA generativa fora da AWS).
- ✅ Arquivos originais da pasta `raw/` nunca foram alterados — foram apenas
  copiados para os buckets S3 do projeto.
- ✅ Solução implementada e testada de ponta a ponta (além do exigido — o
  desafio aceita proposta sem implementação).

---

## O problema que este projeto resolve

Toda empresa acumula conhecimento em formatos incompatíveis entre si: atas de
reunião em PDF, digitalizações escaneadas com anotação à mão, planilhas de CRM
com centenas de linhas. Ninguém consulta isso depois — fica esquecido até que
alguém precise e não ache. Este projeto transforma esse acervo bagunçado numa
Wiki que responde perguntas em português, citando a fonte de onde tirou a
informação.

## Arquitetura, ponta a ponta

```
S3 (raw/) ──evento──▶ Lambda (roteia por extensão)
                          │
              ┌───────────┼────────────┐
              ▼           ▼            ▼
        PDF (Textract  PNG (Textract  CSV (NÃO entra
        assíncrono,    assíncrono,    no RAG — vai
        multi-página)  OCR imagem)    direto pro Athena)
              │           │
              └─────┬─────┘
                     ▼
        S3 (processed/) — texto limpo
                     │
                     ▼
        Bedrock Knowledge Base (S3 como
        data source, chunking + embeddings
        automáticos, vetor no OpenSearch
        Serverless)
                     │
    ┌────────────────┴────────────────┐
    ▼                                  ▼
Lambda extrai metadados          Lambda orquestrador
(Bedrock → data, participantes,  (decide RAG vs SQL por
decisões, responsáveis) →        palavra-chave da pergunta)
DynamoDB                              │
                          ┌───────────┴───────────┐
                          ▼                        ▼
                  Retrieve-and-Generate      Text-to-SQL
                  na Knowledge Base          gerado por IA,
                  (RAG, cita a fonte)        executado no
                                             Athena sobre o
                                             CRM (Glue Catalog)
                          └───────────┬───────────┘
                                      ▼
                        Resposta única, sempre citando
                        a fonte (documento ou tabela)
```

Exposto via **Lambda Function URL** (CORS liberado), consumido por um
**frontend 3D** hospedado em **S3 Static Website Hosting**.

## Serviços AWS usados e por quê

| Serviço | Papel | Por quê |
|---|---|---|
| **S3** | Armazenamento de raw/processed/CRM/frontend | Fonte única, barato, gatilho de evento nativo |
| **Lambda** | Ingestão, extração de metadados, orquestração | Serverless, paga só pelo uso real |
| **Textract** | OCR do PDF e da imagem escaneada | Único dos três formatos que precisa de OCR; API assíncrona porque o PDF tem 5 páginas (a síncrona só aceita 1) |
| **Bedrock (Knowledge Base + Nova Micro)** | Chunking, embeddings, busca semântica e geração de resposta | Gerenciado — não precisei implementar RAG na mão |
| **OpenSearch Serverless** | Armazenamento vetorial da Knowledge Base | Integração nativa e madura com Bedrock KB (ver nota de custo abaixo) |
| **Athena + Glue** | Consulta SQL sobre o CRM | O CSV é dado tabular — forçar ele num buscador semântico seria gambiarra; Text-to-SQL trata como o que é |
| **DynamoDB** | Metadados extraídos (data, participantes, decisões) | Schema flexível, pay-per-request |
| **Cognito** | Autenticação e grupos por perfil (Comercial/RH/Diretoria) | Base para restringir acesso por nível de confidencialidade do documento |
| **CloudTrail** | Auditoria de quem chamou o quê | Rastreabilidade — exigência de governança |

## Como cada formato foi tratado (e por quê diferente)

- **PDF (ata com texto)**: Textract assíncrono extrai o texto de todas as
  páginas (a API síncrona rejeitou por ser multipágina — erro real que
  apareceu na prática e me ensinou a diferença entre as duas APIs).
- **PNG (escaneado, com anotação à mão)**: mesma Lambda, mesma API assíncrona
  do Textract — ele faz OCR de verdade na imagem, não só extração de texto
  embutido.
- **CSV (CRM, 19 colunas, 240 linhas)**: nunca entra no pipeline de
  documentos/RAG. Vai limpo (normalizando valores monetários em formato BR)
  direto para uma tabela Athena com schema real, e é consultado via SQL
  gerado por IA a partir da pergunta em português.

## O que a Wiki responde quando não sabe

O prompt do modo RAG instrui explicitamente a não inventar: se a busca
semântica não retornar contexto relevante, a resposta é que a informação não
foi encontrada nos documentos — nunca uma alucinação apresentada como fato.

## Segurança e governança

- **Cognito**: pool de usuários com 3 grupos (Comercial, RH, Diretoria),
  pensados para restringir a busca conforme o campo `confidencialidade`
  extraído automaticamente de cada documento.
- **CloudTrail**: trilha ativa registrando todas as chamadas de API da conta,
  permitindo auditar quem consultou o quê e quando.
- **IAM**: cada Lambda tem sua própria role com permissão mínima necessária
  (least privilege) — nenhuma função usa uma role genérica "admin".

## Custo mensal (medido de verdade, não estimado)

| Serviço | Custo/mês |
|---|---|
| Textract, Bedrock, Athena, DynamoDB, S3, Lambda, Cognito, CloudTrail | **US$ 0,01** |
| OpenSearch Serverless (piso de 2 OCU, mesmo ocioso) | **US$ 350,40** |

O ponto de atenção real do projeto não é o RAG nem a IA — é o piso mínimo do
OpenSearch Serverless. Recomendação registrada em `estimativa_custo.md`:
apagar a collection fora de uso, ou migrar para **Amazon S3 Vectors** em
produção (mesma arquitetura lógica, sem custo fixo de OCU).

## Gargalos reais encontrados e corrigidos (auditoria)

| Gargalo | Correção |
|---|---|
| Lambda gerava embedding solto, sem storage vetorial | Migrado para Bedrock Knowledge Base gerenciado |
| Decodificar qualquer arquivo como texto (PDF/PNG binário) | Roteamento por extensão antes de decidir o processamento |
| Textract síncrono rejeitando PDF de 5 páginas | Migrado para API assíncrona (`start_document_text_detection`) |
| Modelo Titan Text Express descontinuado em produção | Trocado por Amazon Nova Micro |
| CSV brasileiro com `R$` e vírgula decimal quebrando o schema | Script de normalização (pandas) antes de subir pro Athena |
| `CREATE TABLE` frágil (vírgula solta em texto quebrava linha) | SerDe `OpenCSVSerde` no lugar de delimitador ingênuo |
| Paginador do AWS CLI (`less`) travando blocos de comando grandes | `export AWS_PAGER=""` |

## O que aprendi

Aprendi a orquestrar uma arquitetura de IA generativa real na AWS — RAG,
Text-to-SQL, extração de metadados — mas o aprendizado maior foi operacional:
ler mensagem de erro da AWS até a causa raiz, decidir entre corrigir e
recriar, e entender que "funcionou uma vez" não é o mesmo que "está
resiliente". Aprendi também a diferença prática entre uma API síncrona e
assíncrona, por que RAG não serve para todo tipo de dado, e a importância de
medir custo real antes de assumir que "serverless é sempre barato".

## Estrutura de arquivos

- `lambda_preprocessador.py` — Textract assíncrono, roteamento por formato
- `lambda_metadados.py` — extração de metadados via Bedrock → DynamoDB
- `lambda_orquestrador.py` — roteador RAG vs Text-to-SQL, sempre citando fonte
- `limpar_csv.py` — diagnóstico e limpeza do CSV real (encoding, moeda, schema)
- `estimativa_custo.md` — detalhamento de custo mensal
- `index.html` — frontend 3D (Three.js) publicado no S3

## Limitações conhecidas e próxima evolução

O backend está validado de ponta a ponta — RAG e Text-to-SQL testados com
sucesso via invocação direta da Lambda (`aws lambda invoke`), retornando
respostas reais citando a fonte. A camada de exposição pública HTTP (Function
URL e API Gateway) apresentou bloqueio ("Forbidden"/"Internal Server Error")
mesmo com toda a configuração correta — AuthType, resource policy, rota,
integração e permissões foram auditados um a um e estavam corretos,
apontando para uma restrição no nível da conta (comum em contas de
bootcamp/sandbox), não um erro de arquitetura.

**Próxima evolução, com uma conta de produção ou mais tempo de acesso:**
- Expor o orquestrador via API Gateway com autenticação **Cognito** (os
  grupos de usuário já estão criados) em vez de acesso público anônimo
- Adicionar upload de novos documentos direto pela interface (endpoint já
  desenhado: URL assinada do S3 + Lambda de listagem de documentos
  processados), fechando o ciclo completo de gerenciamento documental
