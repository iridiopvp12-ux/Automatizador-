import requests
import base64
import os
import time
import re
import json
from datetime import datetime
from src.config import SIEG_API_KEY

# --- CONFIGURAÇÃO ---
URL_BASE = f"https://api.sieg.com/BaixarXmls?api_key={SIEG_API_KEY}"

TIPOS = {1: "NFe", 2: "CTe", 3: "NFSe", 4: "NFCe", 5: "CFe"}

def sanitize_filename(name):
    return re.sub(r'[<>:"/\\|?*]', '', name).strip()

def get_folder(base_folder, tipo_num, direcao):
    nome_tipo = TIPOS.get(tipo_num, f"Tipo_{tipo_num}")
    caminho = os.path.join(base_folder, nome_tipo, direcao)
    os.makedirs(caminho, exist_ok=True)
    return caminho

def limpar_resposta_api(texto_bruto):
    """
    Remove toda a sujeira (colchetes, aspas, barras) que faz o base64 falhar.
    Retorna uma LISTA de strings limpas.
    """
    if not texto_bruto:
        return []
    
    # 1. Remove colchetes do início e fim da lista JSON
    limpo = texto_bruto.strip()
    if limpo.startswith("["):
        limpo = limpo[1:]
    if limpo.endswith("]"):
        limpo = limpo[:-1]
    
    # 2. Divide pela vírgula (que separa os arquivos)
    partes = limpo.split(',')
    
    lista_final = []
    for p in partes:
        # 3. Remove aspas e barras invertidas de cada parte
        item = p.replace('"', '').replace('\\', '').strip()
        if len(item) > 10: # Só aceita se tiver tamanho mínimo de um base64
            lista_final.append(item)
            
    return lista_final

def download_recursivo(cnpj, api_filter, pasta_destino, date_start, date_end, xml_type, modo_data, log_callback):
    skip = 0
    total_baixado = 0
    nome_tipo = TIPOS.get(xml_type)
    
    # Configura o payload
    payload_datas = {}
    if modo_data == 'Upload':
        payload_datas["DataUploadInicio"] = date_start
        payload_datas["DataUploadFim"] = date_end
    else:
        payload_datas["DataEmissaoInicio"] = date_start
        payload_datas["DataEmissaoFim"] = date_end

    while True:
        payload = {
            "XmlType": xml_type,
            "Take": 50,
            "Skip": skip,
            "Downloadevent": True,
            api_filter: cnpj,
            **payload_datas
        }

        try:
            response = requests.post(URL_BASE, json=payload, timeout=60)
            
            # 404 = Sem notas (Comum)
            if response.status_code == 404:
                break
            
            if response.status_code == 200:
                texto_resposta = response.text
                
                # Se for mensagem de erro em JSON, sai
                if "Message" in texto_resposta and "An error" in texto_resposta:
                    break

                # --- AQUI ESTÁ A CORREÇÃO ---
                # Usa a função de limpeza bruta
                xmls_limpos = limpar_resposta_api(texto_resposta)

                if not xmls_limpos:
                    break 

                qtd_lote = len(xmls_limpos)
                sucesso_lote = 0
                
                for i, b64_limpo in enumerate(xmls_limpos):
                    try:
                        # Tenta decodificar o base64 limpo
                        conteudo = base64.b64decode(b64_limpo)
                        
                        # Nome do arquivo
                        nome_arq = f"{nome_tipo}_{api_filter}_{modo_data}_{skip+i}_{int(time.time()*1000)}.xml"
                        caminho_final = os.path.join(pasta_destino, nome_arq)
                        
                        # Salva
                        if not os.path.exists(caminho_final):
                            with open(caminho_final, "wb") as f:
                                f.write(conteudo)
                        sucesso_lote += 1
                            
                    except Exception as e_decode:
                        # Se ainda der erro, mostra exatamente o pedaço que falhou pra gente ver
                        print(f"Erro decodificando (Item {i}): {e_decode}")
                        # print(f"String problemática: {b64_limpo[:50]}...") # Descomente se precisar debugar

                total_baixado += sucesso_lote
                skip += 50
                
                # Se veio menos de 50, é a última página
                if qtd_lote < 50:
                    break
                
                time.sleep(1)
            else:
                if response.status_code != 404:
                    log_callback(f"    [ERRO API] {response.status_code}")
                break
                
        except Exception as e:
            log_callback(f"    [ERRO CONEXÃO] {e}")
            break
            
    return total_baixado

def run_sieg_automation(company_list, output_folder, date_start, date_end, log_callback=print):
    log_callback(f"--- DOWNLOAD CORRIGIDO (LIMPEZA DE BASE64) ---")
    log_callback(f"Período: {date_start} até {date_end}")
    
    total_geral = 0

    for company in company_list:
        name = company.get('name', 'Sem Nome')
        cnpj = company.get('cnpj')
        cnpj = re.sub(r'\D', '', str(cnpj)) 
        
        if len(cnpj) != 14:
            continue

        log_callback(f"\n>>> EMPRESA: {name}")
        
        safe_name = sanitize_filename(name)
        root = os.path.join(output_folder, f"{safe_name} - {cnpj}")
        
        count_empresa = 0
        
        for tipo in [1, 2, 3, 4, 5]: # NFe, CTe, NFSe...
            for modo in ['Emissao', 'Upload']:
                
                # SAÍDAS
                p_saida = get_folder(root, tipo, "Saidas")
                qtd = download_recursivo(cnpj, "CnpjEmit", p_saida, date_start, date_end, tipo, modo, log_callback)
                if qtd > 0: 
                    count_empresa += qtd
                    log_callback(f"    + {qtd} {TIPOS[tipo]} (Saída)")

                # ENTRADAS
                p_entrada = get_folder(root, tipo, "Entradas")
                
                # Destinatário
                qtd = download_recursivo(cnpj, "CnpjDest", p_entrada, date_start, date_end, tipo, modo, log_callback)
                if qtd > 0: count_empresa += qtd
                
                # Tomador
                if tipo in [2, 3]:
                    qtd = download_recursivo(cnpj, "CnpjTom", p_entrada, date_start, date_end, tipo, modo, log_callback)
                    if qtd > 0: count_empresa += qtd
                
                # Remetente
                if tipo == 2:
                    qtd = download_recursivo(cnpj, "CnpjRem", p_entrada, date_start, date_end, tipo, modo, log_callback)
                    if qtd > 0: count_empresa += qtd

        if count_empresa == 0:
            log_callback("    [INFO] Nenhum arquivo encontrado.")
        else:
            log_callback(f"    Total Empresa: {count_empresa} XMLs.")
        
        total_geral += count_empresa

    log_callback(f"\n--- FIM. TOTAL GERAL: {total_geral} ---")