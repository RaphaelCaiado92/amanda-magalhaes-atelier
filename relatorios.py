import os
import re
import html
import json
import hashlib
import ssl
import urllib.request
from datetime import date, datetime
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import config as cfg_mod
from config import sem_acentos, obter_data_uri_logo
from weblocacao_service import extrair_dre_e_caixa_weblocacao
from gemini_service import (
    NOME_DIRETOR_IA,
    obter_gemini_api_key,
    gerar_parecer_executivo_dre_caixa,
    chamar_gemini_api,
    montar_contexto_completo_atelier,
    converter_markdown_para_html_parecer,
    publicar_relatorio_via_google,
    renderizar_painel_config_google_e_gemini,
    transcrever_audio_raphinha
)
from auth_service import usuario_tem_permissao

ARQUIVO_ULTIMO_DRE = getattr(cfg_mod, "ARQUIVO_ULTIMO_DRE", "ultimo_dre_weblocacao.xls")
ARQUIVO_META_DRE = getattr(cfg_mod, "ARQUIVO_META_DRE", "meta_dre_weblocacao.json")
ARQUIVO_CONFIG_SHARE = "config_compartilhamento.json"

MESES_CURTOS = {
    1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr",
    5: "Mai", 6: "Jun", 7: "Jul", 8: "Ago",
    9: "Set", 10: "Out", 11: "Nov", 12: "Dez"
}

MESES_EXTENSO = {
    1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
    5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
    9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro"
}

CENTROS_CUSTO_CONHECIDOS = {
    "ADMINISTRATIVO",
    "LOGISTICA",
    "MARKETING",
    "PRODUCAO",
    "RH",
    "SOCIOS",
    "INFRAESTRUTURA"
}


def _converter_valor_br(texto_celula):
    """Converte uma string numérica brasileira (ex: '85.142,50' ou '-5052,58') em float."""
    if not texto_celula:
        return 0.0
    limpo = re.sub(r"<[^>]+>", "", str(texto_celula))
    limpo = html.unescape(limpo).replace("\xa0", " ").replace("R$", "").replace("%", "").strip()
    if not limpo or limpo == "-":
        return 0.0
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return round(float(limpo), 2)
    except ValueError:
        return 0.0


def _limpar_texto_html(texto_bruto):
    """Remove tags HTML, decodifica entidades e normaliza espaços."""
    sem_tags = re.sub(r"<[^>]+>", "", str(texto_bruto or ""))
    decodificado = html.unescape(sem_tags).replace("\xa0", " ")
    return re.sub(r"\s+", " ", decodificado).strip()


def processar_caixa_por_competencia(arquivos_caixa_dict, competencias_sel):
    """
    Lê as planilhas mensais de Fechamento de Caixa (.xlsx) extraídas do Web Locação
    e calcula, para cada competência (MM/AAAA), todos os indicadores de Caixa x DRE:
    - Total que entrou no Caixa (Locação vs Venda)
    - Recebido de contratos do próprio mês vs Recebido de contratos de meses anteriores
    - Dinheiro disponível imediato (PIX + Dinheiro + Débito) vs Cartão de Crédito (1x a 6x)
    - Itens de auditoria/conferência do Caixa (pagamentos zerados, datas divergentes, retroativos)
    """
    n_meses = len(competencias_sel)
    zeros = lambda: [0.0] * n_meses

    cx = {
        "tem_caixa": False,
        "tot": zeros(),
        "loc": zeros(),
        "ven": zeros(),
        "qtd": [0] * n_meses,
        "mes_atual_tot": zeros(),
        "mes_atual_loc": zeros(),
        "mes_atual_ven": zeros(),
        "mes_ant_tot": zeros(),
        "mes_ant_loc": zeros(),
        "mes_ant_ven": zeros(),
        "imediato": zeros(),
        "pix": zeros(),
        "dinheiro": zeros(),
        "debito": zeros(),
        "credito": zeros(),
        "voucher": zeros(),
        "cred_1x": zeros(),
        "cred_2x": zeros(),
        "cred_3x": zeros(),
        "cred_4x_mais": zeros(),
        "retroativos_tot": zeros(),
        "alertas_caixa": []
    }

    if not arquivos_caixa_dict:
        return cx

    pgtos_zerados_lista = []
    datas_divergentes_qtd = 0
    retroativos_contratos = []

    for idx_m, comp_str in enumerate(competencias_sel):
        caminho = arquivos_caixa_dict.get(comp_str)
        if caminho and not os.path.exists(caminho):
            # Fallback multi-plataforma (Windows Local <-> Linux Cloud): busca na pasta local 'caixa_extraido/'
            nome_base = os.path.basename(str(caminho).replace("\\", "/"))
            caminho_rel = os.path.join("caixa_extraido", nome_base)
            if os.path.exists(caminho_rel):
                caminho = caminho_rel
        if not caminho or not os.path.exists(caminho):
            comp_limpa = str(comp_str).replace("/", "_")
            caminho_padrao = os.path.join("caixa_extraido", f"FechamentoCaixa_{comp_limpa}.xlsx")
            if os.path.exists(caminho_padrao):
                caminho = caminho_padrao
            else:
                continue

        try:
            mes_ref, ano_ref = [int(x) for x in comp_str.split("/")]
        except Exception:
            mes_ref, ano_ref = 0, 0

        try:
            df_rec = pd.read_excel(caminho, sheet_name=0)
        except Exception:
            continue

        if df_rec.empty or "ValorPagamento" not in df_rec.columns:
            continue

        cx["tem_caixa"] = True
        df_rec["ValorPagamento"] = pd.to_numeric(df_rec["ValorPagamento"], errors="coerce").fillna(0.0)
        df_rec["ValorPendente"] = pd.to_numeric(df_rec.get("ValorPendente", 0.0), errors="coerce").fillna(0.0)
        df_rec["ValorTotal"] = pd.to_numeric(df_rec.get("ValorTotal", 0.0), errors="coerce").fillna(0.0)

        op_str = df_rec.get("Operacao", pd.Series("", index=df_rec.index)).astype(str).map(sem_acentos)
        fp_str = df_rec.get("FormaPagamento", pd.Series("", index=df_rec.index)).astype(str).map(sem_acentos)

        mask_loc = op_str.str.contains("LOCAC", na=False)
        mask_ven = op_str.str.contains("VENDA", na=False)

        tot_m = round(float(df_rec["ValorPagamento"].sum()), 2)
        loc_m = round(float(df_rec.loc[mask_loc, "ValorPagamento"].sum()), 2)
        ven_m = round(float(df_rec.loc[mask_ven, "ValorPagamento"].sum()), 2)

        cx["tot"][idx_m] = tot_m
        cx["loc"][idx_m] = loc_m
        cx["ven"][idx_m] = ven_m
        cx["qtd"][idx_m] = int((df_rec["ValorPagamento"] > 0).sum())

        # Separação entre contratos do próprio mês vs contratos de meses anteriores
        dt_contr = pd.to_datetime(df_rec.get("DataContratoOuVenda"), errors="coerce")
        if mes_ref and ano_ref:
            mask_proprio_mes = (dt_contr.dt.year == ano_ref) & (dt_contr.dt.month == mes_ref)
        else:
            mask_proprio_mes = pd.Series(True, index=df_rec.index)

        cx["mes_atual_loc"][idx_m] = round(float(df_rec.loc[mask_proprio_mes & mask_loc, "ValorPagamento"].sum()), 2)
        cx["mes_atual_ven"][idx_m] = round(float(df_rec.loc[mask_proprio_mes & mask_ven, "ValorPagamento"].sum()), 2)
        cx["mes_atual_tot"][idx_m] = round(cx["mes_atual_loc"][idx_m] + cx["mes_atual_ven"][idx_m], 2)

        cx["mes_ant_loc"][idx_m] = round(float(df_rec.loc[(~mask_proprio_mes) & mask_loc, "ValorPagamento"].sum()), 2)
        cx["mes_ant_ven"][idx_m] = round(float(df_rec.loc[(~mask_proprio_mes) & mask_ven, "ValorPagamento"].sum()), 2)
        cx["mes_ant_tot"][idx_m] = round(cx["mes_ant_loc"][idx_m] + cx["mes_ant_ven"][idx_m], 2)

        # Separação por Forma de Pagamento (Disponível Imediato vs Cartão de Crédito)
        mask_pix = fp_str.str.contains("PIX", na=False)
        mask_din = fp_str.str.contains("DINHEIRO", na=False)
        mask_deb = fp_str.str.contains("DEBITO", na=False)
        mask_cred = fp_str.str.contains("CREDITO", na=False)
        mask_outros = ~(mask_pix | mask_din | mask_deb | mask_cred)

        val_pix = round(float(df_rec.loc[mask_pix, "ValorPagamento"].sum()), 2)
        val_din = round(float(df_rec.loc[mask_din, "ValorPagamento"].sum()), 2)
        val_deb = round(float(df_rec.loc[mask_deb, "ValorPagamento"].sum()), 2)
        val_cred = round(float(df_rec.loc[mask_cred, "ValorPagamento"].sum()), 2)
        val_outros = round(float(df_rec.loc[mask_outros, "ValorPagamento"].sum()), 2)

        cx["pix"][idx_m] = val_pix
        cx["dinheiro"][idx_m] = val_din
        cx["debito"][idx_m] = val_deb
        cx["imediato"][idx_m] = round(val_pix + val_din + val_deb, 2)
        cx["credito"][idx_m] = val_cred
        cx["voucher"][idx_m] = val_outros

        mask_1x = mask_cred & fp_str.str.contains(r"1\s*X", regex=True, na=False)
        mask_2x = mask_cred & fp_str.str.contains(r"2\s*X", regex=True, na=False)
        mask_3x = mask_cred & fp_str.str.contains(r"3\s*X", regex=True, na=False)
        mask_4m = mask_cred & ~(mask_1x | mask_2x | mask_3x)

        cx["cred_1x"][idx_m] = round(float(df_rec.loc[mask_1x, "ValorPagamento"].sum()), 2)
        cx["cred_2x"][idx_m] = round(float(df_rec.loc[mask_2x, "ValorPagamento"].sum()), 2)
        cx["cred_3x"][idx_m] = round(float(df_rec.loc[mask_3x, "ValorPagamento"].sum()), 2)
        cx["cred_4x_mais"][idx_m] = round(float(df_rec.loc[mask_4m, "ValorPagamento"].sum()), 2)

        # Auditoria: pagamentos lançados com R$ 0 e saldo pendente
        zerados = df_rec[(df_rec["ValorPagamento"] <= 0) & (df_rec["ValorPendente"] > 0)]
        for _, r_z in zerados.iterrows():
            cod_z = str(r_z.get("Codigo", "")).strip()
            pend_z = float(r_z.get("ValorPendente", 0.0))
            pg_z = str(r_z.get("FormaPagamento", "")).strip()
            pgtos_zerados_lista.append(f"Contrato {cod_z} ({comp_str}): lançado em {pg_z} com R$ 0 e R$ {pend_z:,.2f} pendentes")

        # Auditoria: DataInclusaoPagamento != DataPagamento
        dt_pg = pd.to_datetime(df_rec.get("DataPagamento"), errors="coerce").dt.date
        dt_in = pd.to_datetime(df_rec.get("DataInclusaoPagamento"), errors="coerce").dt.date
        diverg = (dt_pg.notna() & dt_in.notna() & (dt_pg != dt_in)).sum()
        datas_divergentes_qtd += int(diverg)

        # Segunda aba: Resumo retroativos_ou_futuros
        try:
            xl_file = pd.ExcelFile(caminho)
            if len(xl_file.sheet_names) > 1:
                df_ret = pd.read_excel(caminho, sheet_name=1)
                if not df_ret.empty and "ValorPagamento" in df_ret.columns:
                    vals_ret = pd.to_numeric(df_ret["ValorPagamento"], errors="coerce").fillna(0.0)
                    cx["retroativos_tot"][idx_m] = round(float(vals_ret.sum()), 2)
                    cods_rec = set(df_rec["Codigo"].astype(str).str.strip())
                    for _, r_ret in df_ret.iterrows():
                        c_r = str(r_ret.get("Codigo", "")).strip()
                        v_r = float(pd.to_numeric(r_ret.get("ValorPagamento", 0.0), errors="coerce") or 0.0)
                        if c_r and c_r not in cods_rec and v_r > 0:
                            retroativos_contratos.append((c_r, v_r, comp_str))
        except Exception:
            pass

    if pgtos_zerados_lista:
        cx["alertas_caixa"].append([
            "Pagamento zerado no Caixa",
            "média",
            f"{len(pgtos_zerados_lista)} ocorrência(s)",
            0,
            " · ".join(pgtos_zerados_lista[:4])
        ])
    if retroativos_contratos:
        soma_ret_fora = sum(x[1] for x in retroativos_contratos)
        cods_txt = ", ".join(x[0] for x in retroativos_contratos[:5])
        cx["alertas_caixa"].append([
            "Retroativos fora do total principal",
            "média",
            f"Contratos ({cods_txt})",
            round(soma_ret_fora, 2),
            "Constam apenas na aba secundária de retroativos/futuros da planilha de Caixa."
        ])
    if datas_divergentes_qtd > 0:
        cx["alertas_caixa"].append([
            "Datas de inclusão divergentes no Caixa",
            "baixa",
            f"{datas_divergentes_qtd} pagamento(s) com data de lançamento diferente da data de pagamento",
            0,
            "Pagamentos registrados no sistema em data posterior ou anterior ao pagamento efetivo."
        ])

    return cx


def parse_dre_html_weblocacao(conteudo_html, data_inicio=None, data_fim=None, arquivos_caixa_dict=None):
    """
    Processa o HTML/XLS bruto extraído do Web Locação (tabela de DRE) + planilhas mensais do Caixa
    e retorna o dicionário estruturado completo para o relatório interativo do Claude.
    """
    if not conteudo_html:
        raise ValueError("Conteúdo do DRE vazio.")

    padrao_comp = re.findall(r"<th[^>]*>\s*(\d{2}/\d{4})\s*</th>", conteudo_html, flags=re.IGNORECASE)
    if not padrao_comp:
        raise ValueError("Não foram encontradas colunas mensais (MM/AAAA) na tabela do DRE.")

    competencias_todas = list(padrao_comp)
    num_meses_total = len(competencias_todas)

    bloco_tbody = re.search(r"<tbody[^>]*>(.*?)</tbody>", conteudo_html, flags=re.DOTALL | re.IGNORECASE)
    html_linhas = bloco_tbody.group(1) if bloco_tbody else conteudo_html
    trs = re.findall(r"<tr([^>]*)>(.*?)</tr>", html_linhas, flags=re.DOTALL | re.IGNORECASE)

    fat_total = [0.0] * num_meses_total
    loc_total = [0.0] * num_meses_total
    ven_total = [0.0] * num_meses_total
    desp_total = [0.0] * num_meses_total
    res_total = [0.0] * num_meses_total
    grupos_brutos = []
    grupo_atual = None
    em_despesas = False

    for tr_attrs, tr_inner in trs:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr_inner, flags=re.DOTALL | re.IGNORECASE)
        if len(tds) < 1 + num_meses_total * 2:
            continue

        nome_linha = _limpar_texto_html(tds[0])
        if not nome_linha or nome_linha.upper() == "DRE":
            continue

        valores_mes = [
            _converter_valor_br(tds[1 + idx_m * 2])
            for idx_m in range(num_meses_total)
        ]

        nome_norm = sem_acentos(nome_linha)
        attrs_lower = tr_attrs.lower()

        if "FATURAMENTO BRUTO" in nome_norm:
            fat_total = valores_mes
            em_despesas = False
        elif not em_despesas and ("LOCACOES" in nome_norm or "LOCACAO" in nome_norm):
            loc_total = valores_mes
        elif not em_despesas and ("VENDAS" in nome_norm or "VENDA" in nome_norm):
            ven_total = valores_mes
        elif "(-) DESPESAS" in nome_norm or nome_norm == "DESPESAS":
            desp_total = valores_mes
            em_despesas = True
        elif "RESULTADO OPERACIONAL" in nome_norm or "(=) RESULTADO" in nome_norm:
            res_total = valores_mes
            em_despesas = False
        elif em_despesas:
            eh_grupo = (
                "warning" in attrs_lower
                or "#ffdead" in attrs_lower
                or nome_norm in CENTROS_CUSTO_CONHECIDOS
            )
            if eh_grupo:
                grupo_atual = [nome_linha, valores_mes, []]
                grupos_brutos.append(grupo_atual)
            else:
                if grupo_atual is None:
                    grupo_atual = ["Outras Despesas", [0.0] * num_meses_total, []]
                    grupos_brutos.append(grupo_atual)
                grupo_atual[2].append([nome_linha, valores_mes])

    indices_validos = list(range(num_meses_total))
    if data_inicio and data_fim:
        ym_ini = (data_inicio.year, data_inicio.month)
        ym_fim = (data_fim.year, data_fim.month)
        if ym_ini > ym_fim:
            ym_ini, ym_fim = ym_fim, ym_ini
        filtrados = []
        for idx_m, comp_str in enumerate(competencias_todas):
            try:
                m_c, a_c = [int(x) for x in comp_str.split("/")]
                if ym_ini <= (a_c, m_c) <= ym_fim:
                    filtrados.append(idx_m)
            except Exception:
                filtrados.append(idx_m)
        if filtrados:
            indices_validos = filtrados

    anos_distintos = {competencias_todas[i].split("/")[1] for i in indices_validos}
    multi_ano = len(anos_distintos) > 1

    meses_curtos = []
    meses_extenso = []
    competencias_sel = []

    for i in indices_validos:
        comp_str = competencias_todas[i]
        competencias_sel.append(comp_str)
        m_int, a_int = [int(x) for x in comp_str.split("/")]
        curto = MESES_CURTOS.get(m_int, comp_str)
        extenso = MESES_EXTENSO.get(m_int, comp_str)
        if multi_ano:
            curto = f"{curto}/{str(a_int)[-2:]}"
            extenso = f"{extenso}/{a_int}"
        meses_curtos.append(curto)
        meses_extenso.append(extenso)

    def _fatiar(lista_vals):
        return [round(float(lista_vals[i]), 2) for i in indices_validos]

    grupos_finais = []
    for nome_g, vals_g, itens_g in grupos_brutos:
        itens_fatiados = [
            [nome_i, _fatiar(vals_i)]
            for nome_i, vals_i in itens_g
        ]
        grupos_finais.append([nome_g, _fatiar(vals_g), itens_fatiados])

    dados_caixa = processar_caixa_por_competencia(arquivos_caixa_dict or {}, competencias_sel)

    return {
        "meses": meses_curtos,
        "meses_extenso": meses_extenso,
        "competencias": competencias_sel,
        "fat": _fatiar(fat_total),
        "loc": _fatiar(loc_total),
        "ven": _fatiar(ven_total),
        "desp": _fatiar(desp_total),
        "res": _fatiar(res_total),
        "g": grupos_finais,
        "cx": dados_caixa
    }


def gerar_html_relatorio_claude(dados_dre, parecer_gemini_md="", tema_inicial="claro"):
    """
    Gera o documento HTML interativo completo seguindo o layout executivo do Atelier
    (DRE + Cruzamento Caixa x DRE + Dinheiro Disponível + Simulador de Taxas +
    Despesas por Centro de Custo e Tipo de Pagamento + Comparar Períodos + Conferência),
    incluindo opcionalmente o Parecer Executivo gerado pelo Google Gemini IA e suporte a Tema Claro e Tema Escuro.
    """
    dados_json = json.dumps(dados_dre, ensure_ascii=False)
    classe_tema_body = ' class="dark"' if str(tema_inicial).lower() == "escuro" else ""
    bloco_gemini_html = ""
    if parecer_gemini_md and str(parecer_gemini_md).strip():
        html_conv = converter_markdown_para_html_parecer(parecer_gemini_md)
        bloco_gemini_html = f"""
  <section id="sec-gemini">
    <h2>Parecer Executivo · Consultoria Google Gemini IA</h2>
    <p class="lead">Análise automatizada do faturamento, fluxo de caixa real, liquidez e estrutura de despesas do Atelier.</p>
    <div class="box" style="border: 1.5px solid var(--rose); font-size: 14.5px;">
      {html_conv}
    </div>
  </section>
"""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Relatório DRE & Caixa | Amanda Magalhães Atelier</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Josefin+Sans:wght@300;400;500;600;700&family=Mrs+Saint+Delafield&display=swap" rel="stylesheet">
<style>
:root {{
  --rose: #c9917a;
  --peach: #edcfc0;
  --blush: #fdf6f2;
  --ink: #7a6560;
  --dark-ink: #5a4742;
  --line: #f1ddd5;
  --row-line: #faeee8;
  --neg: #b5655a;
  --ok: #529e72;
  --bg: #fdfbf9;
  --card-bg: #ffffff;
  --sticky-bg: rgba(255, 255, 255, 0.94);
}}
body.dark {{
  --rose: #d4a38e;
  --peach: #5a4941;
  --blush: #2a2421;
  --ink: #b8a69b;
  --dark-ink: #f4ece6;
  --line: #38302c;
  --row-line: #2d2623;
  --neg: #e07b6e;
  --ok: #68b888;
  --bg: #161312;
  --card-bg: #231e1c;
  --sticky-bg: rgba(29, 25, 23, 0.94);
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  font-family: 'Josefin Sans', Arial, sans-serif;
  color: var(--dark-ink);
  background-color: var(--bg);
  background-image: 
    radial-gradient(circle at 10% 20%, rgba(237, 207, 192, 0.16) 0%, transparent 40%),
    radial-gradient(circle at 90% 80%, rgba(201, 145, 122, 0.12) 0%, transparent 40%);
  background-attachment: fixed;
  line-height: 1.5;
  padding: 20px 16px 40px;
  transition: background-color 0.2s ease, color 0.2s ease;
}}
main {{
  max-width: 1080px;
  margin: 0 auto;
}}
header {{
  text-align: center;
  margin-bottom: 22px;
}}
header h1 {{
  font-family: 'Mrs Saint Delafield', cursive;
  font-size: 56px;
  font-weight: 400;
  color: var(--dark-ink);
  line-height: 1.1;
}}
.atelier {{
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.35em;
  color: var(--ink);
  margin-top: -6px;
}}
.sub {{
  font-size: 15px;
  color: var(--ink);
  margin-top: 6px;
  font-style: italic;
}}
.flt {{
  position: sticky;
  top: 0;
  z-index: 50;
  background: var(--sticky-bg);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--line);
  padding: 12px 16px;
  margin: 0 -16px 20px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: 15px;
}}
select, .bt, input.tx-in {{
  padding: 6px 12px;
  border: 1px solid var(--peach);
  border-radius: 10px;
  background: var(--card-bg);
  color: var(--dark-ink);
  font: inherit;
  cursor: pointer;
  outline: none;
  transition: all 0.2s ease;
}}
input.tx-in {{
  width: 72px;
  text-align: right;
  cursor: text;
}}
select:hover, .bt:hover {{
  background: var(--blush);
  border-color: var(--rose);
}}
.kpis {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 14px;
  margin-bottom: 24px;
}}
.kpi {{
  background: var(--card-bg);
  border: 1px solid var(--line);
  border-radius: 18px 4px 18px 4px;
  padding: 16px 18px;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.05);
}}
.kpi small {{
  display: block;
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--ink);
  margin-bottom: 4px;
}}
.kpi b {{
  font-size: 24px;
  font-weight: 700;
  color: var(--dark-ink);
}}
.kpi b.neg {{
  color: var(--neg);
}}
.kpi b.ok {{
  color: var(--ok);
}}
.kpi span {{
  display: block;
  font-size: 12px;
  color: var(--ink);
  margin-top: 4px;
}}
section {{
  margin-bottom: 32px;
}}
h2 {{
  font-size: 24px;
  font-weight: 600;
  color: var(--dark-ink);
  margin-bottom: 4px;
}}
h3 {{
  font-size: 18px;
  font-weight: 600;
  color: var(--dark-ink);
  margin: 18px 0 8px;
}}
.lead {{
  font-size: 14px;
  color: var(--ink);
  margin-bottom: 14px;
}}
.box {{
  background: var(--card-bg);
  border: 1px solid var(--line);
  border-radius: 18px 4px 18px 4px;
  padding: 20px;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.05);
}}
.box.scroll {{
  overflow-x: auto;
}}
.cv {{
  position: relative;
  height: 320px;
  width: 100%;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}}
th {{
  text-align: right;
  padding: 8px 10px;
  color: var(--ink);
  font-weight: 600;
  border-bottom: 1px solid var(--line);
}}
th:first-child, td:first-child {{
  text-align: left;
}}
td {{
  text-align: right;
  padding: 8px 10px;
  border-bottom: 1px solid var(--row-line);
  color: var(--dark-ink);
}}
tr.tot td {{
  font-weight: 700;
  border-top: 1px solid var(--line);
  border-bottom: 2px solid var(--line);
}}
td.neg, .up {{
  color: var(--neg);
  font-weight: 600;
}}
td.ok {{
  color: var(--ok);
  font-weight: 600;
}}
.cmpf {{
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  margin-bottom: 16px;
  font-size: 15px;
}}
.it {{
  padding: 8px 0;
  border-bottom: 1px solid var(--row-line);
}}
.it > div {{
  display: grid;
  grid-template-columns: 1fr 115px 65px 150px;
  align-items: center;
  gap: 8px;
}}
.s {{
  font-size: 12px;
  color: var(--ink);
  font-weight: 400;
}}
.trk {{
  background: var(--row-line);
  height: 6px;
  border-radius: 3px;
  overflow: hidden;
  margin-top: 4px;
}}
.trk i {{
  display: block;
  height: 100%;
  background: var(--rose);
  border-radius: 3px;
}}
.tag {{
  display: inline-block;
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--blush);
  color: var(--ink);
  margin-left: 6px;
}}
.tag.alta {{
  background: rgba(181, 101, 90, 0.16);
  color: var(--neg);
  font-weight: 600;
}}
details {{
  margin-bottom: 12px;
  border: 1px solid var(--line);
  border-radius: 12px 3px 12px 3px;
  padding: 12px 16px;
  background: var(--card-bg);
}}
summary {{
  cursor: pointer;
  display: grid;
  grid-template-columns: 1fr 120px 70px;
  gap: 10px;
  align-items: center;
  font-weight: 600;
}}
summary > span {{
  text-align: right;
}}
.grid2 {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}}
.grid3 {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}}
@media (max-width: 768px) {{
  .grid2 {{ grid-template-columns: 1fr; }}
  .it > div {{ grid-template-columns: 1fr 90px 55px; }}
}}
.fl {{
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 8px 0;
  border-bottom: 1px solid var(--row-line);
}}
.fl span.ok-mark {{
  font-weight: 700;
  color: var(--ok);
}}
.fl span.neg {{
  font-weight: 700;
  color: var(--neg);
}}
.fl.done {{
  opacity: 0.5;
  text-decoration: line-through;
}}
.note {{
  font-size: 13px;
  color: var(--ink);
  margin-top: 12px;
}}
footer {{
  text-align: center;
  font-size: 12px;
  color: var(--ink);
  margin-top: 40px;
}}
</style>
</head>
<body{classe_tema_body}>
<main>
  <header>
    <h1>Amanda Magalhães</h1>
    <div class="atelier">ATELIER</div>
    <p class="sub" id="sub"></p>
  </header>

  <div class="flt">
    <span>Período</span>
    <select id="de"></select>
    <span>até</span>
    <select id="ate"></select>
    <button class="bt" id="all">Período completo</button>
    <button class="bt" id="q1">1º trimestre</button>
    <button class="bt" id="q2">2º trimestre</button>
    <button class="bt" id="q3">3º trimestre</button>
    <button class="bt" id="btn-theme" style="margin-left:auto" onclick="document.body.classList.toggle('dark')">Alternar Tema Claro / Escuro</button>
  </div>

  <div class="kpis" id="kpis"></div>
{bloco_gemini_html}
  <section id="sec-caixa" style="display:none">
    <h2>Caixa × DRE (Dinheiro Real vs Faturamento)</h2>
    <p class="lead">Cruzamento entre o faturamento de competência (DRE) e o dinheiro efetivamente recebido no Fechamento de Caixa do período.</p>
    <div class="grid3" id="kpis-caixa"></div>
    <div class="box" style="margin-bottom:16px"><div class="cv"><canvas id="c_cx"></canvas></div></div>
    <div class="grid2" style="margin-bottom:16px">
      <div class="box" id="box-fp"></div>
      <div class="box" id="box-taxas">
        <h3 style="margin-top:0">Simulador de Taxas da Operadora (Cartão)</h3>
        <p class="s" style="margin-bottom:12px">As taxas vêm em 0% por padrão. Preencha as taxas médias das suas maquininhas para estimar o valor líquido real do Caixa.</p>
        <div class="cmpf" style="gap:10px;margin-bottom:12px">
          <span>Débito (%):</span><input type="number" step="0.1" min="0" max="30" value="0" class="tx-in" id="tx_deb">
          <span>Crédito 1x (%):</span><input type="number" step="0.1" min="0" max="30" value="0" class="tx-in" id="tx_c1">
          <span>Crédito 2x–3x (%):</span><input type="number" step="0.1" min="0" max="30" value="0" class="tx-in" id="tx_c23">
          <span>Crédito 4x+ (%):</span><input type="number" step="0.1" min="0" max="30" value="0" class="tx-in" id="tx_c4">
        </div>
        <div id="res-taxas"></div>
      </div>
    </div>
    <div class="box scroll" id="t_cx"></div>
  </section>

  <section>
    <h2>Locação e venda (DRE)</h2>
    <p class="lead">Faturamento de cada mês do período, dividido por tipo de operação.</p>
    <div class="box" style="margin-bottom:16px"><div class="cv"><canvas id="c1"></canvas></div></div>
    <div class="box scroll" id="tf"></div>
  </section>

  <section>
    <h2>Faturou e gastou</h2>
    <p class="lead">Faturamento, despesas e resultado operacional.</p>
    <div class="box" style="margin-bottom:16px"><div class="cv"><canvas id="c2"></canvas></div></div>
    <div class="box scroll" id="tr"></div>
  </section>

  <section>
    <h2>Para onde vai o dinheiro</h2>
    <p class="lead">Despesas do período por centro de custo e, abaixo, por tipo de pagamento.</p>
    <div class="box" style="margin-bottom:16px"><div class="cv"><canvas id="c3"></canvas></div></div>
    <h2 style="font-size:20px;margin:24px 0 10px">Maiores custos, item a item</h2>
    <div class="box" id="rk" style="margin-bottom:16px"></div>
    <h2 style="font-size:20px;margin:24px 0 10px">Dentro de cada centro de custo</h2>
    <div class="box" id="desp"></div>
  </section>

  <section>
    <h2>Comparar períodos</h2>
    <p class="lead">Escolha dois períodos, um mês ou vários, e veja o que mudou entre eles.</p>
    <div class="box">
      <div class="cmpf">
        <b>A</b><select id="a1"></select><span>até</span><select id="a2"></select>
        <b style="margin-left:14px">B</b><select id="b1"></select><span>até</span><select id="b2"></select>
      </div>
      <div id="cmp"></div>
    </div>
  </section>

  <section>
    <h2>Conferência</h2>
    <p class="lead" id="lead-conf">Cruzamentos automáticos e itens que merecem uma olhada.</p>
    <div class="grid2">
      <div class="box" id="chk"></div>
      <div class="box" id="flg"></div>
    </div>
  </section>

  <footer id="rodape-fonte">Fonte: DRE e Fechamento de Caixa extraídos do sistema Web Locação.</footer>
</main>

<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<script>
(async function iniciarRelatorio() {{
  if (typeof Chart === "undefined") {{
    try {{
      const txt = await fetch("https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js").then(r => r.text());
      (0, eval)(txt);
    }} catch (e) {{}}
  }}

  const D = {dados_json};
  const CX = D.cx || {{ tem_caixa: false }};
  const temCX = Boolean(CX.tem_caixa);
  const M = D.meses;
  const MF = D.meses_extenso || D.meses;
  const R = v => (v < 0 ? "-" : "") + "R$ " + Math.abs(Number(v || 0)).toLocaleString("pt-BR", {{minimumFractionDigits: 2, maximumFractionDigits: 2}});
  const P = (a, b) => b ? (a / b * 100).toFixed(1).replace(".", ",") + "%" : "–";
  const $ = id => document.getElementById(id);
  const sum = a => (a || []).reduce((t, x) => t + Number(x || 0), 0);
  const brl = x => "R$ " + Number(x || 0).toLocaleString("pt-BR", {{maximumFractionDigits: 0}});
  const rg = (a, b) => {{ a = +a; b = +b; if (a > b) [a, b] = [b, a]; return Array.from({{length: b - a + 1}}, (_, i) => a + i); }};
  const sl = (arr, ix) => sum(ix.map(i => (arr && arr[i]) || 0));
  const lab = ix => ix.length == 1 ? MF[ix[0]] : M[ix[0]] + " a " + M[ix[ix.length - 1]];
  const kp = (k, v, s, cls) => `<div class="kpi"><small>${{k}}</small><b class="${{cls || ""}}">${{v}}</b><span>${{s}}</span></div>`;

  const ultimoIdx = Math.max(0, M.length - 1);
  ["de", "ate", "a1", "a2", "b1", "b2"].forEach(id => $(id).innerHTML = MF.map((m, i) => `<option value="${{i}}">${{m}}</option>`).join(""));
  $("de").value = 0;
  $("ate").value = ultimoIdx;
  $("a1").value = $("a2").value = 0;
  $("b1").value = $("b2").value = Math.min(3, ultimoIdx);

  if (M.length < 4) $("q2").style.display = "none";
  if (M.length < 7) $("q3").style.display = "none";

  const CH = {{}};
  const mk = (id, cfg) => {{ if (typeof Chart === "undefined") return; if (CH[id]) CH[id].destroy(); CH[id] = new Chart($(id), cfg); }};
  if (typeof Chart !== "undefined") {{
    Chart.defaults.font.family = "'Josefin Sans', Arial, sans-serif";
    Chart.defaults.font.size = 13;
    Chart.defaults.color = "#7a6560";
  }}
  const lg = {{ position: "bottom", labels: {{ usePointStyle: true, boxWidth: 12 }} }};
  const tt = c => " " + c.dataset.label + ": " + brl(c.parsed.y);
  const sc = s => ({{ x: {{ stacked: s, grid: {{ display: false }} }}, y: {{ stacked: s, grid: {{ color: "#f1ddd5" }}, ticks: {{ callback: x => x >= 1000 || x <= -1000 ? x / 1000 + " mil" : x }} }} }});
  const op = {{ responsive: true, maintainAspectRatio: false, plugins: {{ legend: lg, tooltip: {{ callbacks: {{ label: tt }} }} }} }};
  const cols = ["#c9917a", "#edcfc0", "#7a6560", "#e3b5a1", "#a08d87", "#f1ddd5", "#b5655a"];
  const row = (n, a, f, tot) => `<tr><td>${{n}}</td>${{a.map(x => `<td>${{f(x)}}</td>`).join("")}}${{tot != null ? `<td><b>${{tot}}</b></td>` : ""}}</tr>`;

  function calcTaxas(ix) {{
    if (!temCX) return;
    const totCx = sl(CX.tot, ix), imed = sl(CX.imediato, ix), deb = sl(CX.debito, ix);
    const c1 = sl(CX.cred_1x, ix), c23 = sl(CX.cred_2x, ix) + sl(CX.cred_3x, ix), c4 = sl(CX.cred_4x_mais, ix);
    const tDeb = parseFloat($("tx_deb").value || 0) / 100;
    const tC1 = parseFloat($("tx_c1").value || 0) / 100;
    const tC23 = parseFloat($("tx_c23").value || 0) / 100;
    const tC4 = parseFloat($("tx_c4").value || 0) / 100;

    const descTotal = deb * tDeb + c1 * tC1 + c23 * tC23 + c4 * tC4;
    const cxLiquido = totCx - descTotal;
    const despPer = sl(D.desp, ix);
    const resLiq = cxLiquido - despPer;

    $("res-taxas").innerHTML = `
      <div class="it"><div><span>Total Bruto no Caixa</span><span><b>${{R(totCx)}}</b></span><span>100%</span><span class="s">PIX + Din + Déb + Créd</span></div></div>
      <div class="it"><div><span>(-) Taxas estimadas de cartão</span><span class="${{descTotal > 0 ? "up" : ""}}">${{R(-descTotal)}}</span><span>${{P(descTotal, totCx)}}</span><span class="s">Desconto maquininha</span></div></div>
      <div class="it"><div><span><b>(=) Caixa Líquido Real</b></span><span><b>${{R(cxLiquido)}}</b></span><span>${{P(cxLiquido, totCx)}}</span><span class="s">Disponível + Crédito líq.</span></div></div>
      <div class="it" style="border-bottom:none"><div><span><b>Resultado Caixa Líquido − Despesas</b></span><span class="${{resLiq < 0 ? "up" : ""}}"><b>${{R(resLiq)}}</b></span><span>${{P(resLiq, cxLiquido)}}</span><span class="s">Contra ${{R(despPer)}} de despesas</span></div></div>
    `;
  }}

  function main() {{
    const ix = rg($("de").value, $("ate").value), N = ix.length, ms = ix.map(i => M[i]), pick = a => ix.map(i => a[i]);
    const FT = sl(D.fat, ix), LT = sl(D.loc, ix), VT = sl(D.ven, ix), DT = sl(D.desp, ix), RT = sl(D.res, ix);
    $("sub").textContent = (ix.length == 1 ? MF[ix[0]] : MF[ix[0]] + " a " + MF[ix[N - 1]]) + " de 2026, DRE" + (temCX ? " & Fechamento de Caixa" : "");

    if (temCX) {{
      const CXT = sl(CX.tot, ix), CXL = sl(CX.loc, ix), CXV = sl(CX.ven, ix), CXQ = sl(CX.qtd, ix);
      const CXI = sl(CX.imediato, ix), CXC = sl(CX.credito, ix);
      const RCX = CXT - DT;
      $("kpis").innerHTML =
        kp("Faturou (DRE)", R(FT), "locação " + P(LT, FT) + " · venda " + P(VT, FT)) +
        kp("Entrou no Caixa", R(CXT), "locação " + P(CXL, CXT) + " · venda " + P(CXV, CXT) + " (" + CXQ + " pgtos)", "ok") +
        kp("Dinheiro Imediato", R(CXI), P(CXI, CXT) + " em PIX/Din/Déb · " + R(CXC) + " crédito") +
        kp("Despesas (DRE)", R(DT), P(DT, FT) + " do fat. · " + P(DT, CXT) + " do caixa") +
        kp("Resultado DRE", R(RT), "Margem " + P(RT, FT) + " (competência)", RT < 0 ? "neg" : "") +
        kp("Resultado Caixa", R(RCX), "Caixa menos despesas (" + P(RCX, CXT) + ")", RCX < 0 ? "neg" : "ok");

      $("sec-caixa").style.display = "block";
      const difCxFat = CXT - FT;
      const maTot = sl(CX.mes_atual_tot, ix), maLoc = sl(CX.mes_atual_loc, ix), maVen = sl(CX.mes_atual_ven, ix);
      const anTot = sl(CX.mes_ant_tot, ix), anLoc = sl(CX.mes_ant_loc, ix), anVen = sl(CX.mes_ant_ven, ix);

      $("kpis-caixa").innerHTML =
        kp("Diferença Caixa vs DRE", (difCxFat >= 0 ? "+" : "") + R(difCxFat), difCxFat >= 0 ? "O caixa recebeu a mais que o faturado no período" : "Faturamento maior que o recebido à vista/parcelas no período", difCxFat < 0 ? "neg" : "ok") +
        kp("Recebido do Próprio Mês", R(maTot), `Locação: ${{R(maLoc)}} · Venda: ${{R(maVen)}} (${{P(maTot, CXT)}} do caixa)`) +
        kp("Recebido de Meses Anteriores", R(anTot), `Locação: ${{R(anLoc)}} · Venda: ${{R(anVen)}} (${{P(anTot, CXT)}} do caixa)`);

      mk("c_cx", {{
        data: {{
          labels: ms,
          datasets: [
            {{ type: "bar", label: "Entrou no Caixa (Total)", data: pick(CX.tot), backgroundColor: "#c9917a", borderRadius: 3 }},
            {{ type: "bar", label: "Dinheiro Imediato (PIX/Din/Déb)", data: pick(CX.imediato), backgroundColor: "#529e72", borderRadius: 3 }},
            {{ type: "line", label: "Faturamento (DRE)", data: pick(D.fat), borderColor: "#7a6560", backgroundColor: "#7a6560", borderDash: [5, 4], tension: .3 }}
          ]
        }},
        options: {{ ...op, scales: sc(false) }}
      }});

      const fItens = [
        ["PIX (Imediato na conta)", sl(CX.pix, ix)],
        ["Dinheiro (Espécie)", sl(CX.dinheiro, ix)],
        ["Cartão de Débito", sl(CX.debito, ix)],
        ["Cartão de Crédito 1x", sl(CX.cred_1x, ix)],
        ["Cartão de Crédito 2x", sl(CX.cred_2x, ix)],
        ["Cartão de Crédito 3x", sl(CX.cred_3x, ix)],
        ["Cartão de Crédito 4x a 6x", sl(CX.cred_4x_mais, ix)],
        ["Voucher Loja / Outros", sl(CX.voucher || [], ix)]
      ].filter(x => x[1] > 0);
      const maxFp = fItens.length ? Math.max(...fItens.map(x => x[1])) : 1;

      $("box-fp").innerHTML = `<h3 style="margin-top:0">Entradas por Forma de Pagamento</h3>` +
        `<p class="s" style="margin-bottom:10px">Disponível imediato (PIX + Dinheiro + Débito): <b>${{R(CXI)}} (${{P(CXI, CXT)}})</b> · Cartão de Crédito: <b>${{R(CXC)}} (${{P(CXC, CXT)}})</b></p>` +
        fItens.map(f => `<div class="it"><div style="grid-template-columns:1fr 110px 60px"><span>${{f[0]}}</span><span>${{R(f[1])}}</span><span>${{P(f[1], CXT)}}</span></div><div class="trk"><i style="width:${{f[1] / maxFp * 100}}%"></i></div></div>`).join("");

      calcTaxas(ix);

      const hdCx = t => `<tr><th></th>${{ms.map(m => `<th>${{m}}</th>`).join("")}}${{N > 1 ? `<th>${{t}}</th>` : ""}}</tr>`, TCX = v => N > 1 ? R(v) : null;
      const resCxArr = ix.map(i => (CX.tot[i] || 0) - (D.desp[i] || 0));
      const difArr = ix.map(i => (CX.tot[i] || 0) - (D.fat[i] || 0));
      $("t_cx").innerHTML = "<table>" + hdCx("Total") +
        row("Entrou no Caixa (Total)", pick(CX.tot), R, TCX(CXT)).replace("<tr>", '<tr class="tot">') +
        row("↳ Locação (Caixa)", pick(CX.loc), R, TCX(CXL)) +
        row("↳ Venda (Caixa)", pick(CX.ven), R, TCX(CXV)) +
        row("↳ Contratos do próprio mês", pick(CX.mes_atual_tot), R, TCX(maTot)) +
        row("↳ Contratos de meses anteriores", pick(CX.mes_ant_tot), R, TCX(anTot)) +
        row("Dinheiro Imediato (PIX/Din/Déb)", pick(CX.imediato), R, TCX(CXI)) +
        row("Cartão de Crédito (1x a 6x)", pick(CX.credito), R, TCX(CXC)) +
        row("Faturamento DRE (Competência)", pick(D.fat), R, TCX(FT)) +
        (row("Diferença (Caixa − DRE)", difArr, R, TCX(difCxFat)) +
         row("Resultado pelo Caixa (Caixa − Desp.)", resCxArr, R, TCX(RCX)) +
         row("Resultado pelo DRE (Fat. − Desp.)", pick(D.res), R, TCX(RT))).replace(/<td>(<b>)?(-R\\$[^<]*)(<\\/b>)?<\\/td>/g, '<td class="neg">$1$2$3</td>') +
        "</table>";
    }} else {{
      $("kpis").innerHTML =
        kp("Faturou", R(FT), "locação " + P(LT, FT) + " e venda " + P(VT, FT)) +
        kp("Despesas", R(DT), P(DT, FT) + " do faturamento") +
        kp("Resultado operacional", R(RT), N > 1 ? "média de " + R(RT / N) + " por mês" : "no mês", RT < 0 ? "neg" : "") +
        kp("Margem", P(RT, FT), D.res.filter((x, i) => ix.includes(i) && x < 0).length + " " + (D.res.filter((x, i) => ix.includes(i) && x < 0).length == 1 ? "mês" : "meses") + " no vermelho");
    }}

    const hd = t => `<tr><th></th>${{ms.map(m => `<th>${{m}}</th>`).join("")}}${{N > 1 ? `<th>${{t}}</th>` : ""}}</tr>`, T = v => N > 1 ? R(v) : null;
    $("tf").innerHTML = "<table>" + hd("Total") + row("Locação", pick(D.loc), R, T(LT)) + row("Venda", pick(D.ven), R, T(VT)) + row("Faturamento", pick(D.fat), R, T(FT)).replace("<tr>", '<tr class="tot">') + row("% venda", pick(D.ven).map((v, i) => pick(D.fat)[i] ? v / pick(D.fat)[i] * 100 : 0), x => x.toFixed(0) + "%", N > 1 ? P(VT, FT) : null) + "</table>";
    $("tr").innerHTML = "<table>" + hd("Total") + (row("Faturamento", pick(D.fat), R, T(FT)) + row("Despesas", pick(D.desp), R, T(DT)) + row("Resultado", pick(D.res), R, T(RT))).replace(/<td>(<b>)?(-R\\$[^<]*)(<\\/b>)?<\\/td>/g, '<td class="neg">$1$2$3</td>') + row("Margem", pick(D.res).map((r, i) => pick(D.fat)[i] ? r / pick(D.fat)[i] * 100 : 0), x => x.toFixed(0) + "%", N > 1 ? P(RT, FT) : null) + "</table>";

    mk("c1", {{ type: "bar", data: {{ labels: ms, datasets: [{{ label: "Locação", data: pick(D.loc), backgroundColor: "#c9917a", borderRadius: 3 }}, {{ label: "Venda", data: pick(D.ven), backgroundColor: "#edcfc0", borderRadius: 3 }}] }}, options: {{ ...op, scales: sc(true) }} }});
    mk("c2", {{ data: {{ labels: ms, datasets: [{{ type: "bar", label: "Resultado", data: pick(D.res), backgroundColor: pick(D.res).map(r => r < 0 ? "#b5655a" : "#edcfc0"), borderRadius: 3 }}, {{ type: "line", label: "Faturamento", data: pick(D.fat), borderColor: "#c9917a", backgroundColor: "#c9917a", tension: .3 }}, {{ type: "line", label: "Despesas", data: pick(D.desp), borderColor: "#7a6560", backgroundColor: "#7a6560", borderDash: [5, 4], tension: .3 }}] }}, options: {{ ...op, scales: sc(false) }} }});

    const S = D.g.map(g => [g[0], sl(g[1], ix), g[2].map(i => [i[0], sl(i[1], ix), i[1]])]).sort((a, b) => b[1] - a[1]);
    mk("c3", {{ type: "bar", data: {{ labels: ms, datasets: S.map((g, k) => ({{ label: g[0], data: ix.map(i => D.g.find(x => x[0] == g[0])[1][i]), backgroundColor: cols[k % cols.length], borderRadius: 2 }})) }}, options: {{ ...op, scales: sc(true) }} }});

    const all = S.flatMap(g => g[2].map(i => [i[0], g[0], i[1], g[1]])).filter(x => x[2] > 0).sort((a, b) => b[2] - a[2]), mx = all.length ? all[0][2] : 1;
    $("rk").innerHTML = all.length ? `<p class="note" style="margin:0 0 8px">${{all.length}} tipos de pagamento com valor no período. As 10 primeiras linhas somam ${{P(sum(all.slice(0, 10).map(x => x[2])), DT)}} das despesas.</p>` + all.map((x, k) => `<div class="it"><div style="grid-template-columns:28px 1fr 110px 58px 120px"><span class="s">${{k + 1}}</span><span>${{x[0]}} <span class="tag">${{x[1]}}</span></span><span>${{R(x[2])}}</span><span>${{P(x[2], DT)}}</span><span class="s">${{P(x[2], x[3])}} do grupo</span></div><div class="trk"><i style="width:${{x[2] / mx * 100}}%"></i></div></div>`).join("") : "<p class='note'>Sem despesas no período.</p>";

    $("desp").innerHTML = S.map(g => {{
      const it = g[2].filter(i => i[1] > 0).sort((a, b) => b[1] - a[1]);
      return `<details open><summary><div><b>${{g[0]}}</b><div class="s">${{it.length ? "Maior custo: " + it[0][0] + ", " + P(it[0][1], g[1]) + " do grupo" : "Sem lançamentos"}}</div></div><span>${{R(g[1])}}</span><span>${{P(g[1], DT)}}</span></summary>${{it.map(i => {{
        const pk = ix.reduce((m, j) => i[2][j] > i[2][m] ? j : m, ix[0]);
        return `<div class="it"><div><span>${{i[0]}}</span><span>${{R(i[1])}}</span><span>${{P(i[1], g[1])}}</span><span class="s">${{N > 1 ? "média " + brl(i[1] / N) + " · pico " + M[pk] : ""}}</span></div><div class="trk"><i style="width:${{g[1] ? (i[1] / g[1] * 100) : 0}}%"></i></div></div>`;
      }}).join("")}}</details>`;
    }}).join("") + `<p class="note">Total de despesas do período: ${{R(DT)}}.</p>`;
  }}

  function cmp() {{
    const A = rg($("a1").value, $("a2").value), B = rg($("b1").value, $("b2").value), la = lab(A), lb = lab(B);
    const L = (ix, arr) => sl(arr, ix), d = (a, b, inv) => {{ const x = b - a, c = (inv ? x > 0 : x < 0) && x != 0 ? "up" : ""; return `<td class="${{c}}">${{(x > 0 ? "+" : "") + R(x)}}</td><td class="${{c}}">${{a ? (x > 0 ? "+" : "") + P(x, Math.abs(a)) : "novo"}}</td>`; }};
    const H = `<tr><th></th><th>${{la}}</th><th>${{lb}}</th><th>Diferença</th><th>%</th></tr>`;
    const metricasBase = [
      ["Faturamento (DRE)", D.fat, 0],
      ...(temCX ? [["Entrou no Caixa", CX.tot, 0], ["Dinheiro Imediato (PIX/Din/Déb)", CX.imediato, 0]] : []),
      ["Locação (DRE)", D.loc, 0],
      ["Venda (DRE)", D.ven, 0],
      ["Despesas", D.desp, 1],
      ["Resultado (DRE)", D.res, 0],
      ...(temCX ? [["Resultado pelo Caixa", D.desp.map((x, i) => (CX.tot[i] || 0) - x), 0]] : [])
    ];
    const k = metricasBase.map(([n, a, inv]) => `<tr><td>${{n}}</td><td>${{R(L(A, a))}}</td><td>${{R(L(B, a))}}</td>${{d(L(A, a), L(B, a), inv)}}</tr>`).join("");
    const fatA = L(A, D.fat), fatB = L(B, D.fat);
    const mA = fatA ? L(A, D.res) / fatA * 100 : 0, mB = fatB ? L(B, D.res) / fatB * 100 : 0;
    const gs = D.g.map(g => [g[0], L(A, g[1]), L(B, g[1])]).sort((a, b) => Math.abs(b[2] - b[1]) - Math.abs(a[2] - a[1]));
    const its = D.g.flatMap(g => g[2].map(i => [i[0], g[0], L(A, i[1]), L(B, i[1])])).filter(x => x[2] > 0 || x[3] > 0).sort((a, b) => Math.abs(b[3] - b[2]) - Math.abs(a[3] - a[2]));
    const tb = (h, r) => `<div class="scroll"><table>${{h}}${{r}}</table></div>`;

    $("cmp").innerHTML = `<p class="note" style="margin-top:0">${{la}} tem ${{A.length}} ${{A.length > 1 ? "meses" : "mês"}} e ${{lb}} tem ${{B.length}}. ${{A.length != B.length ? "Como os períodos têm tamanhos diferentes, compare também as médias mensais." : ""}}</p>` +
      tb(H, k + `<tr><td>Margem (DRE)</td><td>${{mA.toFixed(1).replace(".", ",")}}%</td><td>${{mB.toFixed(1).replace(".", ",")}}%</td><td colspan="2">${{(mB - mA > 0 ? "+" : "") + (mB - mA).toFixed(1).replace(".", ",")}} p.p.</td></tr>`) +
      `<h3 style="font-weight:600;margin:20px 0 6px">Por centro de custo</h3>` +
      tb(H, gs.map(g => `<tr><td>${{g[0]}}</td><td>${{R(g[1])}}</td><td>${{R(g[2])}}</td>${{d(g[1], g[2], 1)}}</tr>`).join("")) +
      `<h3 style="font-weight:600;margin:20px 0 6px">Por tipo de pagamento, das maiores mudanças para as menores</h3>` +
      tb(`<tr><th></th><th>${{la}}</th><th>${{lb}}</th><th>Diferença</th><th>%</th></tr>`, its.map(x => `<tr><td>${{x[0]}} <span class="tag">${{x[1]}}</span></td><td>${{R(x[2])}}</td><td>${{R(x[3])}}</td>${{d(x[2], x[3], 1)}}</tr>`).join("")) +
      `<p class="note">Vermelho indica piora: despesa maior, ou faturamento e resultado menores.</p>`;
  }}

  const qtdMesesTxt = M.length == 1 ? "no mês selecionado" : `nos ${{M.length}} meses`;
  $("lead-conf").textContent = `Cruzamentos automáticos e itens que merecem uma olhada, considerando ${{MF[0].toLowerCase()}} a ${{MF[ultimoIdx].toLowerCase()}}.`;
  $("rodape-fonte").textContent = `Fonte: DRE ${{temCX ? "e Fechamento de Caixa " : ""}}exportados do sistema Web Locação (${{MF[0].toLowerCase()}} a ${{MF[ultimoIdx].toLowerCase()}} de 2026).`;

  const chk = [
    [`Locação + venda = faturamento (DRE), ${{qtdMesesTxt}}`, D.loc.map((x, i) => x + D.ven[i]), D.fat],
    [`Grupos = total de despesas (DRE), ${{qtdMesesTxt}}`, D.desp.map((_, i) => sum(D.g.map(g => g[1][i]))), D.desp],
    [`Itens = valor de cada grupo (DRE), ${{qtdMesesTxt}}`, D.g.flatMap(g => g[1]), D.g.flatMap(g => g[1].map((_, i) => sum(g[2].map(it => it[1][i]))))],
    [`Resultado = faturamento menos despesas (DRE), ${{qtdMesesTxt}}`, D.fat.map((f, i) => f - D.desp[i]), D.res],
    ...(temCX ? [
      [`Caixa Locação + Caixa Venda = Total Caixa, ${{qtdMesesTxt}}`, CX.loc.map((x, i) => x + CX.ven[i]), CX.tot],
      [`Contratos do mês + Meses anteriores = Total Caixa, ${{qtdMesesTxt}}`, CX.mes_atual_tot.map((x, i) => x + CX.mes_ant_tot[i]), CX.tot],
      [`PIX/Dinheiro/Débito + Crédito + Voucher = Total Caixa, ${{qtdMesesTxt}}`, CX.imediato.map((x, i) => x + CX.credito[i] + ((CX.voucher && CX.voucher[i]) || 0)), CX.tot]
    ] : [])
  ];
  $("chk").innerHTML = chk.map(([n, a, b]) => {{
    const ok = a.every((x, i) => Math.abs(x - b[i]) < 1.0);
    return `<div class="fl"><span class="${{ok ? "ok-mark" : "neg"}}">${{ok ? "✓" : "✗"}}</span><div>${{n}}</div></div>`;
  }}).join("");

  const itv = n => sum(D.g.flatMap(g => g[2]).filter(i => i[0].toLowerCase() == n.toLowerCase()).flatMap(i => i[1]));
  const vm = D.res.map((r, i) => r < 0 ? M[i] : null).filter(Boolean);
  const grpInf = D.g.find(g => g[0] == "Infraestrutura");
  const inf = grpInf ? grpInf[1] : D.fat.map(() => 0);
  const idxPicoVen = D.ven.reduce((best, v, i) => v > D.ven[best] ? i : best, 0);
  const idxMaxDesp = D.desp.reduce((best, v, i) => v > D.desp[best] ? i : best, 0);
  const somaInf = sum(inf);

  const fl = [
    ...(CX.alertas_caixa || []),
    ["Meses com prejuízo no DRE", "alta", vm.length ? vm.join(", ") : "Nenhum mês negativo", 0, vm.length ? `Resultado negativo em ${{vm.length}} ${{vm.length == 1 ? "mês" : "meses"}}. Maior despesa em ${{MF[idxMaxDesp].toLowerCase()}} (${{brl(D.desp[idxMaxDesp])}}).` : "Todos os meses do período fecharam no azul."],
    ["Evolução das vendas", "alta", `Pico de ${{brl(D.ven[idxPicoVen])}} em ${{MF[idxPicoVen].toLowerCase()}} vs ${{brl(D.ven[ultimoIdx])}} em ${{MF[ultimoIdx].toLowerCase()}}`, 0, "Acompanhar proporção entre locação e venda no faturamento e no caixa."],
    ...(somaInf > 0 ? [["Infraestrutura e Obras", "média", "Acumulado no período", somaInf, "Concentração em Obras e instalações elétricas."]] : []),
    ["Despesa sem detalhamento", "média", "Gastos gerais", itv("Gastos gerais"), "Acumulado sem tipo de gasto específico definido."],
    ["Despesa sem detalhamento", "média", "Cartão de Crédito", itv("Cartão de Crédito"), "Faturas lançadas sem separar o que foi comprado."],
    ["Estorno lançado como despesa", "média", "ESTORNO", itv("ESTORNO"), "Conferir se são devoluções de clientes ou duplicidades."],
    ["Cheque especial e encargos", "baixa", "Cheque especial e juros bancários", itv("Cheque especial") + itv("Juros bancários"), "Uso de limite e encargos bancários no período."]
  ];

  let stLocal = {{}};
  try {{ stLocal = JSON.parse(localStorage.getItem("conf_dre_cx") || "{{}}"); }} catch (e) {{}}

  function rend() {{
    $("flg").innerHTML = `<p class="lead" style="margin:0 0 6px">${{fl.length - Object.values(stLocal).filter(Boolean).length}} itens pendentes de ${{fl.length}}. A marcação fica salva neste navegador.</p>` +
      fl.map((f, i) => `<div class="fl ${{stLocal[i] ? "done" : ""}}"><input type="checkbox" data-i="${{i}}" ${{stLocal[i] ? "checked" : ""}}><div><span class="tag ${{f[1] == "alta" ? "alta" : ""}}">${{f[1]}}</span><b style="font-weight:600">${{f[0]}}</b>, ${{f[2]}}${{f[3] ? ", " + R(f[3]) : ""}}<div class="s">${{f[4]}}</div></div></div>`).join("");
    document.querySelectorAll("#flg input").forEach(x => x.onchange = () => {{
      stLocal[x.dataset.i] = x.checked;
      try {{ localStorage.setItem("conf_dre_cx", JSON.stringify(stLocal)); }} catch (e) {{}}
      rend();
    }});
  }}
  rend();

  ["de", "ate"].forEach(id => $(id).onchange = main);
  ["a1", "a2", "b1", "b2"].forEach(id => $(id).onchange = cmp);
  ["tx_deb", "tx_c1", "tx_c23", "tx_c4"].forEach(id => {{
    if ($(id)) $(id).oninput = () => calcTaxas(rg($("de").value, $("ate").value));
  }});
  const set = (a, b) => () => {{ $("de").value = Math.min(a, ultimoIdx); $("ate").value = Math.min(b, ultimoIdx); main(); }};
  $("all").onclick = set(0, ultimoIdx);
  $("q1").onclick = set(0, Math.min(2, ultimoIdx));
  $("q2").onclick = set(3, Math.min(5, ultimoIdx));
  $("q3").onclick = set(6, Math.min(8, ultimoIdx));

  main();
  cmp();
}})();
</script>
</body>
</html>"""


def carregar_config_compartilhamento():
    if os.path.exists(ARQUIVO_CONFIG_SHARE):
        try:
            with open(ARQUIVO_CONFIG_SHARE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def salvar_config_compartilhamento(dados):
    try:
        with open(ARQUIVO_CONFIG_SHARE, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def publicar_relatorio_link_permanente(html_conteudo, titulo_periodo, cfg_share):
    """
    Publica o relatório HTML em um link permanente na nuvem (Prioridade para o Ecossistema Google):
    1. Se houver URL do Google Apps Script Web App (`google_webapp_url`) ou Bucket do Google Cloud (`google_bucket_name`):
       Salva no Google Drive / Google Cloud do Atelier e retorna o link interativo Google.
    2. Se houver Token do Netlify: publica via API de Deploy do Netlify.
    3. Se houver Token do GitHub: publica como Gist Secreto permanente.
    """
    ctx = ssl._create_unverified_context()
    html_bytes = html_conteudo.encode("utf-8")
    nome_arq_padrao = f"Relatorio_Atelier_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"

    # Prioridade 1: Ecossistema Google (Google Drive + Apps Script Web App ou Google Cloud / Firebase Storage)
    if str(cfg_share.get("google_webapp_url", "")).strip() or str(cfg_share.get("google_bucket_name", "")).strip():
        info_google = publicar_relatorio_via_google(
            html_conteudo,
            titulo_periodo,
            nome_arq_padrao,
            cfg_share
        )
        try:
            st.session_state["ultimo_info_google"] = info_google
        except Exception:
            pass
        return info_google["url"]

    # Modalidade 2 (Fallback Transparente): Netlify Permanent Deploy
    token_netlify = str(cfg_share.get("netlify_token", "")).strip()
    if token_netlify:
        headers_nf = {
            "Authorization": f"Bearer {token_netlify}",
            "Content-Type": "application/json",
            "User-Agent": "Atelier-Financeiro-App"
        }
        site_id = str(cfg_share.get("netlify_site_id", "")).strip()
        if not site_id:
            req_site = urllib.request.Request(
                "https://api.netlify.com/api/v1/sites",
                data=b"{}",
                headers=headers_nf,
                method="POST"
            )
            with urllib.request.urlopen(req_site, context=ctx, timeout=20) as r_s:
                info_site = json.loads(r_s.read().decode("utf-8"))
                site_id = info_site["id"]
                cfg_share["netlify_site_id"] = site_id
                cfg_share["netlify_url"] = info_site.get("ssl_url") or info_site.get("url")
                salvar_config_compartilhamento(cfg_share)

        sha1_hash = hashlib.sha1(html_bytes).hexdigest()
        caminho_arq = f"/relatorio_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        payload_deploy = json.dumps({
            "files": {
                "/index.html": sha1_hash,
                caminho_arq: sha1_hash
            }
        }).encode("utf-8")

        req_dep = urllib.request.Request(
            f"https://api.netlify.com/api/v1/sites/{site_id}/deploys",
            data=payload_deploy,
            headers=headers_nf,
            method="POST"
        )
        with urllib.request.urlopen(req_dep, context=ctx, timeout=20) as r_d:
            info_dep = json.loads(r_d.read().decode("utf-8"))
            deploy_id = info_dep["id"]
            required = info_dep.get("required", [])
            base_url = info_dep.get("deploy_ssl_url") or info_dep.get("ssl_url") or cfg_share.get("netlify_url", "")

        if sha1_hash in required:
            headers_up = {
                "Authorization": f"Bearer {token_netlify}",
                "Content-Type": "application/octet-stream",
                "User-Agent": "Atelier-Financeiro-App"
            }
            for path_up in ("/index.html", caminho_arq):
                req_up = urllib.request.Request(
                    f"https://api.netlify.com/api/v1/deploys/{deploy_id}/files{path_up}",
                    data=html_bytes,
                    headers=headers_up,
                    method="PUT"
                )
                with urllib.request.urlopen(req_up, context=ctx, timeout=30) as _:
                    pass

        try:
            st.session_state["ultimo_info_google"] = {"provedor": "Nuvem Automática (CDN)", "drive_url": "", "folder_url": ""}
        except Exception:
            pass
        return f"{base_url.rstrip('/')}{caminho_arq}"

    # Modalidade 3: GitHub Gist Permanente
    token_gh = str(cfg_share.get("github_token", "")).strip()
    if token_gh:
        payload_gist = json.dumps({
            "description": f"Relatório DRE & Caixa - Amanda Magalhães Atelier ({titulo_periodo})",
            "public": False,
            "files": {
                "index.html": {
                    "content": html_conteudo
                }
            }
        }).encode("utf-8")
        req_gh = urllib.request.Request(
            "https://api.github.com/gists",
            data=payload_gist,
            headers={
                "Authorization": f"Bearer {token_gh}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "Atelier-Financeiro-App"
            },
            method="POST"
        )
        with urllib.request.urlopen(req_gh, context=ctx, timeout=25) as r_g:
            info_gist = json.loads(r_g.read().decode("utf-8"))
            gist_id = info_gist["id"]
            return f"https://gistpreview.github.io/?{gist_id}"

    raise ValueError("TOKEN_NAO_CONFIGURADO")


def renderizar_tela_relatorios(email_robo, senha_robo):
    """
    Renderiza o módulo de Relatório DRE & Caixa no Streamlit:
    - Suporta modo normal e Modo Tela Cheia (com botão simples para voltar à tela normal).
    - Extrai o DRE do período inteiro e o Fechamento de Caixa mês a mês (ex: maio, depois junho, depois julho).
    - Integra o Google Gemini IA para análise executiva do período, parecer embutido e dúvidas.
    - Possui botão '🔗 Compartilhar via Google' para gerar link permanente no Google Drive / Cloud para os sócios.
    """
    modo_tela_cheia = st.session_state.get("modo_tela_cheia_dre", False)

    # Se estiver em Modo Tela Cheia, esconde barra lateral e cabeçalho para análise limpa
    if modo_tela_cheia:
        st.markdown(
            """
            <style>
            section[data-testid="stSidebar"] { display: none !important; }
            div[data-testid="collapsedControl"] { display: none !important; }
            .brand-header { display: none !important; }
            .block-container { padding-top: 0.8rem !important; max-width: 98% !important; }
            </style>
            """,
            unsafe_allow_html=True
        )
        c_voltar, c_titulo_fc, c_ia_fc, c_share_fc = st.columns([1.2, 2.6, 1.1, 1.1])
        with c_voltar:
            if st.button("Voltar à Tela Normal", type="primary", use_container_width=True, key="btn_sair_fullscreen"):
                st.session_state["modo_tela_cheia_dre"] = False
                st.rerun()
        with c_titulo_fc:
            st.markdown("#### Modo Tela Cheia · Relatório DRE & Caixa (Amanda Magalhães Atelier)")
        with c_ia_fc:
            if st.button("Consultoria Executiva IA", use_container_width=True, key="btn_abrir_ia_fc"):
                st.session_state["exibir_painel_gemini_dre"] = not st.session_state.get("exibir_painel_gemini_dre", False)
        with c_share_fc:
            if st.button("Compartilhar (Google)", use_container_width=True, key="btn_abrir_share_fc"):
                st.session_state["exibir_painel_share"] = not st.session_state.get("exibir_painel_share", False)

    else:
        st.markdown('<div class="section-heading">Relatório DRE &amp; Fluxo de Caixa (Cruzamento Faturamento × Entrada Real)</div>', unsafe_allow_html=True)
        st.caption(
            "Defina a **Data Início** e a **Data Fim** abaixo e clique em **Consultar DRE + Caixa no Web Locação**. "
            "O sistema extrairá o DRE consolidado e consultará o **Fechamento de Caixa mês a mês automaticamente**."
        )

        dt_ini_padrao = st.session_state.get("dre_dt_ini_salva", date(2026, 1, 1))
        dt_fim_padrao = st.session_state.get("dre_dt_fim_salva", date.today())

        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        col_d1, col_d2, col_btn = st.columns([1.1, 1.1, 2.4])

        with col_d1:
            data_ini_sel = st.date_input(
                "Data Início",
                value=dt_ini_padrao,
                format="DD/MM/YYYY",
                key="dre_data_ini"
            )
        with col_d2:
            data_fim_sel = st.date_input(
                "Data Fim",
                value=dt_fim_padrao,
                format="DD/MM/YYYY",
                key="dre_data_fim"
            )
        with col_btn:
            st.write("")
            if usuario_tem_permissao("acao_extrair_dre_weblocacao"):
                disparar_dre = st.button(
                    "Consultar DRE + Caixa (Mês a Mês) no Web Locação",
                    type="primary",
                    use_container_width=True,
                    help="Abre o navegador automatizado, extrai o DRE do período e consulta o Fechamento de Caixa mês a mês."
                )
            else:
                disparar_dre = False
                st.caption("Modo de visualização ativo (extração via robô restrita pelo Administrador Máximo).")
        st.markdown("</div>", unsafe_allow_html=True)

        if disparar_dre:
            if not email_robo or not senha_robo:
                st.error("Preencha o E-mail e a Senha do Web Locação na barra lateral antes de consultar.")
            else:
                str_ini = data_ini_sel.strftime("%d/%m/%Y")
                str_fim = data_fim_sel.strftime("%d/%m/%Y")
                barra_prog = st.progress(0)
                box_status = st.empty()
                with st.spinner(f"Extraindo DRE e Fechamento de Caixa mês a mês ({str_ini} até {str_fim})..."):
                    try:
                        html_ext, arq_caixa_ext, meta_ext = extrair_dre_e_caixa_weblocacao(
                            email_robo,
                            senha_robo,
                            str_ini,
                            str_fim,
                            status_texto=box_status,
                            barra_progresso=barra_prog
                        )
                        st.session_state["dre_html_sessao"] = html_ext
                        st.session_state["dre_caixa_sessao"] = arq_caixa_ext
                        st.session_state["dre_meta_sessao"] = meta_ext
                        st.session_state["dre_dt_ini_salva"] = data_ini_sel
                        st.session_state["dre_dt_fim_salva"] = data_fim_sel
                        st.session_state.pop("ultimo_link_gerado", None)
                        st.session_state.pop("parecer_gemini_relatorio", None)
                        try:
                            from cloud_sync import sincronizar_sistema_com_github
                            sincronizar_sistema_com_github(mensagem_commit=f"Auto-sync DRE + Caixa ({str_ini} a {str_fim})")
                            box_status.success(
                                f"Extração concluída: DRE + {len(arq_caixa_ext)} mês(es) de Fechamento de Caixa processados ({str_ini} a {str_fim}) "
                                f"e sincronizados automaticamente com a nuvem."
                            )
                        except Exception:
                            box_status.success(
                                f"Extração concluída: DRE + {len(arq_caixa_ext)} mês(es) de Fechamento de Caixa processados ({str_ini} a {str_fim})."
                            )
                    except Exception as e:
                        box_status.error(f"Erro ao extrair dados no Web Locação: {e}")

    html_local = st.session_state.get("dre_html_sessao", "")
    arquivos_caixa_local = st.session_state.get("dre_caixa_sessao", {})
    meta_local = st.session_state.get("dre_meta_sessao", {})
    dt_ini_ativa = st.session_state.get("dre_dt_ini_salva", date(2026, 1, 1))
    dt_fim_ativa = st.session_state.get("dre_dt_fim_salva", date.today())

    # Carrega automaticamente do disco o último DRE e Fechamento de Caixa extraídos anteriormente
    if not html_local and os.path.exists(ARQUIVO_ULTIMO_DRE):
        try:
            with open(ARQUIVO_ULTIMO_DRE, "r", encoding="utf-8", errors="ignore") as f_dre_disk:
                conteudo_disco = f_dre_disk.read()
            if "Faturamento Bruto" in conteudo_disco:
                html_local = conteudo_disco
                st.session_state["dre_html_sessao"] = html_local
                if os.path.exists(ARQUIVO_META_DRE):
                    with open(ARQUIVO_META_DRE, "r", encoding="utf-8") as f_meta_disk:
                        meta_local = json.load(f_meta_disk)
                    st.session_state["dre_meta_sessao"] = meta_local
                    arquivos_caixa_local = meta_local.get("arquivos_caixa", {})
                    st.session_state["dre_caixa_sessao"] = arquivos_caixa_local
                    try:
                        dt_ini_ativa = datetime.strptime(meta_local.get("data_inicio", "01/01/2026"), "%d/%m/%Y").date()
                        dt_fim_ativa = datetime.strptime(meta_local.get("data_fim", "25/11/2026"), "%d/%m/%Y").date()
                        st.session_state["dre_dt_ini_salva"] = dt_ini_ativa
                        st.session_state["dre_dt_fim_salva"] = dt_fim_ativa
                    except Exception:
                        pass
        except Exception:
            pass

    if not html_local:
        st.info(
            "**Aguardando solicitação:** Defina a **Data Início** e **Data Fim** acima e clique em "
            "**Consultar DRE + Caixa (Mês a Mês) no Web Locação** para iniciar."
        )
        return

    try:
        dados_processados = parse_dre_html_weblocacao(
            html_local,
            data_inicio=dt_ini_ativa,
            data_fim=dt_fim_ativa,
            arquivos_caixa_dict=arquivos_caixa_local
        )
        st.session_state["ultimo_dados_processados_dre"] = dados_processados
    except Exception as e:
        st.error(f"Erro ao processar a estrutura do relatório: {e}")
        return

    incluir_parecer_no_html = st.session_state.get("incluir_parecer_gemini_html", True)
    parecer_salvo = st.session_state.get("parecer_gemini_relatorio", "") if incluir_parecer_no_html else ""
    tema_ativo_rel = st.session_state.get("tema_atelier", "claro")
    html_relatorio = gerar_html_relatorio_claude(dados_processados, parecer_gemini_md=parecer_salvo, tema_inicial=tema_ativo_rel)
    comp_ini = dados_processados["competencias"][0] if dados_processados["competencias"] else "N/D"
    comp_fim = dados_processados["competencias"][-1] if dados_processados["competencias"] else "N/D"

    if not modo_tela_cheia:
        c_info, c_full, c_ia, c_share, c_dl = st.columns([2.0, 1.15, 1.15, 1.15, 0.95])
        with c_info:
            extraido_txt = meta_local.get("extraido_em") or "Extraído nesta sessão"
            qtd_cx = len(arquivos_caixa_local)
            st.caption(
                f"**Período:** `{comp_ini}` a `{comp_fim}` ({len(dados_processados['meses'])} meses, "
                f"{qtd_cx} caixa(s) cruzados) · `{extraido_txt}`"
            )
        with c_full:
            if st.button("Analisar em Tela Cheia", type="primary", use_container_width=True, key="btn_entrar_fullscreen"):
                st.session_state["modo_tela_cheia_dre"] = True
                st.rerun()
        with c_ia:
            if st.button("Consultoria Executiva IA", use_container_width=True, key="btn_abrir_ia_normal"):
                st.session_state["exibir_painel_gemini_dre"] = not st.session_state.get("exibir_painel_gemini_dre", False)
        with c_share:
            if usuario_tem_permissao("acao_compartilhar_relatorio"):
                if st.button("Compartilhar (Google)", use_container_width=True, key="btn_abrir_share_normal"):
                    st.session_state["exibir_painel_share"] = not st.session_state.get("exibir_painel_share", False)
            else:
                st.write("")
        with c_dl:
            nome_arq_html = f"Relatorio_DRE_Caixa_{dt_ini_ativa.strftime('%Y%m')}_{dt_fim_ativa.strftime('%Y%m')}.html"
            st.download_button(
                "Baixar HTML",
                data=html_relatorio.encode("utf-8"),
                file_name=nome_arq_html,
                mime="text/html",
                use_container_width=True
            )

    if st.session_state.get("exibir_painel_gemini_dre", False):
        api_key_gem = obter_gemini_api_key()
        avatar_rph_dre = obter_data_uri_logo("claro", "raphinha")
        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;">
                <img src="{avatar_rph_dre}" style="width:48px;height:48px;border-radius:12px;object-fit:cover;border:1.5px solid var(--accent);" alt="Raphinha">
                <div>
                    <div style="font-family:'Josefin Sans',sans-serif;font-weight:700;font-size:1.02rem;color:var(--text-main);">
                        {NOME_DIRETOR_IA} · Análise de <code>{comp_ini}</code> a <code>{comp_fim}</code>
                    </div>
                    <div style="font-size:0.78rem;color:var(--text-muted);">
                        Gere o parecer completo ou pergunte por voz ou texto sobre este DRE &amp; Caixa.
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        if not api_key_gem:
            st.warning("A Chave da API de IA pode ser ajustada pelo Administrador Máximo no menu '04 · Configurações & Preferências'.")
        else:
            c_g1, c_g2 = st.columns([2.2, 1.5])
            with c_g1:
                if st.button(
                    "Gerar Parecer Executivo Completo com o Raphinha (DRE × Caixa + Despesas + WhatsApp)",
                    type="primary",
                    use_container_width=True,
                    key="btn_gerar_parecer_dre"
                ):
                    with st.spinner("O Diretor Executivo Raphinha está analisando todos os números do DRE, Fechamento de Caixa e Despesas..."):
                        try:
                            parecer_novo = gerar_parecer_executivo_dre_caixa(dados_processados, api_key=api_key_gem)
                            st.session_state["parecer_gemini_relatorio"] = parecer_novo
                            st.rerun()
                        except Exception as e:
                            st.error(f"Erro ao gerar parecer: {e}")
            with c_g2:
                st.checkbox(
                    "Embutir parecer no Relatório HTML / Link Google dos Sócios",
                    value=st.session_state.get("incluir_parecer_gemini_html", True),
                    key="incluir_parecer_gemini_html"
                )

            if st.session_state.get("parecer_gemini_relatorio"):
                with st.expander("Visualizar Parecer Executivo Gerado pelo Raphinha", expanded=True):
                    st.markdown(st.session_state["parecer_gemini_relatorio"])

            c_perg, c_btn_perg = st.columns([3.2, 1.0])
            with c_perg:
                duvida_rapida = st.text_input(
                    "Pergunte ao Raphinha sobre este relatório (ex: 'Qual o impacto do cartão de crédito no caixa?', 'Quanto gastamos com tecido e aviamentos?'):",
                    key="input_duvida_rapida_dre"
                )
            with c_btn_perg:
                st.write("")
                enviar_duvida = st.button("Perguntar ao Raphinha", use_container_width=True, key="btn_enviar_duvida_dre")

            duvida_por_voz = ""
            if hasattr(st, "audio_input"):
                audio_dre = st.audio_input("Ou pergunte por voz sobre este DRE:", key="audio_duvida_rapida_dre")
                if audio_dre is not None:
                    raw_dre_aud = audio_dre.getvalue()
                    hash_dre_aud = hashlib.sha256(raw_dre_aud).hexdigest()
                    if st.session_state.get("ultimo_audio_dre_hash") != hash_dre_aud:
                        st.session_state["ultimo_audio_dre_hash"] = hash_dre_aud
                        mime_dre = getattr(audio_dre, "type", None) or "audio/wav"
                        with st.spinner("Raphinha ouvindo sua pergunta sobre o DRE..."):
                            try:
                                duvida_por_voz = transcrever_audio_raphinha(raw_dre_aud, mime_type=mime_dre, api_key=api_key_gem)
                            except Exception as e_vdre:
                                st.error(f"Erro ao transcrever voz: {e_vdre}")

            pergunta_dre_final = duvida_por_voz.strip() if duvida_por_voz.strip() else (duvida_rapida.strip() if enviar_duvida else "")
            if pergunta_dre_final:
                with st.spinner("Consultando o Raphinha das Finanças..."):
                    try:
                        sys_inst = montar_contexto_completo_atelier(dados_processados)
                        resp_duvida = chamar_gemini_api(pergunta_dre_final, system_instruction=sys_inst, api_key=api_key_gem)
                        st.session_state["ultima_resposta_raphinha_dre"] = f"**Pergunta:** {pergunta_dre_final}\n\n**{NOME_DIRETOR_IA}:**\n\n{resp_duvida}"
                    except Exception as e:
                        st.error(f"Erro na consulta ao Raphinha: {e}")

            if st.session_state.get("ultima_resposta_raphinha_dre"):
                st.info(st.session_state["ultima_resposta_raphinha_dre"])
        st.markdown("</div>", unsafe_allow_html=True)

    if st.session_state.get("exibir_painel_share", False):
        cfg_share = carregar_config_compartilhamento()
        tem_google = bool(cfg_share.get("google_webapp_url") or cfg_share.get("google_bucket_name"))
        tem_credencial_nuvem = bool(tem_google or cfg_share.get("netlify_token") or cfg_share.get("github_token"))

        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown("#### Compartilhar Relatório com os Sócios (Via Google Drive / Cloud)")

        if tem_google:
            st.caption("**Conectado ao Ecossistema Google:** Os relatórios serão salvos na sua conta Google e abrirão em tela cheia para os sócios.")
        elif tem_credencial_nuvem:
            st.caption(
                "**Link Permanente Ativo:** Você já pode gerar o link abaixo imediatamente, ou clicar em "
                "**Configurar Google & IA** ao lado para salvar direto no Google Drive do Atelier."
            )

        if tem_credencial_nuvem:
            col_sh1, col_sh2 = st.columns([1.8, 1.8])
            with col_sh1:
                lbl_btn_share = "Gerar Link Google Agora" if tem_google else "Gerar Link Permanente Agora"
                if st.button(lbl_btn_share, type="primary", use_container_width=True, key="btn_disparar_link_nuvem"):
                    with st.spinner("Publicando relatório em link permanente..."):
                        try:
                            url_gerada = publicar_relatorio_link_permanente(
                                html_relatorio,
                                f"{comp_ini} a {comp_fim}",
                                cfg_share
                            )
                            st.session_state["ultimo_link_gerado"] = url_gerada
                        except Exception as e:
                            st.error(f"Falha ao publicar link: {e}")
            with col_sh2:
                if st.button("Gerar Link + Resumo WhatsApp (Gemini)", use_container_width=True, key="btn_link_mais_zap"):
                    with st.spinner("Publicando link e gerando mensagem executiva com o Gemini..."):
                        try:
                            url_gerada = publicar_relatorio_link_permanente(
                                html_relatorio,
                                f"{comp_ini} a {comp_fim}",
                                cfg_share
                            )
                            st.session_state["ultimo_link_gerado"] = url_gerada
                            api_k = obter_gemini_api_key()
                            if api_k:
                                sys_i = montar_contexto_completo_atelier(dados_processados)
                                prompt_zap = (
                                    f"Escreva uma mensagem executiva curta e elegante para o grupo de WhatsApp dos sócios "
                                    f"(use *negrito* no padrão WhatsApp), resumindo o Faturamento DRE, o Total que Entrou no Caixa, "
                                    f"o Dinheiro Imediato vs Cartão, os 3 maiores gastos do período ({comp_ini} a {comp_fim}) e "
                                    f"finalizando com o link oficial para análise: {url_gerada}"
                                )
                                msg_zap = chamar_gemini_api(prompt_zap, system_instruction=sys_i, api_key=api_k)
                                st.session_state["ultima_msg_whatsapp_gemini"] = msg_zap
                            else:
                                st.warning("Link gerado.")
                        except Exception as e:
                            st.error(f"Erro ao gerar link/resumo: {e}")

            if st.session_state.get("ultimo_link_gerado"):
                link_pronto = st.session_state["ultimo_link_gerado"]
                info_g = st.session_state.get("ultimo_info_google", {})
                prov_nome = info_g.get("provedor", "Nuvem")
                st.success(f"**Link permanente gerado ({prov_nome})! Copie abaixo para enviar aos sócios:**")
                st.code(link_pronto, language="text")
                if info_g.get("drive_url") or info_g.get("folder_url"):
                    links_extras = []
                    if info_g.get("drive_url"):
                        links_extras.append(f"**[Abrir Arquivo no Google Drive]({info_g['drive_url']})**")
                    if info_g.get("folder_url"):
                        links_extras.append(f"**[Abrir Pasta de Relatórios no Google Drive]({info_g['folder_url']})**")
                    st.markdown(" · ".join(links_extras))

            if st.session_state.get("ultima_msg_whatsapp_gemini"):
                st.markdown("##### Mensagem Pronta para Copiar e Colar no WhatsApp dos Sócios:")
                st.code(st.session_state["ultima_msg_whatsapp_gemini"], language="markdown")
        else:
            st.info("As configurações de publicação externa podem ser definidas pelo Administrador Máximo no menu '04 · Configurações & Preferências'.")
        st.markdown("</div>", unsafe_allow_html=True)

    altura_iframe = 5500 if (dados_processados.get("cx", {}).get("tem_caixa") or parecer_salvo) else 4300
    components.html(html_relatorio, height=altura_iframe, scrolling=True)
