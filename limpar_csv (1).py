"""
Uso: python limpar_csv.py vendas_sa_dados_ficticios_laboratorio.csv

O que faz:
1. Detecta encoding e delimitador reais do arquivo (não assume).
2. Mostra as colunas e uma amostra, pra você conferir antes de confiar cegamente.
3. Detecta colunas que parecem monetárias em formato BR (R$ 1.234,56) e
   normaliza pra float puro (1234.56).
4. Salva um CSV limpo, pronto pro Athena.
5. Gera o DDL do CREATE TABLE já com o SerDe correto (respeita vírgula
   dentro de texto livre, ex: campo "resumo").
"""

import sys
import csv
import re
import pandas as pd

ENCODINGS_TENTATIVA = ["utf-8", "utf-8-sig", "cp1252", "latin-1"]


def detectar_encoding_e_delimitador(caminho):
    for enc in ENCODINGS_TENTATIVA:
        try:
            with open(caminho, encoding=enc) as f:
                amostra = f.read(4096)
            delimitador = csv.Sniffer().sniff(amostra, delimiters=",;\t").delimiter
            return enc, delimitador
        except (UnicodeDecodeError, csv.Error):
            continue
    raise ValueError("Não consegui detectar encoding/delimitador — abra o arquivo manualmente.")


def parece_monetario(serie: pd.Series) -> bool:
    amostra = serie.dropna().astype(str).head(20)
    padrao_br = re.compile(r"^R?\$?\s?-?\d{1,3}(\.\d{3})*(,\d{2})?$")
    acertos = amostra.apply(lambda v: bool(padrao_br.match(v.strip())))
    return acertos.mean() > 0.7 if len(amostra) else False


def normalizar_monetario(valor):
    if pd.isna(valor):
        return None
    texto = str(valor).replace("R$", "").strip()
    texto = texto.replace(".", "").replace(",", ".")  # 1.234,56 -> 1234.56
    try:
        return float(texto)
    except ValueError:
        return None


def mapear_tipo_athena(dtype) -> str:
    if pd.api.types.is_float_dtype(dtype):
        return "DOUBLE"
    if pd.api.types.is_integer_dtype(dtype):
        return "BIGINT"
    return "STRING"


def main():
    if len(sys.argv) < 2:
        print("Uso: python limpar_csv.py <caminho_do_csv>")
        sys.exit(1)

    caminho = sys.argv[1]
    encoding, delimitador = detectar_encoding_e_delimitador(caminho)
    print(f"🔎 Encoding detectado: {encoding} | Delimitador: '{delimitador}'")

    df = pd.read_csv(caminho, encoding=encoding, sep=delimitador)
    print(f"\n📊 {len(df)} linhas, {len(df.columns)} colunas:")
    print(df.dtypes)
    print("\nAmostra:")
    print(df.head(3).to_string())

    colunas_normalizadas = []
    for coluna in df.columns:
        if df[coluna].dtype == object and parece_monetario(df[coluna]):
            print(f"💰 Coluna '{coluna}' parece monetária em formato BR — normalizando.")
            df[coluna] = df[coluna].apply(normalizar_monetario)
            colunas_normalizadas.append(coluna)

    # Nomes de coluna em minúsculo/sem espaço, pra ficar seguro no Athena
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

    saida = "crm_limpo.csv"
    df.to_csv(saida, index=False, encoding="utf-8")
    print(f"\n✅ CSV limpo salvo em: {saida}")
    if colunas_normalizadas:
        print(f"   Colunas normalizadas (monetárias): {colunas_normalizadas}")

    # Gera o DDL do Athena com o schema REAL detectado
    colunas_ddl = ",\n  ".join(
        f"{col} {mapear_tipo_athena(df[col].dtype)}" for col in df.columns
    )
    ddl = f"""
CREATE DATABASE IF NOT EXISTS wiki_perdida_db;

CREATE EXTERNAL TABLE IF NOT EXISTS wiki_perdida_db.reunioes_crm (
  {colunas_ddl}
)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES (
  'separatorChar' = ',',
  'quoteChar' = '"'
)
STORED AS TEXTFILE
LOCATION 's3://wiki-perdida-crm-data-tcg/crm_reunioes/'
TBLPROPERTIES ('skip.header.line.count'='1');
""".strip()

    with open("create_table_athena.sql", "w", encoding="utf-8") as f:
        f.write(ddl)

    print("\n📄 DDL do Athena gerado em: create_table_athena.sql")
    print(ddl)


if __name__ == "__main__":
    main()
