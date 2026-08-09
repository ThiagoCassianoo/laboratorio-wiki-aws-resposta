# Estimativa de Custo Mensal — Wiki Inteligente

## Custo real medido (volume de teste: 3 documentos, ~10 consultas)

| Serviço | Custo/mês |
|---|---|
| Textract (6 páginas, OCR assíncrono) | US$ 0,009 |
| Bedrock (Nova Micro + Titan Embeddings) | US$ 0,001 |
| Athena (consultas SQL sobre o CRM) | US$ 0,00005 |
| DynamoDB, S3, Lambda, Cognito, CloudTrail | Free tier — US$ 0,00 |
| **Subtotal pay-per-use** | **US$ 0,01/mês** |

## Ponto de atenção: OpenSearch Serverless

| Item | Custo/mês |
|---|---|
| OpenSearch Serverless (mínimo 2 OCU, mesmo ocioso) | US$ 350,40 |

Cobra piso de 2 OCU (indexação + busca) mesmo sem tráfego, a US$ 0,24/OCU-hora.

## Recomendação

- Ambiente de portfólio: apagar a collection após os testes.
- Produção: migrar para Amazon S3 Vectors (sem piso de OCU).

## Total estimado

- Com OpenSearch 24/7: ~US$ 350,41/mês
- Com S3 Vectors: ~US$ 0,05–0,20/mês
