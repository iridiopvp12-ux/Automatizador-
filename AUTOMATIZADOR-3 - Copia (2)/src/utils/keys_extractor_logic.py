import logging
from pathlib import Path
from typing import Callable, Optional, Tuple, List, Set

logger = logging.getLogger(__name__)

class KeysExtractorLogic:
    def __init__(self):
        pass

    def extract_keys(self, input_path: str, output_path: Optional[str] = None, progress_callback: Optional[Callable[[int], None]] = None) -> Tuple[bool, str, List[str]]:
        """
        Lê um arquivo SPED e extrai as chaves de acesso (NFe/CTe).
        
        Args:
            input_path: Caminho do arquivo SPED.
            output_path: Onde salvar o .txt com as chaves (Opcional).
            progress_callback: Função para atualizar barra de progresso.
            
        Returns:
            (Sucesso, Mensagem, Lista de Chaves)
        """
        nfe_keys: Set[str] = set()
        cte_keys: Set[str] = set()
        lines_read = 0
        total_lines = 0
        
        try:
            input_p = Path(input_path)
            
            # Contagem de linhas para progresso (rápida)
            if progress_callback:
                try:
                    with open(input_p, 'r', encoding='latin-1', errors='ignore') as f:
                        total_lines = sum(1 for _ in f)
                except: pass

            with open(input_p, 'r', encoding='latin-1', errors='ignore') as infile:
                for line in infile:
                    lines_read += 1
                    
                    # Atualiza progresso a cada 5000 linhas
                    if progress_callback and total_lines > 0 and lines_read % 5000 == 0:
                        progress_callback(int((lines_read / total_lines) * 100))

                    line = line.strip()
                    if not line.startswith('|'): continue
                    
                    parts = line.split('|')
                    if len(parts) < 3: continue
                    
                    reg = parts[1]

                    # Captura NFe (C100) - Índice 9
                    if reg == 'C100' and len(parts) > 9:
                        # parts[2] é o indicador de operação (0=Entrada, 1=Saída)
                        # Geralmente queremos baixar XMLs de Entrada (0)
                        # Se quiser todos, remova o 'if parts[2] == '0':'
                        chave = ''.join(filter(str.isdigit, parts[9]))
                        if len(chave) == 44: 
                            nfe_keys.add(chave)

                    # Captura CTe (D100) - Índice 10
                    elif reg == 'D100' and len(parts) > 10:
                        chave = ''.join(filter(str.isdigit, parts[10]))
                        if len(chave) == 44: 
                            cte_keys.add(chave)

            # Salva o arquivo TXT APENAS se um caminho for fornecido
            if output_path:
                with open(output_path, 'w', encoding='utf-8') as outfile:
                    if cte_keys:
                        outfile.write("=== CTe ===\n" + "\n".join(sorted(cte_keys)) + "\n\n")
                    else: 
                        outfile.write("=== NENHUM CTe ===\n\n")
                    
                    if nfe_keys:
                        outfile.write("=== NFe ===\n" + "\n".join(sorted(nfe_keys)) + "\n")
                    else: 
                        outfile.write("=== NENHUMA NFe ===\n")

            if progress_callback: progress_callback(100)
            
            # Retorna lista combinada para o processo unificado usar no download
            todas_chaves = list(nfe_keys) + list(cte_keys)
            
            msg = f"Extração concluída!\nCTe encontrados: {len(cte_keys)}\nNFe encontradas: {len(nfe_keys)}"
            if output_path:
                msg += f"\nArquivo salvo em: {output_path}"
                
            return True, msg, todas_chaves

        except Exception as e:
            return False, f"Erro ao ler arquivo: {str(e)}", []