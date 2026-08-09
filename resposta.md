# Resposta — Wiki Perdida

## Quest 1 — O Mapa dos Arquivos Perdidos

A pasta `raw/` contém três documentos, cada um exigindo um tratamento diferente:

| Arquivo | Formato real | O que precisa acontecer antes de virar texto pesquisável |
|---|---|---|
| `ata_reuniao_vendas_sa.pdf` | PDF com camada de texto, 5 páginas | Extração de texto via OCR assíncrono (documento multipágina não é aceito pela API síncrona do Textract) |
| `ata_resultados_vendas_novos_dados.png` | Imagem escaneada, com anotação à mão | OCR de verdade (a imagem não tem texto embutido nenhum) — mesma API assíncrona do Textract |
| `vendas_sa_dados_ficticios_laboratorio.csv` | Dado tabular, 240 linhas, 19 colunas | **Não precisa de OCR nem de virar texto corrido** — precisa de limpeza (encoding, formato monetário BR) e ir para uma tabela consultável via SQL |

O critério de decisão foi simples: **se o conteúdo é narrativo (ata de reunião), vira texto e alimenta busca semântica (RAG). Se o conteúdo é tabular (CRM), vira tabela consultável via SQL.** Tratar o CSV como texto solto destruiria a estrutura de linhas/colunas que é exatamente o que dá valor a ele.

## Quest 2 — O Portal de Entrada na AWS

**Fluxo de ingestão:**

```
S3 (raw/) ──evento de upload──▶ Lambda
                                    │
                        roteia por extensão do arquivo
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                                ▼
        .pdf / .png → Textract               .csv → ignorado aqui,
        (start_document_text_detection,       tratado por um pipeline
        assíncrono — necessário pro PDF        separado (ver abaixo)
        multipágina)
                    │
                    ▼
        S3 (processed/) — texto limpo em .txt
```

**Para o CSV**, o caminho é outro: um script de limpeza (pandas) detecta encoding e delimitador reais, normaliza valores monetários em formato brasileiro (`R$ 1.234,56` → `1234.56`), e o resultado sobe para um bucket próprio. Uma tabela no **Glue Data Catalog**, consultável via **Amazon Athena**, é criada com o schema real (19 colunas) e um SerDe (`OpenCSVSerde`) que respeita vírgulas dentro de texto livre — um delimitador ingênuo quebraria a linha inteira se o campo `observacao` tivesse vírgula.

**Falhas de processamento** ficam registradas nos logs do CloudWatch de cada Lambda (visíveis via `aws logs tail`), permitindo auditar qualquer erro de extração.

## Quest 3 — A Relíquia dos Metadados

Depois que o texto é extraído (PDF/PNG), uma segunda Lambda chama o **Amazon Bedrock** (Nova Micro) para ler esse texto e devolver metadados estruturados em JSON: data da reunião, participantes, decisões, responsáveis e um nível de confidencialidade (Interno/Restrito/Público).

Esses metadados são salvos numa tabela do **DynamoDB**, com o `documento_id` (caminho do S3) como chave — isso conecta cada metadado ao documento original, permitindo rastrear a origem de qualquer informação.

O campo de confidencialidade foi pensado para alimentar controle de acesso: os grupos criados no **Cognito** (Comercial, RH, Diretoria) mapeiam diretamente para os níveis de confidencialidade dos documentos.

## Quest 4 — O Oráculo da Wiki Inteligente

**Indexação e busca semântica:** o texto em `processed/` alimenta uma **Bedrock Knowledge Base**, que cuida de chunking, geração de embeddings e armazenamento vetorial (**OpenSearch Serverless**) de forma gerenciada — sem precisar implementar esse pipeline manualmente.

**Resposta com IA:** um Lambda orquestrador recebe a pergunta do usuário e decide, por palavra-chave, entre dois caminhos:

- **RAG** (perguntas sobre os documentos): chama `RetrieveAndGenerate` na Knowledge Base, que busca os trechos mais relevantes e gera uma resposta em linguagem natural, **sempre citando a fonte** (caminho do documento no S3).
- **Text-to-SQL** (perguntas sobre o CRM): o Bedrock traduz a pergunta em uma query SQL válida para a tabela do Athena, executa e retorna o resultado, citando `Athena — wiki_perdida_db.reunioes_crm` como fonte.

Essa separação existe porque **RAG e SQL resolvem problemas diferentes** — perguntar "qual foi a decisão sobre X" precisa de busca semântica; perguntar "qual o valor total por região" precisa de agregação numérica exata, que um LLM não calcula de forma confiável sozinho.

**O que a Wiki responde quando não sabe:** o prompt do modo RAG instrui explicitamente a nunca inventar — se a busca não retornar contexto relevante, a resposta é que a informação não foi encontrada nos documentos.

**Interface:** um frontend publicado em S3 Static Website Hosting expõe um campo de pergunta (conectado ao orquestrador via Lambda Function URL) e um painel de resultados de negócio/custo, para os dois perfis de usuário: quem quer perguntar direto e quem quer só visualizar números.

**Monitoramento, erros, custo:** logs de cada Lambda no CloudWatch, auditoria de chamadas via **CloudTrail**, e custo mensal medido de verdade (ver `estimativa_custo.md`) — o único ponto de atenção real é o piso mínimo do OpenSearch Serverless (~US$ 350/mês se deixado ligado), com recomendação de migração para S3 Vectors em produção.

**App funcionando:** http://wiki-perdida-frontend-tcg.s3-website-us-east-1.amazonaws.com
