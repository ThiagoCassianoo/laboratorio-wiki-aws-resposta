import json
import boto3
import time
import re

bedrock = boto3.client("bedrock-runtime")
bedrock_kb = boto3.client("bedrock-agent-runtime")
athena = boto3.client("athena")

KB_ID = "L4SWLSRTV3"
GEN_MODEL_ARN = "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-micro-v1:0"
MODEL_ID = "amazon.nova-micro-v1:0"

ATHENA_DB = "wiki_perdida_db"
ATHENA_TABLE = "reunioes_crm"
ATHENA_OUTPUT = "s3://wiki-perdida-crm-data-tcg/athena_results/"

SCHEMA_CRM = (
    "oportunidade_id, data_criacao, data_fechamento, cliente_ficticio, segmento, regiao, "
    "vendedor_ficticio, origem_lead, produto, campanha, status, probabilidade_pct, "
    "valor_bruto_brl, desconto_pct, valor_liquido_brl, ciclo_dias, motivo_perda, "
    "proxima_atividade, observacao"
)

# Palavras que indicam pergunta sobre dado estruturado (CRM)
PALAVRAS_CRM = [
    "cliente", "vendedor", "oportunidade", "pipeline", "valor", "receita",
    "desconto", "ticket", "regiao", "segmento", "campanha", "produto",
    "taxa", "media", "total", "quantas", "quantos", "ranking",
]


def eh_pergunta_crm(pergunta: str) -> bool:
    p = pergunta.lower()
    return any(palavra in p for palavra in PALAVRAS_CRM)


def responder_via_rag(pergunta: str):
    resp = bedrock_kb.retrieve_and_generate(
        input={"text": pergunta},
        retrieveAndGenerateConfiguration={
            "type": "KNOWLEDGE_BASE",
            "knowledgeBaseConfiguration": {
                "knowledgeBaseId": KB_ID,
                "modelArn": GEN_MODEL_ARN,
            },
        },
    )
    texto = resp["output"]["text"]
    fontes = []
    for c in resp.get("citations", []):
        for ref in c.get("retrievedReferences", []):
            uri = ref.get("location", {}).get("s3Location", {}).get("uri", "")
            if uri and uri not in fontes:
                fontes.append(uri)

    return {
        "modo": "RAG (documentos)",
        "resposta": texto,
        "fontes": fontes or ["Knowledge Base — documentos processados"],
    }


def gerar_sql(pergunta: str) -> str:
    prompt = (
        f"Voce gera consultas SQL para Amazon Athena. Tabela: {ATHENA_DB}.{ATHENA_TABLE} "
        f"com colunas: {SCHEMA_CRM}. "
        "Responda APENAS a query SQL (SELECT), sem explicacao, sem markdown, sem ponto e virgula no final.\n\n"
        f"Pergunta: {pergunta}"
    )
    body = json.dumps({
        "schemaVersion": "messages-v1",
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
        "inferenceConfig": {"maxTokens": 200, "temperature": 0},
    })
    resp = bedrock.invoke_model(modelId=MODEL_ID, body=body)
    resp_body = json.loads(resp["body"].read())
    sql = resp_body["output"]["message"]["content"][0]["text"].strip()
    sql = re.sub(r"^```sql|```$", "", sql, flags=re.MULTILINE).strip()
    return sql


def responder_via_sql(pergunta: str):
    sql = gerar_sql(pergunta)

    if not sql.upper().startswith("SELECT"):
        return {"modo": "SQL (CRM)", "resposta": "Não consegui gerar uma consulta segura para essa pergunta.", "fontes": [], "sql": sql}

    exec_id = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": ATHENA_DB},
        ResultConfiguration={"OutputLocation": ATHENA_OUTPUT},
    )["QueryExecutionId"]

    for _ in range(15):
        status = athena.get_query_execution(QueryExecutionId=exec_id)["QueryExecution"]["Status"]["State"]
        if status in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(2)

    if status != "SUCCEEDED":
        return {"modo": "SQL (CRM)", "resposta": f"A consulta falhou ({status}).", "fontes": [], "sql": sql}

    rows = athena.get_query_results(QueryExecutionId=exec_id)["ResultSet"]["Rows"]
    header = [c.get("VarCharValue", "") for c in rows[0]["Data"]] if rows else []
    linhas = []
    for r in rows[1:6]:  # limita a 5 linhas na resposta
        valores = [c.get("VarCharValue", "") for c in r["Data"]]
        linhas.append(dict(zip(header, valores)))

    return {
        "modo": "SQL (CRM)",
        "resposta": f"{len(rows) - 1} resultado(s) encontrado(s). Amostra: {json.dumps(linhas, ensure_ascii=False)}",
        "fontes": [f"Athena — {ATHENA_DB}.{ATHENA_TABLE}"],
        "sql": sql,
    }


def lambda_handler(event, context):
    pergunta = event.get("pergunta", "")
    if not pergunta:
        return {"statusCode": 400, "body": json.dumps({"erro": "campo 'pergunta' obrigatorio"})}

    if eh_pergunta_crm(pergunta):
        resultado = responder_via_sql(pergunta)
    else:
        resultado = responder_via_rag(pergunta)

    print(f"Pergunta: {pergunta} | Modo: {resultado['modo']}")

    return {"statusCode": 200, "body": json.dumps(resultado, ensure_ascii=False)}
