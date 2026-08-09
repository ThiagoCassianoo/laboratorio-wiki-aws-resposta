import json
import boto3
import os
import time
from urllib.parse import unquote_plus

s3 = boto3.client("s3")
textract = boto3.client("textract")

PROCESSED_BUCKET = os.environ.get("PROCESSED_BUCKET", "wiki-perdida-processed-tcg")
EXTENSOES_DOCUMENTO = {".pdf", ".png", ".jpg", ".jpeg"}
EXTENSOES_TABULARES = {".csv", ".xlsx", ".xls"}


def extrair_texto_async(bucket, key):
    start = textract.start_document_text_detection(
        DocumentLocation={"S3Object": {"Bucket": bucket, "Name": key}}
    )
    job_id = start["JobId"]

    for _ in range(30):  # até ~60s de espera
        result = textract.get_document_text_detection(JobId=job_id)
        status = result["JobStatus"]
        if status == "SUCCEEDED":
            linhas = [b["Text"] for b in result["Blocks"] if b["BlockType"] == "LINE"]
            next_token = result.get("NextToken")
            while next_token:
                result = textract.get_document_text_detection(JobId=job_id, NextToken=next_token)
                linhas += [b["Text"] for b in result["Blocks"] if b["BlockType"] == "LINE"]
                next_token = result.get("NextToken")
            return linhas
        if status == "FAILED":
            raise Exception(f"Textract job falhou: {result.get('StatusMessage')}")
        time.sleep(2)

    raise Exception("Textract job não terminou a tempo (timeout de 60s)")


def lambda_handler(event, context):
    bucket = event["Records"][0]["s3"]["bucket"]["name"]
    key = unquote_plus(event["Records"][0]["s3"]["object"]["key"])
    _, ext = os.path.splitext(key.lower())

    print(f"📥 Arquivo detectado: {key} (extensão: {ext})")

    if ext in EXTENSOES_TABULARES:
        print(f"⏭️  '{key}' é tabular — ignorado (vai pro Athena).")
        return {"statusCode": 200, "body": "arquivo tabular, ignorado"}

    if ext not in EXTENSOES_DOCUMENTO:
        print(f"⚠️  Extensão '{ext}' não reconhecida.")
        return {"statusCode": 200, "body": "extensão não tratada"}

    linhas = extrair_texto_async(bucket, key)
    texto_extraido = "\n".join(linhas)

    nome_base = os.path.splitext(os.path.basename(key))[0]
    destino = f"processed/{nome_base}.txt"

    s3.put_object(
        Bucket=PROCESSED_BUCKET,
        Key=destino,
        Body=texto_extraido.encode("utf-8"),
        ContentType="text/plain; charset=utf-8",
    )

    print(f"✅ Texto de '{key}' salvo em s3://{PROCESSED_BUCKET}/{destino} ({len(linhas)} linhas)")

    return {
        "statusCode": 200,
        "body": json.dumps({"arquivo_original": key, "destino": destino, "linhas": len(linhas)}),
    }
