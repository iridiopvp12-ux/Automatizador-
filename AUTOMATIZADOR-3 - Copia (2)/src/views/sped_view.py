import flet as ft
import os
import threading
import time
from datetime import datetime

# --- IMPORTS OF LOGIC ---
from src.utils.sped_parser import process_sped_file
from src.utils.report_generator import generate_fiscal_report
from src.utils.sped_filter_logic import SpedFilterLogic
from src.utils.keys_extractor_logic import KeysExtractorLogic
from src.utils.sieg_manager import SiegManager
from src.utils.difal_logic import DifalLogic
from src.utils.xml_converter_logic import XMLConverterLogic
from src.utils.logger import log_action

# Automação opcional
try:
    from src.teste_sieg import run_sieg_automation
except ImportError:
    run_sieg_automation = None

class SpedView(ft.Column):
    def __init__(self, page: ft.Page):
        super().__init__()
        self.page_instance = page
        self.expand = True

        # --- Logic Instances ---
        self.filter_logic = SpedFilterLogic()
        self.keys_logic = KeysExtractorLogic()
        self.sieg_manager = SiegManager()
        self.difal_logic = DifalLogic()
        self.xml_converter_logic = XMLConverterLogic()

        # --- File Pickers Config ---
        self.open_file_picker = ft.FilePicker(on_result=self.on_open_file_result)
        self.save_file_picker = ft.FilePicker(on_result=self.on_save_file_result)
        self.folder_picker = ft.FilePicker(on_result=self.on_folder_result)

        if self.open_file_picker not in self.page_instance.overlay:
            self.page_instance.overlay.extend([
                self.open_file_picker,
                self.save_file_picker,
                self.folder_picker
            ])
        
        self.page_instance.update()

        # --- Application State ---
        self.current_action = None
        self.pending_input_path = None
        self.pending_filter_dates = None
        self.keys_found_list = []
        
        # Variáveis de Caminho
        self.unified_file_path = None
        self.unified_output_folder = None
        self.sieg_output_folder = None
        self.simple_download_folder = None

        # Caches
        self.difal_data_summary = []
        self.difal_data_details = []
        self.difal_errors_list = []
        
        # Tab Control
        self.active_tab_label = "Menu"
        self.open_tabs = ["Menu"]
        self.tab_contents = {}

        # --- Main Layout ---
        self.tabs_row = ft.Row(scroll=ft.ScrollMode.AUTO)
        self.content_area = ft.Container(expand=True, padding=20)

        self.controls = [
            ft.Container(
                content=self.tabs_row,
                border=ft.border.only(bottom=ft.BorderSide(1, ft.Colors.GREY_300))
            ),
            self.content_area
        ]

        # Initialize
        self.init_menu()
        self.render_tabs(initial=True)
        self.set_content("Menu", initial=True)

    # =========================================================================
    # NAVIGATION SYSTEM
    # =========================================================================
    def render_tabs(self, initial=False):
        self.tabs_row.controls = []
        for label in self.open_tabs:
            is_active = (label == self.active_tab_label)
            self.tabs_row.controls.append(self.create_tab_button(label, is_active))
        if not initial:
            self.tabs_row.update()

    def create_tab_button(self, label, is_active):
        color = ft.Colors.PRIMARY if is_active else ft.Colors.BLACK
        bg_color = ft.Colors.BLUE_50 if is_active else ft.Colors.TRANSPARENT
        icon = ft.Icons.MENU if label == "Menu" else ft.Icons.DESCRIPTION
        
        return ft.Container(
            padding=ft.padding.symmetric(horizontal=16, vertical=10),
            bgcolor=bg_color,
            border=ft.border.only(bottom=ft.BorderSide(2 if is_active else 0, color)),
            on_click=lambda e: self.switch_tab(label),
            ink=True,
            content=ft.Row([
                ft.Icon(icon, size=16, color=color),
                ft.Text(label, color=color, weight=ft.FontWeight.BOLD if is_active else ft.FontWeight.NORMAL),
                ft.IconButton(
                    ft.Icons.CLOSE,
                    icon_size=14,
                    icon_color=ft.Colors.GREY,
                    on_click=lambda e, l=label: self.close_tab(l),
                    visible=(label != "Menu")
                )
            ], alignment=ft.MainAxisAlignment.CENTER)
        )

    def close_tab(self, label):
        if label in self.open_tabs:
            self.open_tabs.remove(label)
            if label in self.tab_contents:
                del self.tab_contents[label]
            if self.active_tab_label == label:
                self.switch_tab("Menu")
            else:
                self.render_tabs()

    def switch_tab(self, label):
        if label != self.active_tab_label:
            self.active_tab_label = label
            self.render_tabs()
            self.set_content(label)

    def set_content(self, label, initial=False):
        if label in self.tab_contents:
            self.content_area.content = self.tab_contents[label]
            if not initial:
                self.content_area.update()

    # =========================================================================
    # MENU PRINCIPAL (COM TODOS OS CARTÕES SEPARADOS)
    # =========================================================================
    def init_menu(self):
        self.tab_contents["Menu"] = ft.Column(
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Text("Automações Fiscais", size=30, weight=ft.FontWeight.BOLD),
                ft.Text("Selecione uma ferramenta:", color=ft.Colors.GREY_600),
                ft.Divider(height=20, color=ft.Colors.TRANSPARENT),
                ft.Row(wrap=True, spacing=20, run_spacing=20, controls=[
                    
                    # 1. Download Avulso
                    self.create_card("Download Avulso", ft.Icons.DOWNLOAD_FOR_OFFLINE, "Baixar XML/PDF por Chave.", self.open_sieg_simple_tab),
                    
                    # 2. SIEG Lote
                    self.create_card("SIEG em Lote", ft.Icons.CLOUD_DOWNLOAD, "Baixar notas de múltiplas empresas.", self.open_sieg_mass_tab),
                    
                    # 3. Processo Unificado
                    self.create_card("Processo Unificado", ft.Icons.ACCOUNT_TREE, "Filtrar, Extrair e Baixar.", self.open_unified_tab),
                    
                    # 4. SPED Contribuições
                    self.create_card("SPED Contribuições", ft.Icons.TABLE_CHART, "Gerar planilha fiscal.", self.open_contrib_tab),
                    
                    # 5. Filtro Data
                    self.create_card("Filtro por Data", ft.Icons.DATE_RANGE, "Filtrar período do SPED.", self.open_filter_tab),
                    
                    # 6. Extrator
                    self.create_card("Extrator de Chaves", ft.Icons.VPN_KEY, "Extrair e Baixar XMLs.", self.open_keys_tab),
                    
                    # 7. DIFAL
                    self.create_card("Relatório DIFAL", ft.Icons.MONETIZATION_ON, "Extrair totais de DIFAL/FCP.", self.open_difal_tab),
                    
                    # 8. Conversor XML
                    self.create_card("Conversor XML", ft.Icons.TRANSFORM, "Notas XML para Excel.", self.open_xml_converter_tab),
                ])
            ]
        )

    def create_card(self, title, icon, desc, on_click):
        return ft.Card(
            elevation=2,
            content=ft.Container(
                width=280, height=180, padding=20, ink=True, on_click=on_click, border_radius=10,
                content=ft.Column([
                    ft.Icon(icon, size=40, color=ft.Colors.PRIMARY),
                    ft.Text(title, size=18, weight="bold", text_align="center"),
                    ft.Text(desc, size=14, color=ft.Colors.GREY_600, text_align="center"),
                ], alignment="center", horizontal_alignment="center")
            )
        )

    # =========================================================================
    # FILE HANDLERS
    # =========================================================================
    def request_open_file(self, action_type, extensions=None):
        self.current_action = action_type
        exts = extensions if extensions else ["txt"]
        self.open_file_picker.pick_files(allow_multiple=False, allowed_extensions=exts)

    def on_open_file_result(self, e: ft.FilePickerResultEvent):
        if not e.files: return
        file_path = e.files[0].path
        
        if self.current_action == 'contrib':
            self.contrib_path_input.value = file_path
            self.contrib_path_input.update()
        elif self.current_action == 'filter':
            self.filter_path_input.value = file_path
            self.filter_path_input.update()
        elif self.current_action == 'keys':
            self.keys_path_input.value = file_path
            self.keys_path_input.update()
        elif self.current_action == 'xml_converter':
            self.xml_converter_file_ready(file_path)
        elif self.current_action == 'unified_input':
            self.unified_file_path = file_path
            self.unified_input_field.value = file_path
            self.unified_input_field.update()

    def on_folder_result(self, e: ft.FilePickerResultEvent):
        if not e.path: return
        path = e.path

        if self.current_action == 'download_xml':
            self.run_download_thread(path)
        elif self.current_action == 'difal_folder':
            self.difal_folder_input.value = path
            self.difal_folder_input.update()
        elif self.current_action == 'unified_output':
            self.unified_output_folder = path
            self.unified_output_field.value = path
            self.unified_output_field.update()
        elif self.current_action == 'sieg_output':
            self.sieg_output_folder = path
            self.sieg_output_field.value = path
            self.sieg_output_field.update()
        elif self.current_action == 'sieg_simple_output':
            self.simple_download_folder = path
            self.simple_download_field.value = path
            self.simple_download_field.update()

    def on_save_file_result(self, e: ft.FilePickerResultEvent):
        if not e.path: return
        output_path = e.path

        if self.current_action == 'filter':
            self.run_filter_logic_thread(output_path)
        elif self.current_action == 'keys':
            self.run_keys_logic_thread(output_path)
        elif self.current_action == 'save_difal':
            sucesso, msg = self.difal_logic.gerar_excel(
                self.difal_data_summary, self.difal_data_details, 
                output_path, self.chk_detailed_report.value
            )
            self.difal_status.value = f"Salvo: {msg}" if sucesso else f"Erro: {msg}"
            self.difal_status.color = "green" if sucesso else "red"
            self.difal_status.update()

    # =========================================================================
    # ABA: DOWNLOAD AVULSO (SIEG SIMPLE)
    # =========================================================================
    def open_sieg_simple_tab(self, e):
        label = "Download Avulso"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            
            self.simple_keys_input = ft.TextField(
                label="Cole as Chaves de Acesso (uma por linha)", 
                multiline=True, min_lines=5, max_lines=10, 
                hint_text="352309..."
            )
            self.simple_download_field = ft.TextField(label="Pasta de Destino", expand=True, read_only=True)
            self.simple_chk_xml = ft.Checkbox(label="Baixar XML (Nota)", value=True)
            self.simple_chk_pdf = ft.Checkbox(label="Baixar PDF (Danfe)", value=True)
            
            self.simple_status = ft.Text("Aguardando...", color=ft.Colors.GREY)
            self.simple_progress = ft.ProgressBar(value=0)
            
            self.btn_simple_run = ft.ElevatedButton(
                "Baixar Agora", 
                icon=ft.Icons.DOWNLOAD, 
                style=ft.ButtonStyle(bgcolor=ft.Colors.GREEN, color=ft.Colors.WHITE),
                on_click=self.run_sieg_simple
            )

            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"),
                ft.Divider(),
                ft.Text("1. Insira as chaves", weight="bold"),
                self.simple_keys_input,
                ft.Container(height=10),
                
                ft.Text("2. Escolha o local", weight="bold"),
                ft.Row([
                    self.simple_download_field,
                    ft.IconButton(ft.Icons.FOLDER, on_click=lambda _: self.request_folder_simple())
                ]),
                
                ft.Text("3. O que baixar?", weight="bold"),
                ft.Row([self.simple_chk_xml, self.simple_chk_pdf]),
                
                ft.Divider(),
                ft.Row([self.btn_simple_run], alignment=ft.MainAxisAlignment.END),
                
                ft.Container(height=10),
                self.simple_status,
                self.simple_progress
            ])
        self.switch_tab(label)

    def request_folder_simple(self):
        self.current_action = 'sieg_simple_output'
        self.folder_picker.get_directory_path()

    def run_sieg_simple(self, e):
        keys_text = self.simple_keys_input.value
        dest_folder = self.simple_download_field.value
        want_xml = self.simple_chk_xml.value
        want_pdf = self.simple_chk_pdf.value

        if not keys_text or not keys_text.strip():
            self.simple_status.value = "Erro: Cole pelo menos uma chave."
            self.simple_status.update()
            return
        if not dest_folder:
            self.simple_status.value = "Erro: Selecione a pasta de destino."
            self.simple_status.update()
            return

        keys_list = [k.strip() for k in keys_text.split('\n') if len(k.strip()) == 44 and k.strip().isdigit()]
        
        if not keys_list:
            self.simple_status.value = "Erro: Nenhuma chave válida encontrada."
            self.simple_status.update()
            return

        self.btn_simple_run.disabled = True
        self.btn_simple_run.update()
        self.simple_status.value = f"Iniciando download de {len(keys_list)} notas..."
        self.simple_progress.value = 0
        self.simple_status.update()
        self.simple_progress.update()

        def task():
            suc, err = 0, 0
            total = len(keys_list)
            
            for i, chave in enumerate(keys_list):
                ok, msg = self.sieg_manager.download_flexible(
                    chave, 
                    dest_folder, 
                    save_xml=want_xml, 
                    save_pdf=want_pdf
                )
                
                if ok: suc += 1
                else: err += 1
                
                if i % 2 == 0:
                    pct = (i + 1) / total
                    self.simple_progress.value = pct
                    self.simple_status.value = f"Processando {i+1}/{total} (Ok: {suc}, Erro: {err})"
                    self.simple_status.update()
                    self.simple_progress.update()
                
                if i > 0 and i % 10 == 0: time.sleep(0.5)

            self.simple_status.value = f"Finalizado! Sucesso: {suc} | Falhas: {err}"
            self.simple_status.color = "green" if err == 0 else "orange"
            self.simple_progress.value = 1
            self.btn_simple_run.disabled = False
            
            self.simple_status.update()
            self.simple_progress.update()
            self.btn_simple_run.update()

        threading.Thread(target=task).start()

    # =========================================================================
    # TAB: SIEG MASS DOWNLOAD
    # =========================================================================
    def open_sieg_mass_tab(self, e):
        label = "SIEG em Lote"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            
            hoje = datetime.now()
            primeiro_dia = hoje.replace(day=1).strftime('%d/%m/%Y')
            ultimo_dia = hoje.strftime('%d/%m/%Y')
            
            self.sieg_input_text = ft.TextField(
                label="Lista de Empresas (Nome/Razão;CNPJ por linha)",
                multiline=True, min_lines=8, max_lines=12, text_size=12,
                hint_text="Exemplo:\nVm Contadores;12345678000199\nAutomax;98765432000188"
            )
            self.sieg_output_field = ft.TextField(label="Pasta de Destino", expand=True, read_only=True)
            self.sieg_btn_folder = ft.IconButton(ft.Icons.FOLDER, on_click=lambda _: self.request_folder_sieg())
            self.sieg_start_date = ft.TextField(label="Data Início", value=primeiro_dia, width=150)
            self.sieg_end_date = ft.TextField(label="Data Fim", value=ultimo_dia, width=150)
            self.sieg_console = ft.Column(scroll=ft.ScrollMode.AUTO, height=200)
            self.sieg_progress_ring = ft.ProgressRing(visible=False)
            self.btn_run_sieg = ft.ElevatedButton("Iniciar Download", icon=ft.Icons.CLOUD_DOWNLOAD, on_click=self.run_sieg_mass_process, style=ft.ButtonStyle(bgcolor=ft.Colors.GREEN, color=ft.Colors.WHITE))

            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"),
                ft.Text("Baixar Notas Fiscais De Várias Empresas.", color="grey"),
                ft.Divider(),
                ft.Row([ft.Text("Período:", weight="bold", size=16), self.sieg_start_date, ft.Text("até"), self.sieg_end_date]),
                ft.Container(height=10),
                self.sieg_input_text,
                ft.Row([self.sieg_output_field, self.sieg_btn_folder]),
                ft.Container(height=10),
                ft.Row([self.btn_run_sieg, self.sieg_progress_ring]),
                ft.Divider(),
                ft.Container(content=self.sieg_console, bgcolor=ft.Colors.GREY_100, padding=10, border_radius=5)
            ])
        self.switch_tab(label)

    def request_folder_sieg(self):
        self.current_action = 'sieg_output'
        self.folder_picker.get_directory_path()

    def log_sieg(self, msg):
        self.sieg_console.controls.append(ft.Text(f"> {msg}", font_family="Consolas", size=12))
        self.sieg_console.update()

    def run_sieg_mass_process(self, e):
        raw_text = self.sieg_input_text.value
        output_folder = self.sieg_output_field.value
        str_ini = self.sieg_start_date.value
        str_fim = self.sieg_end_date.value
        
        if not raw_text or not raw_text.strip():
            self.log_sieg("Erro: A lista de empresas está vazia.")
            return
        if not output_folder:
            self.log_sieg("Erro: Selecione uma pasta de destino.")
            return

        try:
            d_ini_obj = datetime.strptime(str_ini, "%d/%m/%Y")
            d_fim_obj = datetime.strptime(str_fim, "%d/%m/%Y")
            api_date_start = d_ini_obj.strftime("%Y-%m-%d")
            api_date_end = d_fim_obj.strftime("%Y-%m-%d")
        except ValueError:
            self.log_sieg("Erro: Data inválida. Use DD/MM/AAAA.")
            return

        company_list = []
        for line in raw_text.split('\n'):
            if ';' in line:
                parts = line.split(';')
                if len(parts) >= 2:
                    company_list.append({'name': parts[0].strip(), 'cnpj': parts[1].strip()})
        
        if not company_list:
            self.log_sieg("Erro: Nenhuma empresa válida encontrada.")
            return

        self.btn_run_sieg.disabled = True
        self.sieg_progress_ring.visible = True
        self.btn_run_sieg.update()
        self.sieg_progress_ring.update()
        self.sieg_console.controls.clear()

        def task():
            if run_sieg_automation:
                run_sieg_automation(company_list, output_folder, api_date_start, api_date_end, log_callback=self.log_sieg)
            else:
                self.log_sieg("Erro: Automação não encontrada.")
            self.btn_run_sieg.disabled = False
            self.sieg_progress_ring.visible = False
            self.btn_run_sieg.update()
            self.sieg_progress_ring.update()
        threading.Thread(target=task).start()

    # =========================================================================
    # TAB: PROCESSO UNIFICADO
    # =========================================================================
    def open_unified_tab(self, e):
        label = "Processo Unificado"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            self.unified_input_field = ft.TextField(label="Arquivo SPED Original", expand=True)
            self.unified_output_field = ft.TextField(label="Pasta de Destino", expand=True)
            self.chk_uni_filter = ft.Checkbox(label="1. Filtrar SPED por Período", value=True, on_change=self.toggle_unified_dates)
            self.chk_uni_extract = ft.Checkbox(label="2. Gerar arquivo de chaves (.txt)", value=True)
            self.chk_uni_download = ft.Checkbox(label="3. Baixar XMLs na Sieg automaticamente", value=True)
            self.uni_start_date = ft.TextField(label="Início (DDMMAAAA)", width=150, hint_text="01012025")
            self.uni_end_date = ft.TextField(label="Fim (DDMMAAAA)", width=150, hint_text="31012025")
            self.uni_date_row = ft.Row([self.uni_start_date, self.uni_end_date], visible=True)
            self.uni_status = ft.Text("Configure o processo e clique em iniciar.", color=ft.Colors.GREY)
            self.uni_progress = ft.ProgressBar(value=0)
            self.uni_log_console = ft.Column(scroll=ft.ScrollMode.AUTO)
            
            self.btn_run_unified = ft.ElevatedButton("Iniciar Processo Completo", icon=ft.Icons.ROCKET_LAUNCH, style=ft.ButtonStyle(bgcolor=ft.Colors.BLUE, color=ft.Colors.WHITE), on_click=self.run_unified_process)

            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"), ft.Divider(),
                ft.Row([self.unified_input_field, ft.IconButton(ft.Icons.FOLDER_OPEN, on_click=lambda _: self.request_open_file('unified_input'))]),
                ft.Row([self.unified_output_field, ft.IconButton(ft.Icons.FOLDER, on_click=lambda _: self.request_folder_unified())]),
                ft.Divider(),
                ft.Row([self.chk_uni_filter, self.chk_uni_extract, self.chk_uni_download]),
                self.uni_date_row,
                ft.Container(height=10),
                ft.Row([self.btn_run_unified], alignment=ft.MainAxisAlignment.END),
                ft.Divider(),
                self.uni_status, self.uni_progress,
                ft.Container(content=self.uni_log_console, height=200, bgcolor=ft.Colors.GREY_100, padding=10, border_radius=5)
            ])
        self.switch_tab(label)

    def request_folder_unified(self):
        self.current_action = 'unified_output'
        self.folder_picker.get_directory_path()

    def toggle_unified_dates(self, e):
        self.uni_date_row.visible = self.chk_uni_filter.value
        self.uni_date_row.update()

    def uni_log(self, msg, color="black"):
        self.uni_log_console.controls.append(ft.Text(f"> {msg}", color=color, size=12, font_family="Consolas"))
        self.uni_log_console.update()
        log_action(f"[Unified] {msg}")

    def run_unified_process(self, e):
        if not self.unified_input_field.value or not os.path.exists(self.unified_input_field.value):
            self.uni_log("Erro: Selecione um arquivo SPED válido.", "red")
            return
        if not self.unified_output_field.value:
            self.uni_log("Erro: Selecione uma pasta de destino.", "red")
            return

        self.btn_run_unified.disabled = True
        self.btn_run_unified.update()
        self.uni_progress.value = None
        self.uni_progress.update()
        self.uni_log("--- Iniciando Processo Unificado ---", "blue")

        input_file = self.unified_input_field.value
        output_folder = self.unified_output_field.value
        do_filter = self.chk_uni_filter.value
        do_extract = self.chk_uni_extract.value
        do_download = self.chk_uni_download.value
        
        date_ini, date_fim = None, None
        if do_filter:
            try:
                date_ini = datetime.strptime(self.uni_start_date.value, "%d%m%Y").date()
                date_fim = datetime.strptime(self.uni_end_date.value, "%d%m%Y").date()
            except:
                self.uni_log("Erro: Datas inválidas.", "red")
                self.end_unified_process()
                return

        def task():
            current_sped_path = input_file
            
            # 1. FILTER
            if do_filter:
                self.uni_log(f"1. Filtrando registros...", "blue")
                nome_arquivo = f"SPED_FILTRADO_{date_ini.strftime('%d%m')}.txt"
                filtered_path = os.path.join(output_folder, nome_arquivo)
                success, msg = self.filter_logic.filter_sped_by_date(input_file, filtered_path, date_ini, date_fim, lambda x: None)
                if success:
                    self.uni_log(f"Filtrado: {nome_arquivo}", "green")
                    current_sped_path = filtered_path
                else:
                    self.uni_log(f"Falha no filtro: {msg}", "red")
                    self.end_unified_process()
                    return

            # 2. EXTRACT
            keys_list = []
            if do_extract or do_download:
                self.uni_log(f"2. Lendo chaves...", "blue")
                keys_out = os.path.join(output_folder, "CHAVES_EXTRAIDAS.txt") if do_extract else None
                success, msg, keys_list = self.keys_logic.extract_keys(current_sped_path, keys_out)
                
                if success:
                    self.uni_log(f"Chaves encontradas: {len(keys_list)}", "green")
                else:
                    self.uni_log(f"Erro ao ler chaves: {msg}", "red")

            # 3. DOWNLOAD
            if do_download:
                if not keys_list:
                    self.uni_log("Aviso: Nenhuma chave para baixar.", "orange")
                else:
                    self.uni_log(f"3. Iniciando download...", "blue")
                    sucesso_cnt, erro_cnt = 0, 0
                    for i, chave in enumerate(keys_list):
                        if i % 5 == 0:
                            self.uni_status.value = f"Baixando {i+1}/{len(keys_list)}..."
                            self.uni_status.update()
                        
                        # Unificado baixa TUDO por padrão
                        ok, _ = self.sieg_manager.download_flexible(chave, output_folder, save_xml=True, save_pdf=True)
                        if ok: sucesso_cnt += 1
                        else: erro_cnt += 1
                    
                    self.uni_log(f"Fim Download! Sucesso: {sucesso_cnt} | Erro: {erro_cnt}", "green")

            self.uni_log("--- FIM DO PROCESSO ---", "blue")
            self.end_unified_process()

        threading.Thread(target=task).start()

    def end_unified_process(self):
        self.uni_progress.value = 0
        self.uni_progress.update()
        self.btn_run_unified.disabled = False
        self.btn_run_unified.update()
        self.uni_status.value = "Concluído."
        self.uni_status.update()

    # =========================================================================
    # OUTRAS TABS
    # =========================================================================
    def open_filter_tab(self, e):
        label = "Filtro por Data"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            self.filter_path_input = ft.TextField(label="Arquivo SPED Original", width=400)
            self.start_date_input = ft.TextField(label="Início (DDMMAAAA)", width=150, hint_text="01012025")
            self.end_date_input = ft.TextField(label="Fim (DDMMAAAA)", width=150, hint_text="31012025")
            self.filter_status = ft.Text("Aguardando...", color=ft.Colors.GREY)
            self.filter_progress = ft.ProgressBar(width=400, value=0)
            
            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"), ft.Divider(),
                ft.Row([self.filter_path_input, ft.IconButton(ft.Icons.FOLDER_OPEN, on_click=lambda _: self.request_open_file('filter'))]),
                ft.Row([self.start_date_input, self.end_date_input]),
                ft.ElevatedButton("Filtrar e Salvar", icon=ft.Icons.SAVE, on_click=self.pre_process_filter),
                ft.Divider(), self.filter_status, self.filter_progress
            ])
        self.switch_tab(label)

    def pre_process_filter(self, e):
        if not self.filter_path_input.value: return
        try:
            d_ini = datetime.strptime(self.start_date_input.value, "%d%m%Y").date()
            d_fim = datetime.strptime(self.end_date_input.value, "%d%m%Y").date()
            self.pending_filter_dates = (d_ini, d_fim)
            self.pending_input_path = self.filter_path_input.value
            self.current_action = 'filter'
            self.save_file_picker.save_file(dialog_title="Salvar SPED Filtrado", file_name=f"SPED_FILTRADO.txt")
        except: 
            self.filter_status.value = "Data inválida."
            self.filter_status.update()

    def run_filter_logic_thread(self, output_path):
        d_ini, d_fim = self.pending_filter_dates
        def task():
            success, msg = self.filter_logic.filter_sped_by_date(self.pending_input_path, output_path, d_ini, d_fim)
            self.filter_status.value = msg
            self.filter_status.update()
        threading.Thread(target=task).start()

    def open_contrib_tab(self, e):
        label = "SPED Contribuições"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            self.contrib_status = ft.Text("Aguardando...", color=ft.Colors.GREY)
            self.contrib_path_input = ft.TextField(label="Arquivo SPED", width=400)
            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"), ft.Divider(),
                ft.Row([self.contrib_path_input, ft.IconButton(ft.Icons.FOLDER_OPEN, on_click=lambda _: self.request_open_file('contrib')),
                        ft.ElevatedButton("Gerar Excel", on_click=self.process_contrib)]),
                self.contrib_status
            ])
        self.switch_tab(label)

    def process_contrib(self, e):
        fp = self.contrib_path_input.value
        if not fp: return
        self.contrib_status.value = "Processando..."
        self.contrib_status.update()
        def task():
            try:
                df = process_sped_file(fp)
                out = os.path.join(os.path.dirname(fp), f"RELATORIO_{os.path.basename(fp)}.xlsx")
                generate_fiscal_report(df, out)
                self.contrib_status.value = f"Salvo: {out}"
            except Exception as ex:
                self.contrib_status.value = f"Erro: {ex}"
            self.contrib_status.update()
        threading.Thread(target=task).start()

    def open_keys_tab(self, e):
        label = "Extrator de Chaves"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            self.keys_path_input = ft.TextField(label="Arquivo SPED", width=400)
            self.keys_status = ft.Text("Aguardando...", color=ft.Colors.GREY)
            self.keys_progress = ft.ProgressBar(width=400, value=0)
            self.btn_download_sieg = ft.ElevatedButton("Baixar XMLs", on_click=self.request_download_folder, disabled=True)
            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"), ft.Divider(),
                ft.Row([self.keys_path_input, ft.IconButton(ft.Icons.FOLDER_OPEN, on_click=lambda _: self.request_open_file('keys'))]),
                ft.Row([ft.ElevatedButton("Extrair Chaves", on_click=self.pre_process_keys), self.btn_download_sieg]),
                ft.Divider(), self.keys_status, self.keys_progress
            ])
        self.switch_tab(label)

    def pre_process_keys(self, e):
        if not self.keys_path_input.value: return
        self.pending_input_path = self.keys_path_input.value
        self.current_action = 'keys'
        self.save_file_picker.save_file(dialog_title="Salvar Chaves", file_name="CHAVES.txt")

    def run_keys_logic_thread(self, output_path):
        def task():
            success, msg, keys = self.keys_logic.extract_keys(self.pending_input_path, output_path)
            self.keys_status.value = msg
            if success:
                self.keys_found_list = keys
                self.btn_download_sieg.disabled = False
                self.btn_download_sieg.update()
            self.keys_status.update()
        threading.Thread(target=task).start()

    def request_download_folder(self, e):
        self.current_action = 'download_xml'
        self.folder_picker.get_directory_path()

    def run_download_thread(self, download_dir):
        def task():
            self.keys_status.value = "Baixando..."
            self.keys_status.update()
            suc, err = 0, 0
            for k in self.keys_found_list:
                ok, _ = self.sieg_manager.download_flexible(k, download_dir, save_xml=True, save_pdf=True)
                if ok: suc += 1
                else: err += 1
            self.keys_status.value = f"Fim. Sucesso: {suc}, Erros: {err}"
            self.keys_status.update()
        threading.Thread(target=task).start()

    # =========================================================================
    # DIFAL (COM A CORREÇÃO DO BOTÃO)
    # =========================================================================
    def open_difal_tab(self, e):
        label = "Relatório DIFAL"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            self.difal_folder_input = ft.TextField(label="Pasta XMLs", width=400)
            self.difal_status = ft.Text("Selecione pasta", color=ft.Colors.GREY)
            self.chk_detailed_report = ft.Checkbox(label="Detalhado", value=False)
            
            # --- CORREÇÃO AQUI: self.request_save_difal ---
            self.btn_save_difal = ft.ElevatedButton("Salvar", on_click=self.request_save_difal, disabled=True)
            
            self.difal_table = ft.DataTable(columns=[ft.DataColumn(ft.Text("UF")), ft.DataColumn(ft.Text("DIFAL")), ft.DataColumn(ft.Text("FCP"))])
            self.tab_contents[label] = ft.Column([
                ft.Text(label, size=24, weight="bold"), ft.Divider(),
                ft.Row([self.difal_folder_input, ft.IconButton(ft.Icons.FOLDER, on_click=lambda _: self.request_folder_difal()), ft.ElevatedButton("Calcular", on_click=self.process_difal)]),
                self.chk_detailed_report, self.btn_save_difal, self.difal_status, 
                ft.Container(content=ft.Column([self.difal_table], scroll=ft.ScrollMode.AUTO), height=300)
            ])
        self.switch_tab(label)

    def request_folder_difal(self):
        self.current_action = 'difal_folder'
        self.folder_picker.get_directory_path()

    def process_difal(self, e):
        if not self.difal_folder_input.value: return
        self.difal_status.value = "Calculando..."
        self.difal_status.update()
        def task():
            suc, msg, res, det, err = self.difal_logic.calcular_difal_por_pasta(self.difal_folder_input.value)
            if suc:
                self.difal_data_summary = res
                self.difal_data_details = det
                self.difal_table.rows.clear()
                for i in res:
                    self.difal_table.rows.append(ft.DataRow(cells=[ft.DataCell(ft.Text(i['UF'])), ft.DataCell(ft.Text(str(i['DIFAL']))), ft.DataCell(ft.Text(str(i['FCP'])))]))
                self.btn_save_difal.disabled = False
                self.btn_save_difal.update()
                self.difal_table.update()
                self.difal_status.value = "Sucesso!"
            else:
                self.difal_status.value = f"Erro: {msg}"
            self.difal_status.update()
        threading.Thread(target=task).start()

    def request_save_difal(self, e):
        self.current_action = 'save_difal'
        self.save_file_picker.save_file(dialog_title="Salvar DIFAL", file_name="RELATORIO_DIFAL.xlsx")

    # =========================================================================
    # CONVERSOR XML (COM AS CORREÇÕES DE HANDLER)
    # =========================================================================
    def open_xml_converter_tab(self, e):
        label = "Conversor XML"
        if label not in self.open_tabs:
            self.open_tabs.append(label)
            self.xml_status_card = ft.Container(content=ft.Text("Selecione XML"), padding=20, on_click=lambda _: self.request_open_file('xml_converter', extensions=["xml"]))
            self.btn_process_xml = ft.ElevatedButton("Processar", on_click=self.process_xml_conversion, disabled=True)
            self.xml_log_console = ft.Column()
            self.tab_contents[label] = ft.Column([ft.Text(label, size=24, weight="bold"), self.xml_status_card, self.btn_process_xml, self.xml_log_console])
        self.switch_tab(label)

    def xml_converter_file_ready(self, file_path):
        self.pending_input_path = file_path
        self.btn_process_xml.disabled = False
        self.btn_process_xml.update()

    def process_xml_conversion(self, e):
        if not self.pending_input_path: return
        self.btn_process_xml.disabled = True
        self.btn_process_xml.update()
        def task():
            suc, msg = self.xml_converter_logic.process_xml(self.pending_input_path)
            if suc:
                out = self.pending_input_path.replace(".xml", "_Relatorio.xlsx")
                self.xml_converter_logic.save_to_excel(out)
                self.page_instance.open(ft.SnackBar(ft.Text(f"Salvo: {out}"), bgcolor="green"))
            self.btn_process_xml.disabled = False
            self.btn_process_xml.update()
        threading.Thread(target=task).start()