import os
import json
import base64
import requests
from datetime import datetime
from urllib.parse import unquote
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# --- CONFIGURAÇÕES ---
try:
    from src.config import SIEG_API_KEY, SIEG_EMAIL, DOWNLOAD_TIMEOUT, MAX_RETRIES
except ImportError:
    # Fallback se não houver config
    SIEG_API_KEY = "z6wPFMhVt%2bubi5rPCQUr6A%3d%3d"
    SIEG_EMAIL = "ramone@massucatti.cnt.br"
    DOWNLOAD_TIMEOUT = 30
    MAX_RETRIES = 3

class SiegManager:
    def __init__(self):
        self.base_url = "https://api.sieg.com/BaixarXml"
        self.url_pdf = "https://api.sieg.com/api/Arquivos/GerarDanfeViaXml"
        
        self.api_key = unquote(SIEG_API_KEY.strip()) if SIEG_API_KEY else ""
        self.email = SIEG_EMAIL.strip() if SIEG_EMAIL else ""
        
        self.session = self._create_session()

    def _create_session(self):
        session = requests.Session()
        retries = Retry(
            total=MAX_RETRIES,
            backoff_factor=0.5,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["POST", "GET"]
        )
        session.mount("https://", HTTPAdapter(max_retries=retries))
        return session

    def _logar_erro(self, pasta_raiz, chave, mensagem):
        try:
            if not os.path.exists(pasta_raiz):
                os.makedirs(pasta_raiz, exist_ok=True)
            arquivo_log = os.path.join(pasta_raiz, "_RELATORIO_ERROS.txt")
            hora = datetime.now().strftime("%H:%M:%S")
            with open(arquivo_log, "a", encoding="utf-8") as f:
                f.write(f"[{hora}] Chave {chave}: {mensagem}\n")
        except:
            pass

    def _fetch_xml_content(self, chave_acesso):
        """Baixa o conteúdo do XML da API e retorna a string (sem salvar)."""
        if not self.api_key: return False, "API Key vazia"

        chave_acesso = chave_acesso.strip()
        xml_type = 1 
        if len(chave_acesso) == 44 and chave_acesso[20:22] == "57":
            xml_type = 2 

        params = {
            "api_key": self.api_key,
            "email": self.email,
            "xmlType": str(xml_type),
            "downloadEvent": "false"
        }
        headers = { 'Content-Type': 'application/json' }
        payload = json.dumps(chave_acesso)

        try:
            response = self.session.post(self.base_url, params=params, data=payload, headers=headers, timeout=DOWNLOAD_TIMEOUT)
            
            if response.status_code == 200:
                content = response.text.strip()
                if "xml" in content[:60].lower() or content.startswith("<") or content.startswith('"<'):
                    if content.startswith('"') and content.endswith('"'):
                        content = content[1:-1]
                    content = content.replace('\\"', '"')
                    return True, content
                else:
                    return False, f"Sieg recusou: {content[:100]}"
            elif response.status_code == 401:
                return False, "Erro 401: Permissão Negada."
            else:
                return False, f"Erro HTTP {response.status_code}"
        except Exception as e:
            return False, str(e)

    def gerar_danfe_via_xml_content(self, xml_string, nome_arquivo, output_dir):
        """Gera e salva o PDF."""
        xml_b64 = base64.b64encode(xml_string.encode('utf-8')).decode('utf-8')
        params = { "api_key": self.api_key, "email": self.email }
        headers = { 'Content-Type': 'application/json' }
        payload = { "ArquivoXml": xml_b64 }

        try:
            if not os.path.exists(output_dir):
                os.makedirs(output_dir, exist_ok=True)

            r = self.session.post(self.url_pdf, params=params, json=payload, headers=headers, timeout=60)
            
            if r.status_code == 200:
                pdf_b64 = r.text.strip().replace('"', '')
                if not pdf_b64: return False, "PDF vazio retornado"
                
                caminho_pdf = os.path.join(output_dir, f"{nome_arquivo}.pdf")
                with open(caminho_pdf, "wb") as f:
                    f.write(base64.b64decode(pdf_b64))
                return True, caminho_pdf
            else:
                return False, f"Erro API PDF: {r.status_code}"
        except Exception as e:
            return False, str(e)

    # --- MÉTODOS ANTIGOS (MANTIDOS P/ COMPATIBILIDADE) ---
    def download_xml(self, chave, output_dir):
        # Wrapper simples para manter compatibilidade com código antigo
        ok, content = self._fetch_xml_content(chave)
        if ok:
            if not os.path.exists(output_dir): os.makedirs(output_dir, exist_ok=True)
            path = os.path.join(output_dir, f"{chave}.xml")
            with open(path, "w", encoding="utf-8") as f: f.write(content)
            return True, path
        return False, content

    def download_pdf_por_chave(self, chave, output_root):
        # Chama a nova função flexível ativando os dois
        return self.download_flexible(chave, output_root, save_xml=True, save_pdf=True)

    # --- NOVO MÉTODO FLEXÍVEL ---
    def download_flexible(self, chave, output_root, save_xml=True, save_pdf=True):
        """
        Baixa e salva conforme as flags save_xml e save_pdf.
        """
        if not output_root: output_root = ""
        pasta_principal = os.path.join(output_root, "Sieg_Downloads")
        
        # 1. Baixar Conteúdo XML (Sempre necessário, mesmo se for só PDF)
        success_fetch, content_or_msg = self._fetch_xml_content(chave)
        
        if not success_fetch:
            print(f"❌ {chave}: {content_or_msg}")
            self._logar_erro(pasta_principal, chave, f"Falha Download: {content_or_msg}")
            return False, content_or_msg

        xml_content = content_or_msg
        res_final = "Sucesso"

        # 2. Salvar XML (Se solicitado)
        if save_xml:
            dir_xml = os.path.join(pasta_principal, "XML")
            os.makedirs(dir_xml, exist_ok=True)
            caminho_xml = os.path.join(dir_xml, f"{chave}.xml")
            try:
                with open(caminho_xml, "w", encoding="utf-8") as f:
                    f.write(xml_content)
            except Exception as e:
                return False, f"Erro ao salvar arquivo XML: {e}"

        # 3. Gerar e Salvar PDF (Se solicitado)
        if save_pdf:
            dir_pdf = os.path.join(pasta_principal, "PDF")
            os.makedirs(dir_pdf, exist_ok=True)
            ok_pdf, msg_pdf = self.gerar_danfe_via_xml_content(xml_content, chave, dir_pdf)
            if not ok_pdf:
                self._logar_erro(pasta_principal, chave, f"XML Ok, mas falha PDF: {msg_pdf}")
                if not save_xml: # Se era SÓ pdf e falhou, é erro total
                    return False, msg_pdf
                # Se salvou XML mas falhou PDF, consideramos sucesso parcial
                print(f"⚠️ {chave}: Falha PDF")

        return True, "Processado"