import requests
import base64
import os
import time
import re
from datetime import datetime
from src.config import SIEG_API_KEY

# --- CONFIGURAÇÃO ---
URL_BASE = f"https://api.sieg.com/BaixarXmls?api_key={SIEG_API_KEY}"

# Mapeamento Simplificado
TIPOS = {
    1: "NFe",
    2: "CTe",
    3: "NFSe",
    4: "NFCe",
    5: "CFe"
}

def sanitize_filename(name):
    return re.sub(r'[<>:"/\\|?*]', '', name).strip()

def get_folder(base_folder, tipo_num, direcao):
    """
    Cria pastas simples:
    Ex: Empresa/NFe/Saidas
    Ex: Empresa/CTe/Entradas
    """
    nome_tipo = TIPOS.get(tipo_num, f"Outros_{tipo_num}")
    
    # Cria o caminho: Base / NFe / Entradas
    caminho = os.path.join(base_folder, nome_tipo, direcao)
    os.makedirs(caminho, exist_ok=True)
    return caminho

def download_recursivo(cnpj, api_filter, pasta_destino, date_start, date_end, xml_type, log_callback):
    """
    Loop que não para até a API dizer que acabou os arquivos.
    """
    skip = 0
    total_baixado = 0
    nome_tipo = TIPOS.get(xml_type)
    
    while True:
        payload = {
            "XmlType": xml_type,
            "Take": 50,
            "Skip": skip,
            "DataEmissaoInicio": date_start,
            "DataEmissaoFim": date_end,
            "Downloadevent": True, # Garante que vem canceladas e cartas de correção
            api_filter: cnpj
        }

        try:
            response = requests.post(URL_BASE, json=payload, timeout=60)
            
            if response.status_code == 200:
                if not response.text or len(response.text) < 10:
                    break # Acabou

                xmls = response.text.split(',')
                qtd_lote = len(xmls)
                
                for i, b64 in enumerate(xmls):
                    try:
                        conteudo = base64.b64decode(b64)
                        
                        # Nome simples: TIPO_FILTER_TIMESTAMP.xml
                        # Ex: NFe_CnpjEmit_17099999.xml
                        nome_arq = f"{nome_tipo}_{api_filter}_{skip+i}_{int(time.time()*1000)}.xml"
                        
                        with open(os.path.join(pasta_destino, nome_arq), "wb") as f:
                            f.write(conteudo)
                            
                    except:
                        pass # Se der erro num arquivo, pula pro proximo pra não travar

                total_baixado += qtd_lote
                skip += 50
                
                if qtd_lote > 0:
                    log_callback(f"    -> Baixando {nome_tipo} ({api_filter}): +{qtd_lote} arquivos...")
                
                time.sleep(1) # Respiro pra API
            else:
                break
        except:
            break
            
    return total_baixado

def run_sieg_automation(company_list, output_folder, date_start, date_end, log_callback=print):
    log_callback(f"--- INICIANDO DOWNLOAD GERAL SIMPLIFICADO ---")
    log_callback(f"Período: {date_start} até {date_end}")
    
    total_geral = 0

    for company in company_list:
        name = company.get('name', 'Sem Nome')
        cnpj = company.get('cnpj')
        cnpj = re.sub(r'\D', '', str(cnpj)) 
        
        if len(cnpj) != 14:
            continue

        log_callback(f"\n>>> EMPRESA: {name}")
        
        # Pasta Raiz da Empresa
        safe_name = sanitize_filename(name)
        root = os.path.join(output_folder, f"{safe_name} - {cnpj}")
        
        count_empresa = 0
        
        # === LOOP DE TIPOS (NFe, CTe, NFSe...) ===
        for tipo in [1, 2, 3, 4, 5]:
            
            # --- 1. SAÍDAS (Emitente) ---
            pasta_saida = get_folder(root, tipo, "Saidas")
            count_empresa += download_recursivo(cnpj, "CnpjEmit", pasta_saida, date_start, date_end, tipo, log_callback)
            
            # --- 2. ENTRADAS (Tudo misturado: Destinatário, Tomador, Remetente) ---
            pasta_entrada = get_folder(root, tipo, "Entradas")
            
            # Tenta pegar como Destinatário (Compra normal)
            count_empresa += download_recursivo(cnpj, "CnpjDest", pasta_entrada, date_start, date_end, tipo, log_callback)
            
            # Tenta pegar como Tomador (Serviço/Frete)
            if tipo in [2, 3]:
                count_empresa += download_recursivo(cnpj, "CnpjTom", pasta_entrada, date_start, date_end, tipo, log_callback)
            
            # Tenta pegar como Remetente (Frete)
            if tipo == 2:
                count_empresa += download_recursivo(cnpj, "CnpjRem", pasta_entrada, date_start, date_end, tipo, log_callback)

        # Limpeza: Se a pasta ficou vazia (não baixou nada), remove ela pra não poluir
        # (Opcional, mas ajuda a não ter pastas vazias)
        for root_d, dirs, files in os.walk(root, topdown=False):
            if not files and not dirs:
                try:
                    os.rmdir(root_d)
                except:
                    pass

        log_callback(f"   Total Empresa: {count_empresa} XMLs.")
        total_geral += count_empresa

    log_callback(f"\n--- FIM. TOTAL GERAL: {total_geral} ---")