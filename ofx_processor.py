import re
import itertools
import pandas as pd
from datetime import datetime, date

from config import (
    REGRAS_FORNECEDORES_BASE,
    REGRAS_SOCIOS,
    EQUIPE,
    MESES_PT,
    COLUNAS_PADRAO_DF,
    TOLERANCIA_SOMA_PCT,
    TOLERANCIA_SOMA_MAX_REAIS,
    TOLERANCIA_SOMA_MIN_REAIS,
    sem_acentos
)
from persistencia import (
    carregar_tipos_pagamento,
    normalizar_categoria_valida,
    carregar_regras_customizadas,
    carregar_historico,
    carregar_controle_bancos,
    salvar_controle_bancos,
    carregar_rascunho_fitid,
    obter_chave_fitid,
    extrair_memo_de_chave_v2,
    eh_fitid_unico_confiavel,
    valor_para_centavos,
    centavos_para_valor,
    formatar_reais_br,
    gerar_assinatura_estavel_divisao,
    gerar_divisao_id,
    extrair_tag_divisao
)

def decodificar_conteudo_ofx(raw_bytes):
    """Decodifica arquivos OFX em UTF-8 (ex: Stone, Nubank, Inter) ou CP1252/Latin-1 (ex: Bradesco, Itaú)."""
    for enc in ("utf-8", "cp1252", "latin1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("latin1", errors="ignore")

def extrair_tag_ofx(bloco, nome_tag):
    """Extrai o valor de uma tag OFX tanto no padrão SGML (<TAG>valor) quanto XML (<TAG>valor</TAG>)."""
    m = re.search(rf'<{nome_tag}>([^<\r\n]+)', bloco, re.IGNORECASE)
    return m.group(1).strip() if m else ""

def classificar_banco_controle(file_content, nome_arquivo=""):
    """Classifica automaticamente o arquivo OFX em Bradesco, Stone, Nubank (ou outro banco) a partir das tags OFX."""
    org = sem_acentos(extrair_tag_ofx(file_content, "ORG"))
    bankid = extrair_tag_ofx(file_content, "BANKID").lstrip("0")
    fid = extrair_tag_ofx(file_content, "FID").lstrip("0")
    acctid = extrair_tag_ofx(file_content, "ACCTID")
    nome_arq = sem_acentos(nome_arquivo or "")

    if "BRADESCO" in org or bankid == "237" or fid == "237" or "BRADESCO" in nome_arq:
        return "Bradesco", acctid
    if "STONE" in org or bankid == "197" or fid == "197" or "STONE" in nome_arq:
        return "Stone", acctid
    if "NU PAGAMENTOS" in org or "NUBANK" in org or bankid == "260" or fid == "260" or "NUBANK" in nome_arq or "NU_" in nome_arq:
        return "Nubank", acctid
    if "SICREDI" in org or bankid == "748" or fid == "748" or "SICREDI" in nome_arq:
        return "Sicredi", acctid
    if "INTER" in org or bankid == "77" or fid == "77":
        return "Inter", acctid
    if "ITAU" in org or bankid == "341" or fid == "341":
        return "Itaú", acctid

    nome_fallback = org.split()[0].title() if org else (f"Banco {bankid}" if bankid else "Outro Banco")
    return nome_fallback, acctid

def identificar_banco_ofx(file_content, nome_arquivo=""):
    """Identifica o nome completo da instituição bancária no cabeçalho do OFX (Bradesco, Stone, Nubank e outros)."""
    org = extrair_tag_ofx(file_content, "ORG")
    bankid = extrair_tag_ofx(file_content, "BANKID")
    fid = extrair_tag_ofx(file_content, "FID")
    acctid = extrair_tag_ofx(file_content, "ACCTID")
    chave_curta, _ = classificar_banco_controle(file_content, nome_arquivo)
    if org:
        return f"{chave_curta} — {org} (Conta: {acctid})" if acctid else f"{chave_curta} — {org}"
    codigo = bankid or fid
    return f"{chave_curta} (Conta: {acctid})" if acctid else (f"{chave_curta} (Cód: {codigo})" if codigo else chave_curta)

def extrair_resumo_datas_ofx(file_content, ignorar_lancamentos_futuros=True):
    """
    Reconhece diretamente pelo arquivo OFX a data do último lançamento efetivo (DTPOSTED) e o período do extrato.
    Por padrão ignora agendamentos / lançamentos futuros (datas posteriores ao dia de hoje),
    como o Bradesco costuma exportar no final do arquivo OFX.
    """
    hoje = date.today()
    datas_postadas = []
    datas_futuras_ignoradas = 0
    for m in re.finditer(r'<DTPOSTED>\s*(\d{8})', file_content, re.IGNORECASE):
        raw = m.group(1)
        try:
            dt_obj = datetime.strptime(raw, "%Y%m%d")
            if ignorar_lancamentos_futuros and dt_obj.date() > hoje:
                datas_futuras_ignoradas += 1
                continue
            datas_postadas.append(dt_obj)
        except ValueError:
            pass

    dtstart_raw = re.sub(r'\D', '', extrair_tag_ofx(file_content, "DTSTART"))[:8]
    dtend_raw = re.sub(r'\D', '', extrair_tag_ofx(file_content, "DTEND"))[:8]

    dt_ini_hdr = None
    dt_fim_hdr = None
    if len(dtstart_raw) == 8:
        try:
            dt_ini_hdr = datetime.strptime(dtstart_raw, "%Y%m%d")
        except ValueError:
            pass
    if len(dtend_raw) == 8:
        try:
            dt_fim_cand = datetime.strptime(dtend_raw, "%Y%m%d")
            if ignorar_lancamentos_futuros and dt_fim_cand.date() > hoje:
                dt_fim_hdr = datetime.combine(hoje, datetime.min.time())
            else:
                dt_fim_hdr = dt_fim_cand
        except ValueError:
            pass

    maior_trn = max(datas_postadas) if datas_postadas else None
    menor_trn = min(datas_postadas) if datas_postadas else None

    data_ref = maior_trn or dt_fim_hdr
    data_ini = menor_trn or dt_ini_hdr

    return {
        "ultima_data_iso": data_ref.strftime("%Y-%m-%d") if data_ref else "",
        "ultima_data_br": data_ref.strftime("%d/%m/%Y") if data_ref else "",
        "data_ini_br": data_ini.strftime("%d/%m/%Y") if data_ini else "",
        "dtend_br": dt_fim_hdr.strftime("%d/%m/%Y") if dt_fim_hdr else "",
        "total_movimentacoes": len(datas_postadas),
        "lancamentos_futuros_ignorados": datas_futuras_ignoradas
    }

def registrar_ofx_no_controle_bancos(file_content, nome_arquivo="", status_acao="Reconhecido via OFX", forcar_data=False):
    """Atualiza o controle permanente de bancos diretamente a partir do arquivo OFX enviado (sem permitir datas futuras > hoje)."""
    hoje_iso = date.today().strftime("%Y-%m-%d")
    banco_chave, conta_ofx = classificar_banco_controle(file_content, nome_arquivo)
    resumo_dt = extrair_resumo_datas_ofx(file_content, ignorar_lancamentos_futuros=True)
    nova_iso = resumo_dt["ultima_data_iso"]
    if not nova_iso:
        return banco_chave, resumo_dt

    controle = carregar_controle_bancos()
    atual = controle.get(banco_chave, {})
    iso_anterior = atual.get("ultima_data_iso", "")
    # Se a data anterior salva por engano era futura (> hoje), permite substituir pela data real até hoje
    anterior_era_futura = bool(iso_anterior and iso_anterior > hoje_iso)

    if forcar_data or not iso_anterior or anterior_era_futura or nova_iso >= iso_anterior:
        periodo_str = (
            f"{resumo_dt['data_ini_br']} até {resumo_dt['ultima_data_br']}"
            if resumo_dt["data_ini_br"]
            else resumo_dt["ultima_data_br"]
        )
        controle[banco_chave] = {
            "ultima_data_iso": nova_iso,
            "ultima_data_br": resumo_dt["ultima_data_br"],
            "periodo_ofx": periodo_str,
            "conta": conta_ofx or atual.get("conta", ""),
            "nome_arquivo": nome_arquivo or atual.get("nome_arquivo", ""),
            "status_conciliacao": status_acao,
            "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M")
        }
        salvar_controle_bancos(controle)

    return banco_chave, resumo_dt

def atualizar_controle_apos_lancamento(banco_chave, df_lancados):
    """Atualiza o status e garante a maior data lançada (limitada à data de hoje) após o robô cadastrar no Web Locação."""
    hoje_dt = pd.Timestamp(date.today())
    hoje_iso = date.today().strftime("%Y-%m-%d")
    controle = carregar_controle_bancos()
    atual = controle.get(banco_chave, {})
    datas_validas = pd.to_datetime(df_lancados["Data"], format="%d/%m/%Y", errors="coerce").dropna()
    datas_ate_hoje = datas_validas[datas_validas <= hoje_dt]
    if not datas_ate_hoje.empty:
        max_dt = datas_ate_hoje.max()
        max_iso = max_dt.strftime("%Y-%m-%d")
        max_br = max_dt.strftime("%d/%m/%Y")
        iso_ant = atual.get("ultima_data_iso", "")
        if not iso_ant or iso_ant > hoje_iso or max_iso >= iso_ant:
            atual["ultima_data_iso"] = max_iso
            atual["ultima_data_br"] = max_br
    atual["status_conciliacao"] = f"Lançado no Web Locação ({len(df_lancados)} itens)"
    atual["atualizado_em"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    controle[banco_chave] = atual
    salvar_controle_bancos(controle)

def formatar_status_data_banco(data_iso):
    """Formata a frase de status e a data por extenso ('Até 11 de novembro', 'Hoje', etc.) com estética editorial limpa."""
    if not data_iso:
        return "Sem extrato OFX", "Aguardando envio de arquivo .OFX", "#8C7A70"
    try:
        dt = datetime.strptime(data_iso, "%Y-%m-%d").date()
    except ValueError:
        return data_iso, "Reconhecido via OFX", "#8C7A70"

    hoje = date.today()
    diff = (hoje - dt).days
    data_extenso = f"Até {dt.day:02d} de {MESES_PT[dt.month]} ({dt.strftime('%d/%m/%Y')})"

    if diff <= 0:
        return f"Hoje ({dt.strftime('%d/%m/%Y')})", "Atualizado para o dia de hoje", "#3E7B58"
    if diff == 1:
        return data_extenso, "Último lançamento até ontem (há 1 dia)", "#4A8563"
    if diff <= 7:
        return data_extenso, f"Último lançamento há {diff} dias", "#A6763C"
    return data_extenso, f"Último lançamento há {diff} dias", "#B85D4B"

def parse_ofx(file_content, ignorar_lancamentos_futuros=True):
    """
    Faz a leitura das transações de saída (débito) do arquivo OFX.
    Quando `ignorar_lancamentos_futuros=True` (padrão), descarta agendamentos futuros (DTPOSTED > data de hoje)
    que o Bradesco costuma incluir no final do extrato OFX (ex: parcelas/boletos agendados para o mês seguinte).
    """
    hoje = date.today()
    transactions = []
    estornos = set()
    blocks = re.findall(r'<STMTTRN>(.*?)</STMTTRN>', file_content, re.DOTALL | re.IGNORECASE)

    for block in blocks:
        trn_type = extrair_tag_ofx(block, "TRNTYPE").upper()
        dt_posted = extrair_tag_ofx(block, "DTPOSTED")
        trn_amt_str = extrair_tag_ofx(block, "TRNAMT")
        memo = extrair_tag_ofx(block, "MEMO") or extrair_tag_ofx(block, "NAME")

        if not trn_amt_str:
            continue
        try:
            val_float = float(trn_amt_str.replace(',', '.'))
        except ValueError:
            continue

        if trn_type == "CREDIT" or val_float > 0:
            desc = sem_acentos(memo)
            if "ESTORNO" in desc or "DEVOLUCAO" in desc:
                data = re.sub(r'\D', '', dt_posted)[:8]
                estornos.add((data, round(abs(val_float), 2)))

    for block in blocks:
        trn_type = extrair_tag_ofx(block, "TRNTYPE").upper()
        dt_posted = extrair_tag_ofx(block, "DTPOSTED")
        trn_amt_str = extrair_tag_ofx(block, "TRNAMT")
        fitid_str = extrair_tag_ofx(block, "FITID")
        desc_original = extrair_tag_ofx(block, "MEMO") or extrair_tag_ofx(block, "NAME")

        if not trn_amt_str:
            continue
        try:
            val_signed = float(trn_amt_str.replace(',', '.'))
        except ValueError:
            continue

        if trn_type == "DEBIT" or val_signed < 0:
            data_raw = re.sub(r'\D', '', dt_posted)[:8]
            if len(data_raw) == 8:
                try:
                    dt_trn = datetime.strptime(data_raw, "%Y%m%d").date()
                    if ignorar_lancamentos_futuros and dt_trn > hoje:
                        continue
                except ValueError:
                    pass
                data_formatada = f"{data_raw[6:8]}/{data_raw[4:6]}/{data_raw[:4]}"
            else:
                data_formatada = dt_posted[:10]
            valor = round(abs(val_signed), 2)

            foi_estornado = (data_raw, valor) in estornos

            transactions.append({
                "Lançar?": False if foi_estornado else True,
                "Data": data_formatada,
                "Descrição Banco (MEMO)": desc_original,
                "Nome no Sistema": "Estornado" if foi_estornado else "",
                "Valor (R$)": valor,
                "Categoria": "Ignorar / Não Lançar" if foi_estornado else "",
                "Grupo": "Duplicidade" if foi_estornado else "",
                "Detalhe": "Estornado no mesmo dia" if foi_estornado else "",
                "FITID": fitid_str
            })

    if not transactions:
        return pd.DataFrame(columns=COLUNAS_PADRAO_DF)
    return pd.DataFrame(transactions, columns=COLUNAS_PADRAO_DF)

def _nomes_compativeis_weblocacao(nome_sistema, memo_banco, nome_wl):
    """
    Verifica se o nome do lançamento no Web Locação corresponde ao mesmo favorecido/despesa do extrato OFX.
    Evita confundir duas pessoas diferentes pagas com o mesmo valor no mesmo dia (ex: Daniel vs Nicoly R$ 170).
    """
    if not nome_wl:
        return True
    n_wl = sem_acentos(nome_wl).strip()
    n_sis = sem_acentos(nome_sistema).strip()
    n_mem = sem_acentos(memo_banco).strip()

    if not n_wl:
        return True
    if n_wl == n_sis or n_wl in n_sis or n_sis in n_wl or n_wl in n_mem:
        return True

    stopwords = {
        "COMPRA", "DEBITO", "PAGAMENTO", "TRANSFERENCIA", "ENVIADA", "PELO",
        "PIX", "DES", "ELETRON", "COBRANCA", "BOLETO", "EFETUADO", "LTDA",
        "PARA", "COM", "DOS", "DAS", "POR", "QRCODE", "DINAMICO", "ESTATICO"
    }
    palavras_wl = {p for p in re.findall(r"[A-Z0-9]{4,}", n_wl) if p not in stopwords}
    palavras_ofx = {p for p in re.findall(r"[A-Z0-9]{4,}", f"{n_sis} {n_mem}") if p not in stopwords}
    if palavras_wl and palavras_ofx and (palavras_wl & palavras_ofx):
        return True
    return False


def _ha_conflito_pessoa_conhecida(nome_sistema, memo_banco, nome_wl):
    """
    Retorna True SOMENTE quando TANTO o lançamento do OFX QUANTO o lançamento do Web Locação
    mencionam pessoas conhecidas (Equipe/Sócios/Motoristas) e são pessoas DIFERENTES
    (ex: Nicoly no OFX vs Daniel no Web Locação).
    Se o Web Locação tiver o nome de um produto/compra (ex: 'Colchetes de Body', 'Alfinetes',
    'Uber para vestido cliente', 'Miçangas') reembolsado a uma funcionária, NÃO há conflito de pessoa!
    """
    if not nome_wl:
        return False
    n_wl = sem_acentos(nome_wl)
    texto_ofx = f"{sem_acentos(nome_sistema)} {sem_acentos(memo_banco)}"

    pessoas_conhecidas = list(EQUIPE) + ["AMANDA", "RAPHAEL", "BRENO", "DANIEL", "WENDEL", "FARLEY", "RODRIGO", "MARISMAR", "LIVIA", "WALDIRENE", "DELZA"]
    pessoas_no_ofx = {p.split()[0] for p in pessoas_conhecidas if sem_acentos(p) in texto_ofx}
    pessoas_no_wl = {p.split()[0] for p in pessoas_conhecidas if sem_acentos(p.split()[0]) in n_wl}

    if pessoas_no_ofx and pessoas_no_wl and not (pessoas_no_ofx & pessoas_no_wl):
        return True
    return False


def _buscar_divisao_no_historico(row_ofx, chave_v2_ofx, divisoes_lancadas):
    """Localiza uma divisão já lançada no histórico por FITID confiável, chave_v2, assinatura estável ou (data, div_id)."""
    fitid_r = str(row_ofx.get("FITID", "")).strip()
    ass_r = gerar_assinatura_estavel_divisao(row_ofx["Data"], row_ofx["Valor (R$)"], row_ofx["Descrição Banco (MEMO)"])
    div_id_r = gerar_divisao_id(row_ofx["Data"], row_ofx["Valor (R$)"], row_ofx["Descrição Banco (MEMO)"])
    for d_reg in divisoes_lancadas:
        if eh_fitid_unico_confiavel(fitid_r) and d_reg.get("fitid_pai") == fitid_r:
            return d_reg
        if d_reg.get("chave_v2_pai") == chave_v2_ofx:
            return d_reg
        if d_reg.get("assinatura_estavel") == ass_r:
            return d_reg
        if (
            str(d_reg.get("data", "")).strip() == str(row_ofx["Data"]).strip()
            and str(d_reg.get("div_id", "")).strip().upper() == div_id_r
        ):
            return d_reg
    return None


def _montar_pool_historico_local(hist):
    """
    Constrói o pool consumível 1-para-1 a partir de `hist['registros_lancados']`,
    ignorando registros que pertencem a divisões (`divisao_id` preenchido).
    Também inclui chaves `V2|...` (sem `|DIV:`) presentes apenas em `hist['fitids']`
    por retrocompatibilidade com históricos antigos.
    """
    pool = []
    chaves_v2_no_pool = set()

    for reg in (hist.get("registros_lancados", []) or []):
        if not isinstance(reg, dict):
            continue
        if str(reg.get("divisao_id", "") or "").strip():
            continue
        d_r = str(reg.get("data", "")).strip()
        v_c = valor_para_centavos(reg.get("valor", 0.0))
        if not d_r or v_c <= 0:
            continue
        ch_v2 = str(reg.get("chave_v2", "") or "").strip()
        if "|DIV:" in ch_v2:
            continue
        memo_40 = extrair_memo_de_chave_v2(ch_v2)
        pool.append({
            "data": d_r,
            "valor_cents": v_c,
            "chave_v2": ch_v2,
            "memo_norm_40": memo_40,
            "nome": str(reg.get("nome", "") or "").strip(),
            "consumido": False,
        })
        if ch_v2:
            chaves_v2_no_pool.add(ch_v2)

    for f_item in (hist.get("fitids", []) or []):
        ch_f = str(f_item or "").strip()
        if not ch_f.startswith("V2|") or "|DIV:" in ch_f or ch_f in chaves_v2_no_pool:
            continue
        partes = ch_f.split("|")
        if len(partes) < 5:
            continue
        d_f = partes[1].strip()
        v_c = valor_para_centavos(partes[2])
        if not d_f or v_c <= 0:
            continue
        pool.append({
            "data": d_f,
            "valor_cents": v_c,
            "chave_v2": ch_f,
            "memo_norm_40": extrair_memo_de_chave_v2(ch_f),
            "nome": "",
            "consumido": False,
        })
        chaves_v2_no_pool.add(ch_f)

    return pool


def _consumir_item_pool_local(pool_local, data_str, valor_cents, chave_v2="", memo_norm_40="", nome_sis="", memo_b="", permitir_sem_chave_exata=True):
    """
    Consome no máximo 1 item livre no pool local seguindo ordem estrita de prioridade:
    1) Mesma `chave_v2` exata;
    2) Mesma `(data, valor_cents, memo_norm_40)` (quando `memo_norm_40` presente em ambos);
    3) Mesma `(data, valor_cents)` + nome compatível sem conflito de pessoa (fallback quando o registro não tem `chave_v2`).
    """
    if chave_v2:
        for it in pool_local:
            if not it["consumido"] and it["chave_v2"] and it["chave_v2"] == chave_v2:
                it["consumido"] = True
                return it

    if not permitir_sem_chave_exata:
        return None

    if memo_norm_40:
        # Prioridade 2a: MEMO normalizado exatamente igual
        for it in pool_local:
            if (
                not it["consumido"]
                and it["data"] == data_str
                and it["valor_cents"] == valor_cents
                and it["memo_norm_40"]
                and it["memo_norm_40"] == memo_norm_40
            ):
                it["consumido"] = True
                return it

        # Prioridade 2b: MEMO por prefixo (>= 12 chars), ex: Bradesco D+0 'OPERACAO CAPITAL GIRO'
        # vs D+1 'OPERACAO CAPITAL GIRO CONTR 016564442 PA' na mesma data e valor exato
        for it in pool_local:
            m_it = it["memo_norm_40"]
            if (
                not it["consumido"]
                and it["data"] == data_str
                and it["valor_cents"] == valor_cents
                and m_it
                and min(len(m_it), len(memo_norm_40)) >= 12
                and (memo_norm_40.startswith(m_it) or m_it.startswith(memo_norm_40))
            ):
                it["consumido"] = True
                return it

    for it in pool_local:
        if it["consumido"] or it["data"] != data_str or it["valor_cents"] != valor_cents:
            continue
        if it["memo_norm_40"]:
            continue
        if _nomes_compativeis_weblocacao(nome_sis, memo_b, it["nome"]) and not _ha_conflito_pessoa_conhecida(nome_sis, memo_b, it["nome"]):
            it["consumido"] = True
            return it

    return None


def _verificar_duplicidades_historico_local(df, destinos_base, hist, indices_ja_resolvidos=None, modo_pos_varredura=False):
    """
    Motor único e conservador de verificação contra o Histórico Local (`historico_lancados.json`).
    Usado tanto na importação inicial quanto após as Camadas 1-3 da varredura remota (união conservadora).
    Retorna dict `{index: (grupo, lancar_bool, detalhe)}`.
    """
    resolvidos = set(indices_ja_resolvidos or set())
    divisoes_lancadas = [d for d in (hist.get("divisoes_lancadas", []) or []) if isinstance(d, dict)]
    fitids_lancados = {str(x).strip() for x in (hist.get("fitids", []) or []) if eh_fitid_unico_confiavel(x)}
    pool_local = _montar_pool_historico_local(hist)
    resultados_local = {}

    # Pré-consome no pool local os itens já casados nas Camadas 1-3 da varredura remota
    # para manter o consumo estritamente 1-para-1 em dias com múltiplas transações iguais (ex: 16 tarifas PIX)
    if resolvidos:
        for index in resolvidos:
            if index not in df.index:
                continue
            row_r = df.loc[index]
            ch_r = obter_chave_fitid(row_r)
            if _buscar_divisao_no_historico(row_r, ch_r, divisoes_lancadas):
                continue
            d_r = str(row_r["Data"]).strip()
            v_c = valor_para_centavos(row_r["Valor (R$)"])
            memo_b = str(row_r.get("Descrição Banco (MEMO)", "")).strip()
            memo_40 = sem_acentos(memo_b).strip()[:40]
            nome_sis = str(row_r.get("Nome no Sistema", "")).strip()
            _consumir_item_pool_local(
                pool_local, d_r, v_c, chave_v2=ch_r, memo_norm_40=memo_40, nome_sis=nome_sis, memo_b=memo_b
            )

    det_simples_pos = "Já consta no Histórico Local (não localizado na varredura do Web Locação — verifique se foi excluído lá)"

    # PASSADA A: Divisões lançadas + Identidade exata (`chave_v2` ou UUID confiável)
    for index, row in df.iterrows():
        if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resolvidos:
            continue

        chave_v2 = obter_chave_fitid(row)
        fitid_raw = str(row.get("FITID", "")).strip()

        # a. Divisões lançadas
        d_hist = _buscar_divisao_no_historico(row, chave_v2, divisoes_lancadas)
        if d_hist:
            fatias_h = d_hist.get("fatias", [])
            n_h = len(fatias_h)
            if d_hist.get("status") == "completa":
                resumo_h = ", ".join(
                    f"{f.get('nome', 'Fatia')} ({formatar_reais_br(f.get('valor', 0))})"
                    for f in fatias_h[:4]
                )
                det_div = (
                    f"Já consta no Histórico Local (Dividido em {n_h} partes: {resumo_h} — não localizado na varredura do Web Locação)"
                    if modo_pos_varredura
                    else f"Já lançado anteriormente (Dividido em {n_h} partes: {resumo_h})"
                )
                resultados_local[index] = ("Duplicidade", False, det_div)
                resolvidos.add(index)
                continue
            elif d_hist.get("status") == "parcial":
                qtd_ok = sum(1 for f in fatias_h if f.get("lancada"))
                resultados_local[index] = (
                    "Revisão",
                    False,
                    f"⚠️ Divisão enviada parcialmente anteriormente ({qtd_ok}/{n_h} fatias — verifique)",
                )
                resolvidos.add(index)
                continue

        # b. Identidade exata / UUID confiável
        if chave_v2 in fitids_lancados or (eh_fitid_unico_confiavel(fitid_raw) and fitid_raw in fitids_lancados):
            d_ofx = str(row["Data"]).strip()
            v_c = valor_para_centavos(row["Valor (R$)"])
            memo_b = str(row.get("Descrição Banco (MEMO)", "")).strip()
            memo_40 = sem_acentos(memo_b).strip()[:40]
            nome_sis = str(row.get("Nome no Sistema", "")).strip()
            _consumir_item_pool_local(
                pool_local, d_ofx, v_c, chave_v2=chave_v2, memo_norm_40=memo_40, nome_sis=nome_sis, memo_b=memo_b
            )
            det_ex = det_simples_pos if modo_pos_varredura else "Já lançado anteriormente pelo App"
            resultados_local[index] = ("Duplicidade", False, det_ex)
            resolvidos.add(index)
            continue

    # PASSADA B: Fallback 1-para-1 consumível para FITIDs não confiáveis/posicionais (ex: Bradesco N10xxx)
    for index, row in df.iterrows():
        if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resolvidos:
            continue

        fitid_raw = str(row.get("FITID", "")).strip()
        if eh_fitid_unico_confiavel(fitid_raw):
            continue

        d_ofx = str(row["Data"]).strip()
        v_c = valor_para_centavos(row["Valor (R$)"])
        memo_b = str(row.get("Descrição Banco (MEMO)", "")).strip()
        memo_40 = sem_acentos(memo_b).strip()[:40]
        nome_sis = str(row.get("Nome no Sistema", "")).strip()

        casou = _consumir_item_pool_local(
            pool_local, d_ofx, v_c, chave_v2="", memo_norm_40=memo_40, nome_sis=nome_sis, memo_b=memo_b
        )
        if casou is not None:
            det_fb = det_simples_pos if modo_pos_varredura else "Já lançado anteriormente pelo App (Histórico Local)"
            resultados_local[index] = ("Duplicidade", False, det_fb)
            resolvidos.add(index)

    # PASSADA C: Duplicado no mesmo arquivo OFX (apenas pela chave_v2 completa com FITID)
    if not modo_pos_varredura:
        chaves_v2_vistas = set()
        for index, row in df.iterrows():
            if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resolvidos:
                continue
            chave_v2 = obter_chave_fitid(row)
            if chave_v2 in chaves_v2_vistas:
                resultados_local[index] = ("Duplicidade", False, "Registro duplicado no mesmo arquivo OFX")
                resolvidos.add(index)
            else:
                chaves_v2_vistas.add(chave_v2)

    return resultados_local


def categorizar_transacoes(df, chaves_sistema_remoto=None):
    lista_categorias = carregar_tipos_pagamento()
    hist = carregar_historico()
    memoria_edicoes = carregar_rascunho_fitid()

    # Regras customizadas (criadas/editadas pelo usuário) têm prioridade máxima sobre as regras de fábrica
    regras_fornecedores = {}
    regras_cust = carregar_regras_customizadas()
    for k_cust, (n_cust, c_cust) in reversed(list(regras_cust.items())):
        regras_fornecedores[k_cust] = (n_cust, c_cust)
    for k_base, (n_base, c_base) in REGRAS_FORNECEDORES_BASE.items():
        if k_base not in regras_fornecedores:
            regras_fornecedores[k_base] = (n_base, c_base)

    destinos_base = {}

    for index, row in df.iterrows():
        if row["Detalhe"] == "Estornado no mesmo dia":
            continue

        descricao = str(row["Descrição Banco (MEMO)"]).upper()
        descricao_norm = sem_acentos(descricao)
        valor = float(row["Valor (R$)"])
        data_str = str(row["Data"])
        dia_mes = int(data_str[:2]) if len(data_str) >= 2 and data_str[:2].isdigit() else 1

        nome_sugerido = ""
        cat_sugerida = "Gastos gerais"
        grupo_destino = "Revisão"
        detalhe_destino = "Fornecedor Desconhecido"

        # 0. Regra Prioritária Imutável: Tarifas Pix vão sempre como 'tarifa pix' -> 'Tarifa Pix'
        if "TARIFA BANCARIA" in descricao_norm and "PIX" in descricao_norm:
            nome_sugerido = "tarifa pix"
            cat_sugerida = "Tarifa Pix"
            grupo_destino = "Pronto"
            detalhe_destino = "Reconhecido Automaticamente"

        # 1. Regra Especial Livia De Souza Sant (Prestadores de serviços >= R$ 100 | Vale transporte ~ R$ 51 | Alimentação < R$ 35)
        if not nome_sugerido and "LIVIA DE SOUZA SANT" in descricao_norm:
            nome_sugerido = f"Livia De Souza Sant A {data_str[:5]}"
            if valor >= 100:
                cat_sugerida = "Prestadores de serviços"
            elif valor >= 35:
                cat_sugerida = "Vale transporte"
            else:
                cat_sugerida = "Alimentação na produção (café, lanches, água, etc)"
            grupo_destino, detalhe_destino = "Pronto", "Reconhecido Automaticamente"

        # 2. Sócios (Amanda, Raphael, Breno)
        if not nome_sugerido:
            for chave_socio, (n_s, c_s) in REGRAS_SOCIOS.items():
                if sem_acentos(chave_socio) in descricao_norm:
                    nome_sugerido, cat_sugerida = n_s, c_s
                    grupo_destino, detalhe_destino = "Sócios", "Análise de Sócio"
                    break

        # 3. Equipe (Calibrado pela planilha: Folha vs Adiantamentos/Vales na quinzena vs Vale transporte)
        if not nome_sugerido:
            nome_equipe = next((nome for nome in EQUIPE if sem_acentos(nome) in descricao_norm), None)
            if nome_equipe:
                nome_sugerido = nome_equipe.title()
                if valor <= 280:
                    cat_sugerida = "Vale transporte"
                elif 280 < valor <= 780 and 13 <= dia_mes <= 22:
                    cat_sugerida = "Adiantametos - Vales"
                else:
                    cat_sugerida = "Folha de pagamento"
                grupo_destino, detalhe_destino = "Revisão", "Equipe / Funcionária"

        # 4. Transferências entre contas próprias
        if not nome_sugerido and ("ATELIER AMANDA MAGALHAES" in descricao_norm or "BANCO BRADESCO S.A." in descricao_norm):
            nome_sugerido = "Transferência entre Contas (Stone -> Bradesco)"
            cat_sugerida = "Ignorar / Não Lançar"
            df.at[index, "Lançar?"] = False
            grupo_destino, detalhe_destino = "Duplicidade", "Transf. entre Contas Próprias"

        if not nome_sugerido and "MAGALHAES CAIADO LTDA" in descricao_norm:
            nome_sugerido = "Compras diversas pelo cartão do atelier"
            cat_sugerida = "Alimentação na produção (café, lanches, água, etc)"
            grupo_destino, detalhe_destino = "Revisão", "Transf. Interna / Cartão Atelier"

        # 5. Fornecedores Conhecidos (Customizadas + Base)
        if not nome_sugerido:
            for chave_f, (n_f, c_f) in regras_fornecedores.items():
                if sem_acentos(chave_f) in descricao_norm:
                    nome_sugerido, cat_sugerida = n_f, c_f
                    grupo_destino, detalhe_destino = "Pronto", "Reconhecido Automaticamente"
                    break

        # 6. Limpeza padrão de nomes novos/desconhecidos
        if not nome_sugerido:
            eh_compra_debito = "COMPRA NO DEBITO" in descricao_norm
            nome_limpo = re.sub(
                r'^(PIX ENVIADO DES:|PIX QR CODE \w+ DES:|PAGTO ELETRON\s+COBRANCA|TRANSFER[EÊ]NCIA ENVIADA PELO PIX\s*-\s*|PAGAMENTO DE BOLETO EFETUADO\s*-\s*|COMPRA NO D[EÉ]BITO\s*-\s*)\s*',
                '',
                descricao,
                flags=re.IGNORECASE
            ).strip()
            nome_limpo = re.sub(r'\s*-\s*TRANSFER[EÊ]NCIA\s*\|\s*PIX.*$', '', nome_limpo, flags=re.IGNORECASE).strip()
            if eh_compra_debito:
                nome_sugerido = f"Compra No Débito - {nome_limpo[:22].title()}"
            else:
                nome_sugerido = nome_limpo[:35].title()

        df.at[index, "Nome no Sistema"] = nome_sugerido
        df.at[index, "Categoria"] = normalizar_categoria_valida(cat_sugerida, lista_categorias)

        # Se o usuário já editou o Nome no Sistema antes da varredura (ex: renomeou 'Odilaine' para 'Colchetes de Body'),
        # aplica o nome editado agora para que o cruzamento com o Web Locação case 100% pelo nome editado!
        ch_v2_pre = obter_chave_fitid(row)
        eh_tarifa_pix = ("TARIFA BANCARIA" in descricao_norm and "PIX" in descricao_norm)
        if memoria_edicoes and ch_v2_pre in memoria_edicoes and not eh_tarifa_pix:
            salvo_pre = memoria_edicoes[ch_v2_pre]
            if salvo_pre.get("Editado_Manualmente"):
                if salvo_pre.get("Nome no Sistema"):
                    df.at[index, "Nome no Sistema"] = salvo_pre["Nome no Sistema"]
                if salvo_pre.get("Categoria"):
                    df.at[index, "Categoria"] = normalizar_categoria_valida(salvo_pre["Categoria"], lista_categorias)

        destinos_base[index] = (grupo_destino, detalhe_destino)

    # --- ETAPA DE VERIFICAÇÃO PRECISA DE DUPLICIDADES (MOTOR EM 4 CAMADAS + UNIÃO CONSERVADORA) ---
    varredura_remota_executada = chaves_sistema_remoto is not None
    divisoes_lancadas = [d for d in hist.get("divisoes_lancadas", []) if isinstance(d, dict)]
    registros_hist_lancados = [r for r in hist.get("registros_lancados", []) if isinstance(r, dict)]

    if varredura_remota_executada:
        # Monta pool mutável de registros reais encontrados em tempo real no Web Locação
        pool_remoto_itens = []
        for item_rem in (chaves_sistema_remoto or []):
            if isinstance(item_rem, dict):
                d_r = str(item_rem.get("data", "")).strip()
                v_c = valor_para_centavos(item_rem.get("valor", 0.0))
                v_r = centavos_para_valor(v_c)
                nm_r = str(item_rem.get("nome", "")).strip()
                obs_r = str(item_rem.get("observacoes", "") or "").strip()
                if d_r and v_c > 0:
                    pool_remoto_itens.append({
                        "data": d_r,
                        "valor": v_r,
                        "valor_cents": v_c,
                        "nome": nm_r,
                        "observacoes": obs_r,
                        "tag_div": extrair_tag_divisao(obs_r),
                        "consumido": False,
                    })
            elif isinstance(item_rem, str) and "_" in item_rem:
                partes_r = item_rem.split("_", 1)
                try:
                    v_c = valor_para_centavos(partes_r[1])
                    if v_c > 0:
                        pool_remoto_itens.append({
                            "data": partes_r[0].strip(),
                            "valor": centavos_para_valor(v_c),
                            "valor_cents": v_c,
                            "nome": "",
                            "observacoes": "",
                            "tag_div": None,
                            "consumido": False,
                        })
                except Exception:
                    pass

        # resultado_camada[index] = (grupo_final, lancar_bool, detalhe_final)
        resultado_camada = {}

        # =====================================================================
        # CAMADA 1: Reconhecimento exato pela tag [DIV#...|TOT:...|P{i}/{n}] nas Observações
        # =====================================================================
        grupos_tag_remoto = {}
        for it_p in pool_remoto_itens:
            if it_p["tag_div"] is not None:
                ch_grp = (it_p["data"], it_p["tag_div"]["div_id"])
                grupos_tag_remoto.setdefault(ch_grp, []).append(it_p)

        for index, row in df.iterrows():
            if index not in destinos_base or destinos_base[index][0] == "Duplicidade":
                continue
            d_ofx = str(row["Data"]).strip()
            v_ofx_c = valor_para_centavos(row["Valor (R$)"])
            v_ofx = centavos_para_valor(v_ofx_c)
            div_id_ofx = gerar_divisao_id(d_ofx, v_ofx, row["Descrição Banco (MEMO)"])

            # 1a. Match exato por (data, div_id)
            grupo_encontrado = None
            chave_grp_match = (d_ofx, div_id_ofx)
            if chave_grp_match in grupos_tag_remoto:
                cand_list = [x for x in grupos_tag_remoto[chave_grp_match] if not x["consumido"]]
                if cand_list:
                    grupo_encontrado = cand_list

            # 1b. Fallback se o MEMO mudou ligeiramente entre exportações: mesma data e TOT == valor do OFX
            if grupo_encontrado is None:
                for (d_g, _id_g), itens_g in grupos_tag_remoto.items():
                    if d_g != d_ofx:
                        continue
                    disp_g = [x for x in itens_g if not x["consumido"]]
                    if not disp_g:
                        continue
                    tot_tag_c = disp_g[0]["tag_div"]["valor_original_cents"]
                    if abs(tot_tag_c - v_ofx_c) <= 1:
                        grupo_encontrado = disp_g
                        break

            if grupo_encontrado:
                n_esp = max(x["tag_div"]["total_partes"] for x in grupo_encontrado)
                soma_c = sum(x["valor_cents"] for x in grupo_encontrado)
                resumo_partes = ", ".join(
                    f"{x['nome'] or 'Fatia'} ({formatar_reais_br(x['valor'])})"
                    for x in grupo_encontrado[:4]
                )
                for x in grupo_encontrado:
                    x["consumido"] = True

                if len(grupo_encontrado) == n_esp and abs(soma_c - v_ofx_c) <= 1:
                    resultado_camada[index] = (
                        "Duplicidade",
                        False,
                        f"Já consta no Web Locação (Dividido em {n_esp} partes: {resumo_partes})",
                    )
                else:
                    resultado_camada[index] = (
                        "Revisão",
                        False,
                        f"⚠️ Divisão incompleta no Web Locação: encontradas {len(grupo_encontrado)}/{n_esp} partes "
                        f"({formatar_reais_br(centavos_para_valor(soma_c))} de {formatar_reais_br(v_ofx)})",
                    )

        # =====================================================================
        # CAMADA 2: Reconhecimento via divisoes_lancadas local + confirmação no Web Locação
        # =====================================================================
        for index, row in df.iterrows():
            if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resultado_camada:
                continue
            ch_v2_cur = obter_chave_fitid(row)
            d_reg = _buscar_divisao_no_historico(row, ch_v2_cur, divisoes_lancadas)
            if not d_reg:
                continue
            fatias_reg = [f for f in d_reg.get("fatias", []) if isinstance(f, dict)]
            if not fatias_reg:
                continue

            d_ofx = str(row["Data"]).strip()
            v_ofx_c = valor_para_centavos(row["Valor (R$)"])
            v_ofx = centavos_para_valor(v_ofx_c)
            itens_casados_c2 = []
            usados_temp = set()

            for fat_r in fatias_reg:
                fv_c = valor_para_centavos(fat_r.get("valor", 0.0))
                fnm = str(fat_r.get("nome", "") or "").strip()
                # Prefere match por data + valor + nome compatível; fallback data + valor
                escolhido_i = None
                for i_p, it_p in enumerate(pool_remoto_itens):
                    if it_p["consumido"] or i_p in usados_temp or it_p["data"] != d_ofx:
                        continue
                    if it_p["valor_cents"] == fv_c and _nomes_compativeis_weblocacao(fnm, fnm, it_p["nome"]):
                        escolhido_i = i_p
                        break
                if escolhido_i is None:
                    for i_p, it_p in enumerate(pool_remoto_itens):
                        if it_p["consumido"] or i_p in usados_temp or it_p["data"] != d_ofx:
                            continue
                        if it_p["valor_cents"] == fv_c:
                            escolhido_i = i_p
                            break
                if escolhido_i is not None:
                    usados_temp.add(escolhido_i)
                    itens_casados_c2.append(pool_remoto_itens[escolhido_i])

            if itens_casados_c2:
                soma_c2 = sum(x["valor_cents"] for x in itens_casados_c2)
                for x in itens_casados_c2:
                    x["consumido"] = True
                if len(itens_casados_c2) == len(fatias_reg) and abs(soma_c2 - v_ofx_c) <= 1:
                    resultado_camada[index] = (
                        "Duplicidade",
                        False,
                        f"Já consta no Web Locação (Divisão confirmada pelo histórico · {len(fatias_reg)} partes)",
                    )
                else:
                    resultado_camada[index] = (
                        "Revisão",
                        False,
                        f"⚠️ Divisão incompleta no Web Locação (histórico): encontradas {len(itens_casados_c2)}/{len(fatias_reg)} partes "
                        f"({formatar_reais_br(centavos_para_valor(soma_c2))} de {formatar_reais_br(v_ofx)})",
                    )

        # =====================================================================
        # CAMADA 3: Casamento 1-para-1 Exato (Passada 1 por Nome + Passada 2 residual)
        # =====================================================================
        # Passada 1: Casamento exato por (Data, Valor) + compatibilidade de Nome (1 para 1)
        for index, row in df.iterrows():
            if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resultado_camada:
                continue
            d_ofx = str(row["Data"]).strip()
            v_ofx_c = valor_para_centavos(row["Valor (R$)"])
            nome_sis = str(row["Nome no Sistema"])
            memo_b = str(row["Descrição Banco (MEMO)"])
            for it_p in pool_remoto_itens:
                if it_p["consumido"] or it_p["data"] != d_ofx or it_p["valor_cents"] != v_ofx_c:
                    continue
                if it_p["nome"] and _nomes_compativeis_weblocacao(nome_sis, memo_b, it_p["nome"]):
                    it_p["consumido"] = True
                    resultado_camada[index] = ("Duplicidade", False, f"Já consta no Web Locação ({it_p['nome']})")
                    break

        # Passada 2: Casamento residual 1-para-1 (quando lançado com nome manual diferente, sem conflito de pessoa)
        for index, row in df.iterrows():
            if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resultado_camada:
                continue
            d_ofx = str(row["Data"]).strip()
            v_ofx_c = valor_para_centavos(row["Valor (R$)"])
            nome_sis = str(row["Nome no Sistema"])
            memo_b = str(row["Descrição Banco (MEMO)"])
            for it_p in pool_remoto_itens:
                if it_p["consumido"] or it_p["data"] != d_ofx or it_p["valor_cents"] != v_ofx_c:
                    continue
                if not _ha_conflito_pessoa_conhecida(nome_sis, memo_b, it_p["nome"]):
                    it_p["consumido"] = True
                    sufixo_nm = f" ({it_p['nome']})" if it_p["nome"] else ""
                    resultado_camada[index] = ("Duplicidade", False, f"Já consta no Web Locação{sufixo_nm}")
                    break

        # =====================================================================
        # UNIÃO CONSERVADORA (ANTES DA CAMADA 4): Histórico Local
        # Garante que a varredura remota nunca ressuscite lançamentos já bloqueados localmente
        # =====================================================================
        res_hist_pos = _verificar_duplicidades_historico_local(
            df,
            destinos_base,
            hist,
            indices_ja_resolvidos=set(resultado_camada.keys()),
            modo_pos_varredura=True,
        )
        resultado_camada.update(res_hist_pos)

        # =====================================================================
        # CAMADA 4: Alerta Inteligente de Soma Aproximada / Divisão Manual Suspeita
        # (COM FILTRO ANTI-FALSO-POSITIVO MULTI-BANCO — NUNCA marca como Duplicidade!)
        # =====================================================================
        # Monta pool consumível de lançamentos individuais já conhecidos em registros_lancados
        # para excluir sobras legítimas de outros bancos na mesma data (ex.: 26 itens do Bradesco vs Stone).
        hist_reg_usados = set()
        candidatos_por_data = {}
        for it_p in pool_remoto_itens:
            if it_p["consumido"] or it_p["tag_div"] is not None:
                continue
            pertence_outro_lancamento = False
            for idx_hr, hr in enumerate(registros_hist_lancados):
                if idx_hr in hist_reg_usados:
                    continue
                if str(hr.get("data", "")).strip() != it_p["data"]:
                    continue
                if valor_para_centavos(hr.get("valor", 0.0)) != it_p["valor_cents"]:
                    continue
                nm_hr = str(hr.get("nome", "") or "").strip()
                if _nomes_compativeis_weblocacao(nm_hr, nm_hr, it_p["nome"]):
                    hist_reg_usados.add(idx_hr)
                    pertence_outro_lancamento = True
                    break
            if not pertence_outro_lancamento:
                candidatos_por_data.setdefault(it_p["data"], []).append(it_p)

        for index, row in df.iterrows():
            if index not in destinos_base or destinos_base[index][0] == "Duplicidade" or index in resultado_camada:
                continue
            v_ofx_c = valor_para_centavos(row["Valor (R$)"])
            v_ofx = centavos_para_valor(v_ofx_c)
            if v_ofx < 20.00:
                continue
            d_ofx = str(row["Data"]).strip()
            cands = candidatos_por_data.get(d_ofx, [])
            if not (2 <= len(cands) <= 12):
                continue

            tol_reais = max(
                TOLERANCIA_SOMA_MIN_REAIS,
                min(v_ofx * TOLERANCIA_SOMA_PCT, TOLERANCIA_SOMA_MAX_REAIS),
            )
            tol_c = valor_para_centavos(tol_reais)

            melhor_comb = None
            melhor_diff_c = None
            melhor_soma_c = 0
            max_k = min(4, len(cands))
            for k in range(2, max_k + 1):
                achou_neste_k = False
                for comb in itertools.combinations(cands, k):
                    s_c = sum(x["valor_cents"] for x in comb)
                    diff_c = abs(s_c - v_ofx_c)
                    if diff_c <= tol_c:
                        if melhor_comb is None or diff_c < melhor_diff_c:
                            melhor_comb = comb
                            melhor_diff_c = diff_c
                            melhor_soma_c = s_c
                            achou_neste_k = True
                if achou_neste_k:
                    break

            if melhor_comb is not None:
                desc_partes = " + ".join(
                    f"{x['nome'] or 'Item'} ({formatar_reais_br(x['valor'])})"
                    for x in melhor_comb
                )
                resultado_camada[index] = (
                    "Revisão",
                    False,
                    f"⚠️ Possível correspondência com soma no Web Locação: {desc_partes} = "
                    f"{formatar_reais_br(centavos_para_valor(melhor_soma_c))} "
                    f"(dif. {formatar_reais_br(centavos_para_valor(melhor_diff_c))})",
                )

        # Aplica resultados finais das 4 camadas no DataFrame
        for index, row in df.iterrows():
            if index not in destinos_base:
                continue
            g_base, det_base = destinos_base[index]
            if g_base == "Duplicidade":
                df.at[index, "Grupo"] = g_base
                df.at[index, "Detalhe"] = det_base
            elif index in resultado_camada:
                g_res, lanc_res, det_res = resultado_camada[index]
                df.at[index, "Lançar?"] = lanc_res
                df.at[index, "Grupo"] = g_res
                df.at[index, "Detalhe"] = det_res
            else:
                df.at[index, "Grupo"] = g_base
                df.at[index, "Detalhe"] = det_base
    else:
        # Antes da varredura remota: motor único de Histórico Local (divisões + identidade exata + fallback 1-para-1)
        res_hist_pre = _verificar_duplicidades_historico_local(
            df,
            destinos_base,
            hist,
            indices_ja_resolvidos=None,
            modo_pos_varredura=False,
        )
        for index, row in df.iterrows():
            if index not in destinos_base:
                continue
            g_base, det_base = destinos_base[index]
            if g_base == "Duplicidade":
                df.at[index, "Grupo"] = g_base
                df.at[index, "Detalhe"] = det_base
            elif index in res_hist_pre:
                g_res, lanc_res, det_res = res_hist_pre[index]
                df.at[index, "Lançar?"] = lanc_res
                df.at[index, "Grupo"] = g_res
                df.at[index, "Detalhe"] = det_res
            else:
                df.at[index, "Grupo"] = g_base
                df.at[index, "Detalhe"] = det_base

    return df

def filtrar_por_busca(df, termo):
    """Filtra lançamentos por palavra-chave (sem acento), pessoa, categoria, data ou valor exato."""
    if df.empty or not termo or not str(termo).strip():
        return df

    t_raw = str(termo).strip()
    t_norm = sem_acentos(t_raw)
    t_val_limpo = t_raw.replace("R$", "").replace("r$", "").replace(" ", "")
    t_val_ponto = t_val_limpo.replace(".", "").replace(",", ".") if "," in t_val_limpo else t_val_limpo

    mask = pd.Series(False, index=df.index)
    for idx, row in df.iterrows():
        val_num = float(row["Valor (R$)"])
        val_virgula = f"{val_num:.2f}".replace(".", ",")
        val_br_milhar = f"{val_num:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        val_ponto = f"{val_num:.2f}"
        val_inteiro = str(int(val_num)) if val_num.is_integer() else ""

        campos_texto = " | ".join([
            sem_acentos(row.get("Data", "")),
            sem_acentos(row.get("Descrição Banco (MEMO)", "")),
            sem_acentos(row.get("Nome no Sistema", "")),
            sem_acentos(row.get("Categoria", "")),
            sem_acentos(row.get("Grupo", "")),
            sem_acentos(row.get("Detalhe", "")),
            sem_acentos(row.get("FITID", "")),
            val_virgula,
            val_br_milhar,
            val_ponto
        ])

        if t_norm in campos_texto or t_raw in campos_texto:
            mask.loc[idx] = True
        elif t_val_ponto and (t_val_ponto == val_ponto or t_val_ponto == val_inteiro or t_val_limpo == val_virgula):
            mask.loc[idx] = True

    return df[mask]
