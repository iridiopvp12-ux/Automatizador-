import pandas as pd
import os
import xml.etree.ElementTree as ET
from src.utils.sped_parser import process_sped_file

class SmartAuditLogic:
    def __init__(self):
        # Namespaces comuns da NFe para ler o XML corretamente
        self.ns = {'nfe': 'http://www.portalfiscal.inf.br/nfe'}

    def _extract_xml_data(self, xml_folder):
        """Lê todos os XMLs da pasta e extrai dados cruciais."""
        data = []
        
        if not os.path.exists(xml_folder):
            return pd.DataFrame()

        for filename in os.listdir(xml_folder):
            if not filename.lower().endswith('.xml'): continue
            
            filepath = os.path.join(xml_folder, filename)
            try:
                tree = ET.parse(filepath)
                root = tree.getroot()
                
                # Tenta achar a tag infNFe (com ou sem namespace)
                # O namespace pode variar, então buscamos de forma genérica se falhar
                inf_nfe = root.find('.//nfe:infNFe', self.ns)
                if inf_nfe is None:
                    inf_nfe = root.find('.//infNFe') # Tenta sem namespace
                
                if inf_nfe is None: continue

                # Extração Segura
                chave = inf_nfe.attrib.get('Id', '')[3:] # Remove 'NFe' do inicio
                
                # Valores Totais
                total = inf_nfe.find('.//nfe:ICMSTot', self.ns)
                if total is None: total = inf_nfe.find('.//ICMSTot')
                
                v_prod = float(total.find('nfe:vProd', self.ns).text) if total is not None and total.find('nfe:vProd', self.ns) is not None else 0.0
                v_nf = float(total.find('nfe:vNF', self.ns).text) if total is not None and total.find('nfe:vNF', self.ns) is not None else 0.0
                v_icms = float(total.find('nfe:vICMS', self.ns).text) if total is not None and total.find('nfe:vICMS', self.ns) is not None else 0.0
                v_ipi = float(total.find('nfe:vIPI', self.ns).text) if total is not None and total.find('nfe:vIPI', self.ns) is not None else 0.0

                # Emitente (Para saber quem é)
                emit = inf_nfe.find('.//nfe:emit', self.ns)
                x_nome = emit.find('nfe:xNome', self.ns).text if emit is not None else "Desconhecido"

                data.append({
                    'CHAVE': chave,
                    'XML_VALOR_TOTAL': v_nf,
                    'XML_ICMS': v_icms,
                    'XML_IPI': v_ipi,
                    'XML_NOME': x_nome,
                    'ARQUIVO': filename
                })
            except:
                continue # Pula arquivos corrompidos
        
        return pd.DataFrame(data)

    def run_audit(self, sped_path, xml_folder):
        # 1. Ler os dados (O sistema aprende o cenário aqui)
        df_xml = self._extract_xml_data(xml_folder)
        df_sped = process_sped_file(sped_path)

        if df_xml.empty and (df_sped is None or df_sped.empty):
            return False, "Nenhum dado encontrado nem no SPED nem nos XMLs.", None

        # Padronização para cruzamento
        if not df_xml.empty:
            df_xml['CHAVE'] = df_xml['CHAVE'].astype(str).str.strip()
        
        if df_sped is not None and not df_sped.empty:
            # O sped_parser retorna 'CHV_NFE' e 'VL_DOC' etc. Vamos renomear para padronizar
            df_sped['CHAVE'] = df_sped['CHV_NFE'].astype(str).str.strip()
            df_sped = df_sped.rename(columns={
                'VL_DOC': 'SPED_VALOR_TOTAL',
                'VL_ICMS': 'SPED_ICMS',
                'VL_IPI': 'SPED_IPI',
                'NUM_NF': 'NUMERO_NOTA'
            })
            # Garantir numérico
            cols_num = ['SPED_VALOR_TOTAL', 'SPED_ICMS', 'SPED_IPI']
            for col in cols_num:
                if col in df_sped.columns:
                    df_sped[col] = pd.to_numeric(df_sped[col], errors='coerce').fillna(0.0)
        else:
            df_sped = pd.DataFrame(columns=['CHAVE', 'SPED_VALOR_TOTAL'])

        # 2. O Cruzamento Inteligente (Merge)
        # Unimos tudo pela CHAVE. Quem tem chave igual fica na mesma linha.
        df_final = pd.merge(df_sped, df_xml, on='CHAVE', how='outer', indicator=True)

        # 3. Análise Automática de Divergências
        analise = []

        for index, row in df_final.iterrows():
            status = "OK"
            detalhe = "Valores batem"
            cor = "Verde"

            # Situação 1: Falta no SPED
            if row['_merge'] == 'right_only':
                status = "ERRO"
                detalhe = "Nota existe no XML (físico) mas NÃO foi lançada no SPED."
                cor = "Vermelho"
            
            # Situação 2: Falta XML
            elif row['_merge'] == 'left_only':
                status = "ALERTA"
                detalhe = "Nota lançada no SPED mas o arquivo XML não foi encontrado na pasta."
                cor = "Amarelo"
            
            # Situação 3: Estão nos dois, vamos conferir valores
            else:
                # Tolerância de 1 centavo
                diff_valor = abs(row.get('SPED_VALOR_TOTAL', 0) - row.get('XML_VALOR_TOTAL', 0))
                diff_icms = abs(row.get('SPED_ICMS', 0) - row.get('XML_ICMS', 0))

                if diff_valor > 0.05:
                    status = "DIVERGÊNCIA"
                    detalhe = f"Valor Total diferente! SPED: {row.get('SPED_VALOR_TOTAL')} | XML: {row.get('XML_VALOR_TOTAL')}"
                    cor = "Laranja"
                elif diff_icms > 0.05:
                    status = "DIVERGÊNCIA FISCAL"
                    detalhe = f"Valor ICMS diferente! SPED: {row.get('SPED_ICMS')} | XML: {row.get('XML_ICMS')}"
                    cor = "Laranja"

            analise.append({
                "Status": status,
                "Chave": row['CHAVE'],
                "Fornecedor/Cliente": row.get('XML_NOME', row.get('NOME_PARCEIRO', '-')),
                "Detalhe do Problema": detalhe,
                "SPED Valor": row.get('SPED_VALOR_TOTAL', 0),
                "XML Valor": row.get('XML_VALOR_TOTAL', 0),
                "Arquivo": row.get('ARQUIVO', '-')
            })

        return True, "Auditoria finalizada", pd.DataFrame(analise)