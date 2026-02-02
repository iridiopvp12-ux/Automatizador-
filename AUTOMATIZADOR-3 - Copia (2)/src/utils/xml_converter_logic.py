import pandas as pd
import xml.etree.ElementTree as ET
import os
import re
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter

class XMLConverterLogic:
    def __init__(self):
        self.data_matriz = []
        self.data_filial = []

    def _get_text(self, element, tag, default=""):
        if element is None:
            return default
        found = element.find(f".//{tag}")
        return found.text if found is not None else default

    def _extract_base_inss(self, discriminacao):
        """
        Tenta encontrar a base de cálculo do INSS no texto de observações.
        Procura por padrões flexíveis.
        """
        if not discriminacao:
            return 0.0
        
        # Limpa o texto (remove quebras de linha estranhas)
        text_clean = discriminacao.replace('\n', ' ').replace('\r', ' ')
        
        # Lista de padrões regex para tentar capturar (do mais específico ao mais genérico)
        patterns = [
            # Padrão 1: "Base de Calculo do INSS: R$ 1.000,00" (com ou sem dois pontos)
            r'Base.*?Calculo.*?INSS.*?(?:R\$)?\s*([\d\.]+,\d{2})',
            # Padrão 2: "BC INSS: 1.000,00"
            r'BC.*?INSS.*?(?:R\$)?\s*([\d\.]+,\d{2})',
            # Padrão 3: "Base INSS: 1.000,00"
            r'Base.*?INSS.*?(?:R\$)?\s*([\d\.]+,\d{2})'
        ]

        for pat in patterns:
            match = re.search(pat, text_clean, re.IGNORECASE)
            if match:
                valor_str = match.group(1).replace('.', '').replace(',', '.')
                try:
                    return float(valor_str)
                except:
                    continue # Tenta o próximo padrão se falhar a conversão
        
        return 0.0

    def process_xml(self, file_path):
        self.data_matriz = []
        self.data_filial = []
        
        try:
            tree = ET.parse(file_path)
            root = tree.getroot()
            
            notas = root.findall(".//CompNfse")
            if not notas:
                notas = root.findall(".//Nfse")

            for comp in notas:
                nfse = comp.find(".//InfNfse")
                if nfse is None: continue

                # 1. Dados Básicos
                numero_nf = self._get_text(nfse, "Numero")
                try: numero_nf = int(numero_nf)
                except: pass

                status_cod = self._get_text(comp, "Status") 
                if not status_cod: status_cod = self._get_text(nfse, "Status")
                
                status_desc = "NORMAL"
                if status_cod == "2": status_desc = "CANCELADA"
                if comp.find(".//NfseSubstituicao") is not None: status_desc = "SUBSTITUIDA"

                cnpj_prestador = self._get_text(nfse, "Prestador//Cnpj")
                destinatario = self._get_text(nfse, "TomadorServico//RazaoSocial")
                
                valores = nfse.find(".//Valores")
                servico_vals = nfse.find(".//Servico//Valores")
                node_valores = valores if valores is not None else servico_vals
                
                val_total = float(self._get_text(node_valores, "ValorServicos", "0"))
                val_inss = float(self._get_text(node_valores, "ValorInss", "0"))
                val_ir = float(self._get_text(node_valores, "ValorIr", "0"))
                val_csll = float(self._get_text(node_valores, "ValorCsll", "0"))
                val_cofins = float(self._get_text(node_valores, "ValorCofins", "0"))
                val_pis = float(self._get_text(node_valores, "ValorPis", "0"))
                val_iss = float(self._get_text(node_valores, "ValorIss", "0"))
                iss_retido_indicador = self._get_text(nfse, "IssRetido")

                iss_retido_val = val_iss if iss_retido_indicador == "1" else 0.0
                iss_normal_val = val_iss if iss_retido_indicador != "1" else 0.0

                # Valor Líquido
                val_liquido = float(self._get_text(nfse, "ValoresNfse//ValorLiquidoNfse", "0"))
                if val_liquido == 0 and val_total > 0:
                    val_liquido = val_total - (val_pis + val_cofins + val_inss + val_ir + val_csll + iss_retido_val)

                # Busca Base INSS (Agora mais robusta)
                infos = self._get_text(nfse, "InformacoesComplementares")
                discriminacao = self._get_text(nfse, "Discriminacao")
                texto_completo = f"{infos} {discriminacao}"
                
                base_inss = self._extract_base_inss(texto_completo)

                # Se cancelada, zera tudo
                if status_desc == "CANCELADA":
                    val_total = 0.0
                    val_inss = 0.0
                    val_ir = 0.0
                    val_csll = 0.0
                    val_cofins = 0.0
                    val_pis = 0.0
                    iss_retido_val = 0.0
                    iss_normal_val = 0.0
                    base_inss = 0.0
                    val_liquido = 0.0
                    destinatario = "CANCELADA"

                row = {
                    "Nº NF": numero_nf,
                    "DESTINATÁRIO": destinatario,
                    "VALOR TOTAL": val_total,
                    "Base INSS": base_inss,
                    "INSS": val_inss,
                    "IRRF": val_ir,
                    "CSLL": val_csll,
                    "COFINS": val_cofins,
                    "PIS": val_pis,
                    "ISS RETIDO": iss_retido_val,
                    "ISS NORMAL": iss_normal_val,
                    "VALOR LÍQUIDO": val_liquido,
                    "_status": status_desc
                }

                if cnpj_prestador.endswith("000150") or cnpj_prestador.endswith("0001"): 
                    self.data_matriz.append(row)
                else:
                    self.data_filial.append(row)

            return True, f"Processado: {len(self.data_matriz)} Matriz, {len(self.data_filial)} Filial."

        except Exception as e:
            return False, f"Erro crítico ao ler XML: {str(e)}"

    def _format_sheet(self, writer, sheet_name, data):
        if not data:
            pd.DataFrame(["Sem dados"]).to_excel(writer, sheet_name=sheet_name, index=False)
            return

        df = pd.DataFrame(data)
        
        if "Nº NF" in df.columns:
            df.sort_values(by="Nº NF", inplace=True)

        if "_status" in df.columns:
            df = df.drop(columns=["_status"])

        numeric_cols = ["VALOR TOTAL", "Base INSS", "INSS", "IRRF", "CSLL", "COFINS", "PIS", "ISS RETIDO", "ISS NORMAL", "VALOR LÍQUIDO"]
        
        totals = df[numeric_cols].sum()
        total_row = {col: totals[col] if col in numeric_cols else "" for col in df.columns}
        total_row["Nº NF"] = "TOTAIS"
        
        df_final = pd.concat([df, pd.DataFrame([total_row])], ignore_index=True)

        df_final.to_excel(writer, sheet_name=sheet_name, index=False, startrow=1)

        ws = writer.sheets[sheet_name]
        
        # Estilos
        ws['A1'] = f"COZIVIP {sheet_name.upper()} - Planilha de retenções em NFS Prestado"
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(df.columns))
        cell_title = ws['A1']
        cell_title.font = Font(bold=True, size=12, color="000000")
        cell_title.fill = PatternFill(start_color="B4C6E7", end_color="B4C6E7", fill_type="solid")
        cell_title.alignment = Alignment(horizontal="center", vertical="center")
        
        thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))
        header_fill = PatternFill(start_color="B4C6E7", end_color="B4C6E7", fill_type="solid")
        total_fill = PatternFill(start_color="8EA9DB", end_color="8EA9DB", fill_type="solid")
        
        for cell in ws[2]:
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")
            cell.border = thin_border

        last_row = ws.max_row
        last_col = ws.max_column
        
        for row in ws.iter_rows(min_row=3, max_row=last_row, min_col=1, max_col=last_col):
            for cell in row:
                cell.border = thin_border
                if cell.col_idx >= 3: 
                    cell.number_format = '#,##0.00'
        
        for cell in ws[last_row]:
            cell.font = Font(bold=True)
            cell.fill = total_fill
            cell.border = thin_border
            if cell.col_idx >= 3:
                cell.number_format = '#,##0.00'

        for column_cells in ws.columns:
            length = max(len(str(cell.value) if cell.value else "") for cell in column_cells)
            ws.column_dimensions[get_column_letter(column_cells[0].column)].width = length + 2

    def save_to_excel(self, output_path):
        try:
            with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
                self._format_sheet(writer, 'Matriz', self.data_matriz)
                self._format_sheet(writer, 'Filial', self.data_filial)
            
            return True, f"Planilha salva e formatada com sucesso."
        except Exception as e:
            return False, f"Erro ao salvar arquivo: {str(e)}"