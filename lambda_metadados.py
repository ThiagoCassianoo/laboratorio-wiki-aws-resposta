import json
import boto3
import os
import re
from urllib.parse import unquote_plus
from datetime import datetime, timezone

s3 = boto3.client("s3")
bedrock = boto3.client("bedrock-runtime")
dynamodb = boto3.resource("dynamodb")

TABLE_NAME = "WikiPerdidaMetadados"
MODEL_ID = "amazon.nova-micro-v1:0"


def extrair_metadados_llm(texto):
    prompt = (
        "Analise o texto de ata de reuniao abaixo e responda APENAS um JSON valido, "
        "sem nenhum texto antes ou depois, com estes campos: "
        '{"data_reuniao": "", "participantes": [], "decisoes": [], '
        '"responsaveis": [], "confidencialidade": "Interno|Restrito|Publico"}. '
        "Se um campo nao for encontrado, use null ou lista vazia.\n\n"
        f"Texto:\n{texto[:3000]}"
    )

    body = json.dumps({
        "schemaVersion": "messages-v1",
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
        "inferenceConfig": {"maxTokens": 500, "temperature": 0.1},
    })

    resp = bedrock.invoke_model(modelId=MODEL_ID, body=body)
    resp_body = json.loads(resp["body"].read())
    texto_resposta = resp_body["output"]["message"]["content"][0]["text"]

    match = re.search(r"\{.*\}", texto_resposta, re.DOTALL)
    if not match:
        return {"data_reuniao": None, "participantes": [], "decisoes": [],
                "responsaveis": [], "confidencialidade": "Interno", "erro_parse": True}

    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return {"data_reuniao": None, "participantes": [], "decisoes": [],
                "responsaveis": [], "confidencialidade": "Interno", "erro_parse": True}


def lambda_handler(event, context):
    bucket = event["Records"][0]["s3"]["bucket"]["name"]
    key = unquote_plus(event["Records"][0]["s3"]["object"]["key"])

    print(f"📥 Extraindo metadados de: {key}")

    obj = s3.get_object(Bucket=bucket, Key=key)
    texto = obj["Body"].read().decode("utf-8")

    metadados = extrair_metadados_llm(texto)

    table = dynamodb.Table(TABLE_NAME)
    item = {
        "documento_id": key,
        "bucket_origem": bucket,
        "processado_em": datetime.now(timezone.utc).isoformat(),
        "data_reuniao": metadados.get("data_reuniao") or "desconhecida",
        "participantes": metadados.get("participantes", []),
        "decisoes": metadados.get("decisoes", []),
        "responsaveis": metadados.get("responsaveis", []),
        "confidencialidade": metadados.get("confidencialidade", "Interno"),
    }
    table.put_item(Item=item)

    print(f"✅ Metadados salvos para '{key}': {json.dumps(item, ensure_ascii=False)}")

    return {"statusCode": 200, "body": json.dumps(item, ensure_ascii=False)}
