import flet as ft
import os
import datetime
import glob
import subprocess
import shutil
from datetime import date, timedelta

# Import do banco de dados (ajuste se necessário)
try:
    from src.utils.database import get_total_users
except ImportError:
    def get_total_users(): return 0

class DashboardView(ft.Column):
    def __init__(self):
        super().__init__()
        self.expand = True
        self.scroll = None # Importante: Sem scroll na página principal para a tabela expandir

        self.all_logs_data = []

        # --- CABEÇALHO ---
        self.last_updated = ft.Text("Atualizado: -", size=12, color=ft.Colors.GREY)
        
        # --- CARDS DE ESTATÍSTICA ---
        self.stats_row = ft.Row(wrap=True, spacing=20)

        # --- GRÁFICO NATIVO (FLET BAR CHART) ---
        # Substitui o container vazio por um Chart robusto
        self.chart = ft.BarChart(
            bar_groups=[],
            bottom_axis=ft.ChartAxis(labels=[]),
            left_axis=ft.ChartAxis(labels_size=40),
            border=ft.border.all(1, ft.Colors.GREY_200),
            horizontal_grid_lines=ft.ChartGridLines(color=ft.Colors.GREY_50),
            tooltip_bgcolor=ft.Colors.BLUE_GREY,
            max_y=10, # Valor inicial provisório
            interactive=True,
            expand=True
        )

        self.chart_container = ft.Container(
            content=self.chart,
            padding=20,
            bgcolor=ft.Colors.WHITE,
            border_radius=10,
            border=ft.border.all(1, ft.Colors.GREY_300),
            height=250 # Altura fixa para o gráfico
        )

        # --- FILTRO DE AUDITORIA ---
        self.search_field = ft.TextField(
            label="Pesquisar Auditoria (Usuário, Ação, Arquivo...)",
            prefix_icon=ft.Icons.SEARCH,
            height=40,
            text_size=14,
            content_padding=10,
            border_radius=8,
            on_change=self.filter_logs,
            expand=True
        )

        # --- TABELA DE LOGS ---
        self.log_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Data/Hora")),
                ft.DataColumn(ft.Text("Usuário")),
                ft.DataColumn(ft.Text("Descrição da Atividade")),
                ft.DataColumn(ft.Text("Detalhes")),
            ],
            rows=[],
            heading_row_color=ft.Colors.BLUE_50,
            vertical_lines=ft.border.BorderSide(1, ft.Colors.GREY_100),
            horizontal_lines=ft.border.BorderSide(1, ft.Colors.GREY_100),
            column_spacing=20,
            data_row_max_height=float("inf"), # Permite quebra de linha no texto
        )

        self.table_container = ft.Container(
            content=ft.Column(
                [self.log_table], 
                scroll=ft.ScrollMode.AUTO, 
                expand=True
            ),
            border=ft.border.all(1, ft.Colors.GREY_300),
            border_radius=10,
            bgcolor=ft.Colors.WHITE,
            padding=0,
            expand=True 
        )

        # --- LAYOUT FINAL ---
        self.controls = [
            ft.Container(padding=10, content=ft.Row([
                ft.Text("Painel de Auditoria", size=28, weight="bold"),
                ft.Row([
                    self.last_updated,
                    ft.IconButton(ft.Icons.REFRESH, on_click=self.refresh_data, tooltip="Recarregar"),
                    ft.ElevatedButton("Limpar Logs", on_click=self.open_clear_logs_dialog, bgcolor=ft.Colors.RED_ACCENT, icon=ft.Icons.DELETE, color="white")
                ])
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)),
            
            ft.Divider(height=1),

            ft.Container(content=self.stats_row, padding=10),

            ft.Container(padding=ft.padding.symmetric(horizontal=10), content=ft.Column([
                ft.Text("Volume de Atividades (7 dias)", weight="bold", size=16),
                self.chart_container,
            ])),
            
            ft.Container(height=10),

            ft.Container(
                padding=ft.padding.symmetric(horizontal=10), 
                expand=True,
                content=ft.Column([
                    ft.Row([ft.Text("Registro Detalhado", size=20, weight="bold")]),
                    ft.Row([self.search_field]),
                    self.table_container
                ], expand=True)
            )
        ]

    def did_mount(self):
        self.refresh_data(None)

    def refresh_data(self, e):
        """Lógica de Atualização"""
        # Estatísticas
        total_users = get_total_users()
        sessions_today = self.count_sessions_today()
        prev_day = (date.today() - timedelta(days=1)).strftime("%Y%m%d")
        prev_count = self._count_sessions_by_date_str(prev_day)

        self.stats_row.controls = [
            self.build_stat_card("Usuários Totais", str(total_users), ft.Icons.PEOPLE, ft.Colors.BLUE),
            self.build_stat_card("Sessões Hoje", str(sessions_today), ft.Icons.ACCESS_TIME, ft.Colors.ORANGE, delta=self._calc_delta(prev_count, sessions_today)),
            self.build_stat_card("Status Sistema", "Ativo", ft.Icons.CLOUD_DONE, ft.Colors.GREEN),
        ]

        # Carregar Logs
        self.load_logs_data()
        self.render_table()

        # Atualizar Gráfico Nativo
        try:
            days, counts = self._sessions_last_7_days()
            self._update_native_chart(days, counts)
        except Exception as ex:
            print(f"Erro no gráfico: {ex}")

        self.last_updated.value = f"Atualizado: {datetime.datetime.now().strftime('%H:%M:%S')}"
        self.update()

    # --- Lógica do Gráfico Nativo ---
    def _update_native_chart(self, labels, counts):
        if not counts: return
        
        max_val = max(counts) + 2 # Margem superior
        self.chart.max_y = max_val
        
        new_groups = []
        for i, (label, count) in enumerate(zip(labels, counts)):
            new_groups.append(
                ft.BarChartGroup(
                    x=i,
                    bar_rods=[
                        ft.BarChartRod(
                            from_y=0,
                            to_y=count,
                            width=25,
                            color=ft.Colors.BLUE_400 if i < 6 else ft.Colors.BLUE_700, # Destaque para hoje
                            tooltip=f"{label}\n{count} ações",
                            border_radius=4,
                        )
                    ]
                )
            )
        
        self.chart.bar_groups = new_groups
        self.chart.bottom_axis.labels = [
            ft.ChartAxisLabel(value=i, label=ft.Text(lbl, size=10, weight="bold")) for i, lbl in enumerate(labels)
        ]
        self.chart.update()

    # --- Lógica de Auditoria ---
    def load_logs_data(self):
        self.all_logs_data = []
        log_dir = "logs"
        if not os.path.exists(log_dir): return

        files = glob.glob(os.path.join(log_dir, "*.txt"))
        files.sort(key=os.path.getmtime, reverse=True)

        for fpath in files[:100]: # Top 100 mais recentes
            fname = os.path.basename(fpath)
            
            # Tenta pegar usuário do nome do arquivo
            user = "Desconhecido"
            parts = fname.split('_')
            if len(parts) > 1: user = parts[1]

            # Data/Hora do arquivo
            mtime = os.path.getmtime(fpath)
            dt_str = datetime.datetime.fromtimestamp(mtime).strftime("%d/%m/%Y %H:%M")

            # Lê a última linha do arquivo (para resumo)
            last_line = "Iniciou sessão"
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    lines = [l.strip() for l in f if l.strip()]
                    if lines: 
                        # Pega a última linha real
                        for l in reversed(lines):
                            if "Session started" not in l:
                                last_line = l
                                break
            except: pass

            # Limita tamanho do resumo
            short_desc = (last_line[:60] + '...') if len(last_line) > 60 else last_line

            self.all_logs_data.append({
                "path": fpath,
                "date": dt_str,
                "user": user,
                "action": short_desc,
                "full_text": last_line 
            })

    def filter_logs(self, e):
        term = self.search_field.value.lower()
        self.render_table(filter_term=term)

    def render_table(self, filter_term=""):
        self.log_table.rows = []
        for item in self.all_logs_data:
            # Filtro simples
            search_str = f"{item['date']} {item['user']} {item['full_text']}".lower()
            if filter_term and filter_term not in search_str:
                continue

            btn_details = ft.IconButton(
                icon=ft.Icons.VISIBILITY,
                icon_color=ft.Colors.BLUE,
                tooltip="Ver histórico completo",
                on_click=lambda e, p=item['path']: self.show_full_log_dialog(p)
            )

            self.log_table.rows.append(
                ft.DataRow(cells=[
                    ft.DataCell(ft.Text(item['date'], size=12)),
                    ft.DataCell(ft.Text(item['user'].upper(), weight="bold", size=12, color=ft.Colors.BLUE_GREY)),
                    ft.DataCell(ft.Text(item['action'], size=12)),
                    ft.DataCell(btn_details),
                ])
            )
        self.log_table.update()

    def show_full_log_dialog(self, file_path):
        content_text = ""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content_text = f.read()
        except Exception as ex:
            content_text = f"Erro leitura: {ex}"

        dlg = ft.AlertDialog(
            title=ft.Text(f"Detalhes do Arquivo: {os.path.basename(file_path)}"),
            content=ft.Container(
                content=ft.Column([
                    ft.Text(content_text, font_family="Consolas", size=12, selectable=True)
                ], scroll=ft.ScrollMode.AUTO),
                width=700, height=500,
                bgcolor=ft.Colors.GREY_100, border_radius=5, padding=10
            ),
            actions=[
                ft.TextButton("Abrir Arquivo Original", on_click=lambda e: self._open_log_file(file_path)),
                ft.TextButton("Fechar", on_click=lambda e: self.page.close(dlg))
            ],
        )
        self.page.open(dlg)

    # --- Utilitários ---
    def _sessions_last_7_days(self):
        today = date.today()
        labels, counts = [], []
        log_dir = "logs"
        all_files = glob.glob(os.path.join(log_dir, "*.txt")) if os.path.exists(log_dir) else []

        for i in range(6, -1, -1):
            d = today - timedelta(days=i)
            d_str = d.strftime("%Y%m%d")
            labels.append(d.strftime('%d/%m'))
            cnt = 0
            for f in all_files:
                if d_str in os.path.basename(f): cnt += 1
            counts.append(cnt)
        return labels, counts

    def count_sessions_today(self):
        today_str = datetime.datetime.now().strftime("%Y%m%d")
        return self._count_sessions_by_date_str(today_str)

    def _count_sessions_by_date_str(self, date_str):
        log_dir = "logs"
        if not os.path.exists(log_dir): return 0
        return len([f for f in glob.glob(os.path.join(log_dir, "*.txt")) if date_str in os.path.basename(f)])

    def _calc_delta(self, prev, curr):
        try:
            if prev == 0: return 100 if curr > 0 else 0
            return int(((curr - prev) / prev) * 100)
        except: return 0

    def open_clear_logs_dialog(self, e):
        self.dlg_clear = ft.AlertDialog(
            title=ft.Text("Atenção"),
            content=ft.Text("Isso apagará o histórico. Confirmar?"),
            actions=[
                ft.TextButton("Apagar Tudo", on_click=self._confirm_delete_all, style=ft.ButtonStyle(color=ft.Colors.RED)),
                ft.TextButton("Cancelar", on_click=lambda e: self.page.close(self.dlg_clear))
            ]
        )
        self.page.open(self.dlg_clear)

    def _confirm_delete_all(self, e):
        self.page.close(self.dlg_clear)
        try:
            for f in glob.glob(os.path.join("logs", "*.txt")): os.remove(f)
            self.page.open(ft.SnackBar(ft.Text("Histórico limpo!"), bgcolor="green"))
        except: pass
        self.refresh_data(None)

    def _open_log_file(self, path):
        try:
            if os.name == 'nt': os.startfile(path)
            else: subprocess.call(('open', path))
        except: pass

    def build_stat_card(self, title, value, icon, color="blue", delta=None):
        delta_row = ft.Container()
        if delta is not None:
            c = "green" if delta >= 0 else "red"
            i = ft.Icons.ARROW_UPWARD if delta >= 0 else ft.Icons.ARROW_DOWNWARD
            delta_row = ft.Row([ft.Icon(i, size=14, color=c), ft.Text(f"{delta}%", color=c, size=12)], spacing=2)

        return ft.Card(
            elevation=2,
            surface_tint_color=ft.Colors.WHITE,
            content=ft.Container(
                width=200, padding=15, border_radius=10,
                content=ft.Column([
                    ft.Row([ft.Icon(icon, size=24, color=color), ft.Text(title, size=13, color=ft.Colors.GREY_700)]),
                    ft.Row([ft.Text(value, size=24, weight="bold"), delta_row], alignment="spaceBetween")
                ], spacing=5)
            )
        )