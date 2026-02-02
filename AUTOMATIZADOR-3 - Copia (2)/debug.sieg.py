import requests
import re
from datetime import datetime
from src.config import SIEG_API_KEY

# --- COLOQUE AQUI UM CNPJ QUE NÃO ESTÁ PUXANDO NADA ---
CNPJ_COM_PROBLEMA = "07662340000127" 
DATA_INICIO = "2025-12-01"
DATA_FIM = "2026-01-30"

URL_BASE = f"https://api.sieg.com/BaixarXmls?api_key={SIEG_API_KEY}"

def testar_conexao():
    cnpj = re.sub(r'\D', '', CNPJ_COM_PROBLEMA)
    print(f"=== INICIANDO DIAGNÓSTICO PARA O CNPJ: {cnpj} ===")
    print(f"Período: {DATA_INICIO} a {DATA_FIM}")
    print("-" * 50)

    # Testar os principais tipos (NFe e NFSe)
    tipos_para_testar = [
        (1, "NF-e (Produto)"), 
        (3, "NFS-e (Serviço)")
    ]

    for xml_type, nome_tipo in tipos_para_testar:
        print(f"\n>>> TESTANDO {nome_tipo}...")

        # Tenta pegar como EMITENTE e como DESTINATÁRIO
        filtros = ["CnpjEmit", "CnpjDest", "CnpjTom"]
        
        for filtro in filtros:
            payload = {
                "XmlType": xml_type,
                "Take": 5, # Pede só 5 pra testar rápido
                "Skip": 0,
                "DataEmissaoInicio": DATA_INICIO,
                "DataEmissaoFim": DATA_FIM,
                "Downloadevent": False,
                filtro: cnpj
            }

            try:
                print(f"   Consultando como {filtro}...", end=" ")
                response = requests.post(URL_BASE, json=payload, timeout=30)
                
                print(f"[Status: {response.status_code}]")
                
                if response.status_code == 200:
                    texto = response.text
                    if len(texto) < 10:
                        print("      -> RETORNO VAZIO (A API disse 'OK', mas não achou notas)")
                    elif texto.startswith("{") or "erro" in texto.lower():
                        print(f"      -> ERRO DA API: {texto}")
                    else:
                        xmls = texto.split(',')
                        print(f"      -> SUCESSO! Encontrou {len(xmls)} notas.")
                        print(f"      -> Exemplo de conteúdo: {texto[:100]}...")
                else:
                    print(f"      -> FALHA CRÍTICA: {response.text}")

            except Exception as e:
                print(f"      -> ERRO DE SCRIPT: {e}")

if __name__ == "__main__":
    testar_conexao()