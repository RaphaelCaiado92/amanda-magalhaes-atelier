from datetime import datetime, date
import os
import re
import time
import pandas as pd
import streamlit as st

from config import (
    VERSAO_SISTEMA,
    ARQUIVO_HISTORICO,
    ARQUIVO_RASCUNHO_FITID,
    ARQUIVO_CONTROLE_BANCOS,
    BANCOS_PRINCIPAIS,
    obter_data_uri_logo,
    obter_centro_custo_categoria
)
from persistencia import (
    carregar_tipos_pagamento,
    normalizar_categoria_valida,
    carregar_regras_customizadas,
    salvar_regra_customizada,
    atualizar_regra_customizada,
    excluir_regra_customizada,
    salvar_todas_regras_customizadas,
    limpar_cache_fitid_por_palavras,
    aprender_regras_da_planilha,
    carregar_historico,
    salvar_no_historico_batch,
    carregar_controle_bancos,
    salvar_controle_bancos,
    carregar_rascunho_fitid,
    registrar_na_memoria_fitid,
    aplicar_memoria_fitid,
    carregar_memoria_historica_ia,
    registrar_df_ofx_na_memoria_historica,
    registrar_planilha_na_memoria_historica,
    obter_chave_fitid,
    valor_para_centavos,
    centavos_para_valor,
    formatar_reais_br,
    calcular_rateio_percentual_centavos,
    validar_fatias_divisao,
    validar_integridade_divisoes_para_envio,
    garantir_colunas_auxiliares_divisao,
    aplicar_divisao_no_df_e_persistencia,
    desfazer_divisao_no_df_e_persistencia
)
from ofx_processor import (
    decodificar_conteudo_ofx,
    identificar_banco_ofx,
    classificar_banco_controle,
    extrair_resumo_datas_ofx,
    registrar_ofx_no_controle_bancos,
    atualizar_controle_apos_lancamento,
    formatar_status_data_banco,
    parse_ofx,
    categorizar_transacoes,
    filtrar_por_busca
)
from weblocacao_service import (
    sincronizar_tipos_weblocacao,
    varrer_duplicidades_weblocacao,
    obter_ultimo_diagnostico_varredura,
    lancar_no_weblocacao
)
from gemini_service import (
    obter_gemini_api_key,
    carregar_config_ia_e_google,
    salvar_config_ia_e_google,
    sugerir_classificacao_ofx_gemini
)
from auth_service import (
    EMAIL_ADM_MAXIMO,
    obter_usuario_logado,
    usuario_tem_permissao,
    renderizar_painel_conta_e_admin_sidebar,
    renderizar_painel_adm_maximo
)

OPCOES_MENU_SISTEMA = [
    "01 · Conciliação Bancária (OFX)",
    "02 · DRE & Fluxo de Caixa",
    "03 · Consultoria Executiva IA",
    "04 · Configurações & Preferências",
    "05 · Fluxo de Caixa"
]


def obter_tema_atual():
    """Retorna 'claro' ou 'escuro' com base na preferência salva ou na sessão atual."""
    if "tema_atelier" not in st.session_state:
        cfg = carregar_config_ia_e_google()
        tema_salvo = str(cfg.get("tema_atelier", "claro")).strip().lower()
        st.session_state["tema_atelier"] = "escuro" if tema_salvo == "escuro" else "claro"
    return st.session_state["tema_atelier"]


def aplicar_estilos_e_cabecalho(exibir_banner=True):
    """Aplica o CSS da identidade visual oficial Amanda Magalhães Atelier (Tema Claro e Tema Escuro + Responsivo Celular) e renderiza o cabeçalho."""
    tema = obter_tema_atual()
    eh_escuro = (tema == "escuro")

    logo_completo_uri = obter_data_uri_logo(tema=tema, variante="completo_duplo")
    logo_simbolo_uri = obter_data_uri_logo(tema=tema, variante="simbolo")
    raphinha_fab_uri = obter_data_uri_logo(tema=tema, variante="raphinha")

    if eh_escuro:
        paleta = {
            "bg_app": "#161312",
            "bg_grad_1": "rgba(218, 179, 160, 0.08)",
            "bg_grad_2": "rgba(184, 123, 104, 0.06)",
            "bg_sidebar": "#1D1917",
            "bg_card": "#231E1C",
            "bg_card_elev": "#2A2421",
            "bg_input": "#1E1A18",
            "text_main": "#F4ECE6",
            "text_muted": "#B8A69B",
            "text_soft": "#8E7D73",
            "border": "#38302C",
            "border_strong": "#5A4941",
            "accent": "#D4A38E",
            "accent_hover": "#E2B5A1",
            "accent_text": "#181412",
            "peach_soft": "rgba(212, 163, 142, 0.14)",
            "watermark_opacity": "0.045",
            "watermark_blend": "normal",
            "logo_blend": "normal",
            "shadow": "0 8px 26px rgba(0, 0, 0, 0.35)"
        }
    else:
        paleta = {
            "bg_app": "#FDFBF9",
            "bg_grad_1": "rgba(232, 202, 187, 0.28)",
            "bg_grad_2": "rgba(244, 230, 223, 0.45)",
            "bg_sidebar": "#F5EFEA",
            "bg_card": "#FFFFFF",
            "bg_card_elev": "#FAF4EF",
            "bg_input": "#FFFFFF",
            "text_main": "#4A3E38",
            "text_muted": "#7A6A62",
            "text_soft": "#9C8B82",
            "border": "#EADFD8",
            "border_strong": "#D9C3B6",
            "accent": "#B8846F",
            "accent_hover": "#A36F5A",
            "accent_text": "#FFFFFF",
            "peach_soft": "#F6EAE3",
            "watermark_opacity": "0.11",
            "watermark_blend": "multiply",
            "logo_blend": "normal",
            "shadow": "0 6px 22px rgba(110, 93, 84, 0.06)"
        }

    st.markdown(f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,500;0,600;1,400&family=Josefin+Sans:wght@300;400;500;600;700&family=Montserrat:wght@300;400;500;600&display=swap');

        :root {{
            --bg-app: {paleta["bg_app"]};
            --bg-sidebar: {paleta["bg_sidebar"]};
            --bg-card: {paleta["bg_card"]};
            --bg-card-elev: {paleta["bg_card_elev"]};
            --bg-input: {paleta["bg_input"]};
            --text-main: {paleta["text_main"]};
            --text-muted: {paleta["text_muted"]};
            --text-soft: {paleta["text_soft"]};
            --border-color: {paleta["border"]};
            --border-strong: {paleta["border_strong"]};
            --accent: {paleta["accent"]};
            --accent-hover: {paleta["accent_hover"]};
            --accent-text: {paleta["accent_text"]};
            --peach-soft: {paleta["peach_soft"]};
        }}

        .stApp {{
            background-color: var(--bg-app) !important;
            background-image:
                radial-gradient(circle at 8% 14%, {paleta["bg_grad_1"]} 0%, transparent 38%),
                radial-gradient(circle at 92% 84%, {paleta["bg_grad_2"]} 0%, transparent 42%) !important;
            background-attachment: fixed !important;
            color: var(--text-main) !important;
            font-family: 'Montserrat', sans-serif !important;
        }}

        /* Formas orgânicas oficiais da marca em marca d'água ao fundo */
        .stApp::before {{
            content: "";
            position: fixed;
            top: 52%;
            left: 56%;
            transform: translate(-50%, -50%);
            width: 650px;
            height: 650px;
            background-image: url("{logo_simbolo_uri}");
            background-repeat: no-repeat;
            background-position: center;
            background-size: contain;
            opacity: {paleta["watermark_opacity"]};
            mix-blend-mode: {paleta["watermark_blend"]};
            pointer-events: none;
            z-index: 0;
        }}

        .block-container {{
            position: relative;
            z-index: 1;
            padding-top: 1.4rem !important;
        }}

        /* Tipografia Geral */
        .stApp, .stApp p, .stApp label, .stApp span, .stMarkdown {{
            color: var(--text-main);
        }}
        .stCaption, [data-testid="stCaptionContainer"] p {{
            color: var(--text-muted) !important;
            font-size: 0.81rem !important;
            letter-spacing: 0.01em;
        }}

        h1, h2, h3, h4, h5 {{
            font-family: 'Josefin Sans', sans-serif !important;
            color: var(--text-main) !important;
            font-weight: 500 !important;
            letter-spacing: 0.04em !important;
        }}

        /* Cabeçalho Editorial Compacto com Logo Oficial */
        .brand-header {{
            position: relative;
            text-align: center;
            padding: 0.7rem 1.2rem 0.75rem 1.2rem;
            margin-bottom: 0.7rem;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 16px 4px 16px 4px;
            box-shadow: {paleta["shadow"]};
            overflow: hidden;
        }}
        .brand-header::before {{
            content: "";
            position: absolute;
            top: -55px;
            right: -35px;
            width: 160px;
            height: 160px;
            border-radius: 62% 38% 46% 54% / 54% 48% 52% 46%;
            border: 1.2px solid var(--border-strong);
            opacity: 0.45;
            pointer-events: none;
        }}
        .brand-header::after {{
            content: "";
            position: absolute;
            bottom: -65px;
            left: -40px;
            width: 145px;
            height: 145px;
            border-radius: 50% 50% 35% 65% / 55% 45% 55% 45%;
            background: var(--peach-soft);
            opacity: 0.65;
            pointer-events: none;
        }}
        .brand-logo-top {{
            max-width: 185px;
            height: auto;
            mix-blend-mode: {paleta["logo_blend"]};
            margin: 0 auto 2px auto;
            display: block;
            position: relative;
            z-index: 2;
        }}
        .brand-system-tag {{
            font-family: 'Josefin Sans', sans-serif;
            font-size: 0.68rem;
            font-weight: 500;
            letter-spacing: 0.25em;
            text-transform: uppercase;
            color: var(--text-muted);
            margin-top: 2px;
            position: relative;
            z-index: 2;
        }}

        /* Barra Lateral */
        section[data-testid="stSidebar"] {{
            background-color: var(--bg-sidebar) !important;
            border-right: 1px solid var(--border-color) !important;
        }}
        section[data-testid="stSidebar"] hr {{
            border-color: var(--border-color) !important;
            margin: 1rem 0 !important;
        }}
        .sidebar-section-label {{
            font-family: 'Josefin Sans', sans-serif;
            font-size: 0.72rem;
            font-weight: 600;
            letter-spacing: 0.22em;
            text-transform: uppercase;
            color: var(--text-muted);
            margin: 0.35rem 0 0.5rem 0;
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        .sidebar-section-label::after {{
            content: "";
            flex: 1;
            height: 1px;
            background: var(--border-color);
        }}

        /* Botões Primários e Secundários */
        .stButton > button[kind="primary"] {{
            background-color: var(--accent) !important;
            color: var(--accent-text) !important;
            border: 1px solid var(--accent) !important;
            border-radius: 12px 3px 12px 3px !important;
            font-family: 'Josefin Sans', sans-serif !important;
            font-weight: 600 !important;
            font-size: 0.85rem !important;
            letter-spacing: 0.11em !important;
            text-transform: uppercase !important;
            padding: 0.55rem 1.1rem !important;
            box-shadow: 0 4px 14px rgba(184, 132, 111, 0.22) !important;
            transition: all 0.2s ease !important;
        }}
        .stButton > button[kind="primary"]:hover {{
            background-color: var(--accent-hover) !important;
            border-color: var(--accent-hover) !important;
            transform: translateY(-1px);
        }}
        .stButton > button[kind="secondary"],
        .stDownloadButton > button {{
            background-color: var(--bg-card) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--border-strong) !important;
            border-radius: 12px 3px 12px 3px !important;
            font-family: 'Josefin Sans', sans-serif !important;
            font-weight: 500 !important;
            font-size: 0.83rem !important;
            letter-spacing: 0.08em !important;
            text-transform: uppercase !important;
            padding: 0.55rem 1rem !important;
            transition: all 0.18s ease !important;
        }}
        .stButton > button[kind="secondary"]:hover,
        .stDownloadButton > button:hover {{
            background-color: var(--peach-soft) !important;
            border-color: var(--accent) !important;
            color: var(--text-main) !important;
        }}

        /* Inputs, DateInputs, NumberInputs, Selectboxes, Code Tags e Alertas (100% adaptados ao Tema Claro e Escuro) */
        div[data-baseweb="input"],
        div[data-baseweb="input"] > div,
        div[data-baseweb="base-input"],
        div[data-baseweb="select"] > div,
        div[data-testid="stDateInput"] div[data-baseweb="input"],
        div[data-testid="stDateInput"] div[data-baseweb="input"] > div,
        div[data-testid="stNumberInput"] div[data-baseweb="input"] > div,
        div[data-testid="stTextInput"] div[data-baseweb="input"] > div,
        div[data-testid="stFileUploader"] section {{
            background-color: var(--bg-input) !important;
            border-color: var(--border-strong) !important;
            color: var(--text-main) !important;
            border-radius: 10px !important;
        }}
        div[data-baseweb="input"] input,
        div[data-baseweb="base-input"] input,
        div[data-testid="stDateInput"] input,
        div[data-testid="stNumberInput"] input,
        div[data-testid="stTextInput"] input,
        div[data-baseweb="select"] span,
        div[data-baseweb="select"] div {{
            background-color: transparent !important;
            color: var(--text-main) !important;
            -webkit-text-fill-color: var(--text-main) !important;
        }}
        div[data-baseweb="input"] input::placeholder,
        textarea::placeholder {{
            color: var(--text-soft) !important;
            -webkit-text-fill-color: var(--text-soft) !important;
            opacity: 0.85 !important;
        }}
        div[data-baseweb="input"] svg,
        div[data-baseweb="select"] svg,
        div[data-testid="stDateInput"] svg {{
            fill: var(--text-muted) !important;
            color: var(--text-muted) !important;
        }}

        /* Menus Dropdown Flutuantes (Popover / Listbox / Calendar) */
        div[data-baseweb="popover"] > div,
        ul[data-baseweb="menu"],
        div[data-baseweb="calendar"] {{
            background-color: var(--bg-card) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--border-strong) !important;
        }}
        ul[data-baseweb="menu"] li {{
            color: var(--text-main) !important;
        }}
        ul[data-baseweb="menu"] li:hover {{
            background-color: var(--peach-soft) !important;
        }}

        /* Badges inline de código (`01/2026`, `AIza...`, etc.) — evita fundo preto no Tema Claro */
        .stMarkdown code,
        .stCaption code,
        [data-testid="stCaptionContainer"] code,
        label code,
        p code,
        li code {{
            background-color: var(--peach-soft) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--border-strong) !important;
            padding: 2px 7px !important;
            border-radius: 6px !important;
            font-family: 'Montserrat', sans-serif !important;
            font-size: 0.8em !important;
            font-weight: 600 !important;
        }}

        /* Caixas de Alerta (st.success, st.info, st.warning, st.error) — evita verde/azul escuro ilegível */
        div[data-testid="stAlert"],
        div[data-baseweb="notification"] {{
            background-color: var(--bg-card-elev) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--border-strong) !important;
            border-left: 4px solid var(--accent) !important;
            border-radius: 12px 3px 12px 3px !important;
        }}
        div[data-testid="stAlert"] p,
        div[data-testid="stAlert"] span,
        div[data-testid="stAlert"] div,
        div[data-baseweb="notification"] p,
        div[data-baseweb="notification"] span {{
            color: var(--text-main) !important;
        }}

        /* Chat Input inferior */
        div[data-testid="stChatInput"],
        div[data-testid="stChatInput"] > div,
        div[data-testid="stChatInput"] textarea {{
            background-color: var(--bg-input) !important;
            color: var(--text-main) !important;
            -webkit-text-fill-color: var(--text-main) !important;
            border-color: var(--border-strong) !important;
        }}

        details[data-testid="stExpander"] {{
            background-color: var(--bg-card) !important;
            border: 1px solid var(--border-color) !important;
            border-radius: 14px 3px 14px 3px !important;
        }}
        details[data-testid="stExpander"] summary,
        details[data-testid="stExpander"] summary p,
        details[data-testid="stExpander"] summary span {{
            color: var(--text-main) !important;
        }}

        /* Métricas (KPI Cards) */
        div[data-testid="stMetric"] {{
            background-color: var(--bg-card) !important;
            padding: 16px 20px !important;
            border-radius: 18px 4px 18px 4px !important;
            border: 1px solid var(--border-color) !important;
            box-shadow: {paleta["shadow"]} !important;
        }}
        div[data-testid="stMetricLabel"] p {{
            font-family: 'Josefin Sans', sans-serif !important;
            font-size: 0.74rem !important;
            font-weight: 600 !important;
            letter-spacing: 0.14em !important;
            text-transform: uppercase !important;
            color: var(--text-muted) !important;
        }}
        div[data-testid="stMetricValue"] {{
            font-family: 'Cormorant Garamond', serif !important;
            font-size: 1.75rem !important;
            font-weight: 600 !important;
            color: var(--text-main) !important;
        }}

        /* Painéis de Ação Editorial */
        .action-box {{
            background: var(--bg-card);
            padding: 20px 24px;
            border-radius: 18px 4px 18px 4px;
            border: 1px solid var(--border-strong);
            box-shadow: {paleta["shadow"]};
            margin: 1.1rem 0;
        }}

        .section-heading {{
            font-family: 'Josefin Sans', sans-serif;
            font-size: 0.82rem;
            font-weight: 600;
            letter-spacing: 0.2em;
            text-transform: uppercase;
            color: var(--text-muted);
            margin: 1.1rem 0 0.65rem 0;
            padding-bottom: 0.35rem;
            border-bottom: 1px solid var(--border-color);
        }}

        /* Abas de Navegação no Padrão Windows Desktop (Folder / Ribbon Tabs) */
        div[data-baseweb="tab-list"] {{
            background-color: var(--bg-sidebar) !important;
            border: 1px solid var(--border-strong) !important;
            border-bottom: 2px solid var(--accent) !important;
            border-radius: 10px 10px 0 0 !important;
            padding: 6px 8px 0 8px !important;
            gap: 6px !important;
        }}
        button[data-baseweb="tab"] {{
            font-family: 'Montserrat', sans-serif !important;
            font-size: 0.82rem !important;
            font-weight: 600 !important;
            letter-spacing: 0.04em !important;
            text-transform: none !important;
            color: var(--text-muted) !important;
            background-color: var(--bg-card-elev) !important;
            border: 1px solid var(--border-color) !important;
            border-bottom: none !important;
            border-radius: 8px 8px 0 0 !important;
            padding: 0.55rem 1.15rem !important;
            margin-bottom: -1px !important;
            transition: all 0.15s ease !important;
        }}
        button[data-baseweb="tab"]:hover {{
            background-color: var(--peach-soft) !important;
            color: var(--text-main) !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            background-color: var(--bg-card) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--accent) !important;
            border-top: 3px solid var(--accent) !important;
            border-bottom: 2px solid var(--bg-card) !important;
            box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.04) !important;
        }}
        div[data-baseweb="tab-highlight"] {{
            display: none !important;
        }}

        /* Barra Superior de Abas Principais estilo Programa Windows (.win-tabs-divider) */
        .win-tabs-divider {{
            height: 3px;
            background: var(--accent);
            margin: -6px 0 18px 0;
            border-radius: 2px;
        }}

        /* Rodapé discreto com versão oficial do sistema */
        .atelier-footer {{
            margin-top: 2.5rem;
            padding: 0.85rem 0 0.35rem 0;
            border-top: 1px solid var(--border-color);
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            font-size: 0.72rem;
            color: var(--text-soft);
            letter-spacing: 0.05em;
        }}
        .atelier-footer-ver {{
            font-family: 'Josefin Sans', sans-serif;
            font-weight: 600;
            letter-spacing: 0.14em;
            text-transform: uppercase;
            color: var(--text-muted);
            padding: 2px 8px;
            border: 1px solid var(--border-color);
            border-radius: 99px;
            background: var(--bg-card);
        }}

        /* Botão Flutuante de Chat por Voz do Diretor Executivo Raphinha das Finanças (acompanha todas as abas) */
        .st-key-raphinha_fab_container,
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.raphinha-fab-anchor) {{
            position: fixed !important;
            bottom: 24px !important;
            right: 24px !important;
            z-index: 99999 !important;
            width: auto !important;
            min-width: 0 !important;
            max-width: 280px !important;
            background: transparent !important;
            border: none !important;
            padding: 0 !important;
            margin: 0 !important;
            box-shadow: none !important;
            pointer-events: auto !important;
        }}
        /* Na aba de chat onde existe a barra inferior stBottom, sobe o botão flutuante para nunca colidir */
        .stApp:has([data-testid="stBottom"]) .st-key-raphinha_fab_container,
        .stApp:has([data-testid="stBottom"]) div[data-testid="stVerticalBlockBorderWrapper"]:has(.raphinha-fab-anchor) {{
            bottom: 138px !important;
        }}
        /* Garante espaço de respiro no fim da página quando há barra fixa de chat (stBottom) para nada ficar coberto */
        .stApp:has([data-testid="stBottom"]) .block-container {{
            padding-bottom: 120px !important;
        }}
        .st-key-raphinha_fab_container div[data-testid="stElementContainer"]:has(.raphinha-fab-anchor) {{
            display: none !important;
        }}
        .st-key-raphinha_fab_container div[data-testid="stPopover"] > button,
        .st-key-raphinha_fab_popover div[data-testid="stPopover"] > button,
        .st-key-raphinha_fab_popover button {{
            background-color: var(--bg-card) !important;
            color: var(--text-main) !important;
            border: 2px solid var(--accent) !important;
            border-radius: 999px !important;
            padding: 8px 18px 8px 58px !important;
            min-height: 56px !important;
            width: auto !important;
            box-shadow: 0 10px 28px rgba(0, 0, 0, 0.24) !important;
            font-family: 'Josefin Sans', sans-serif !important;
            font-weight: 700 !important;
            font-size: 0.80rem !important;
            letter-spacing: 0.08em !important;
            text-transform: uppercase !important;
            position: relative !important;
            overflow: visible !important;
            transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease !important;
        }}
        .st-key-raphinha_fab_container div[data-testid="stPopover"] > button::before,
        .st-key-raphinha_fab_popover div[data-testid="stPopover"] > button::before,
        .st-key-raphinha_fab_popover button::before {{
            content: "" !important;
            position: absolute !important;
            left: 6px !important;
            top: 50% !important;
            transform: translateY(-50%) !important;
            width: 42px !important;
            height: 42px !important;
            border-radius: 50% !important;
            background-image: url("{raphinha_fab_uri}") !important;
            background-size: cover !important;
            background-position: center top !important;
            background-repeat: no-repeat !important;
            border: 1.5px solid var(--accent) !important;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18) !important;
            pointer-events: none !important;
        }}
        .st-key-raphinha_fab_container div[data-testid="stPopover"] > button:hover,
        .st-key-raphinha_fab_popover button:hover {{
            transform: translateY(-2px) scale(1.02) !important;
            box-shadow: 0 14px 32px rgba(184, 132, 111, 0.42) !important;
            border-color: var(--accent-hover) !important;
        }}
        /* Contraste garantido do balão flutuante (Popover) e do gravador de voz st.audio_input nos temas claro e escuro */
        div[data-testid="stPopoverBody"],
        div[data-baseweb="popover"] > div {{
            background-color: var(--bg-card) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--border-strong) !important;
            border-radius: 16px !important;
            box-shadow: 0 14px 36px rgba(0, 0, 0, 0.25) !important;
        }}
        div[data-testid="stPopoverBody"] p,
        div[data-testid="stPopoverBody"] label,
        div[data-testid="stPopoverBody"] span {{
            color: var(--text-main) !important;
        }}
        div[data-testid="stPopoverBody"] input,
        div[data-testid="stPopoverBody"] textarea,
        div[data-testid="stPopoverBody"] div[data-baseweb="base-input"] {{
            background-color: var(--bg-card-elev) !important;
            color: var(--text-main) !important;
            -webkit-text-fill-color: var(--text-main) !important;
            border-color: var(--border-strong) !important;
        }}
        div[data-testid="stPopoverBody"] button[kind="secondaryFormSubmit"],
        div[data-testid="stPopoverBody"] button[kind="secondary"] {{
            background-color: var(--bg-card-elev) !important;
            color: var(--text-main) !important;
            border: 1px solid var(--border-strong) !important;
        }}
        div[data-testid="stAudioInput"] {{
            background-color: var(--bg-card-elev) !important;
            border: 1px solid var(--border-strong) !important;
            border-radius: 12px !important;
            padding: 8px 12px !important;
        }}
        div[data-testid="stAudioInput"] > div {{
            background-color: var(--bg-card) !important;
            border-radius: 10px !important;
        }}
        div[data-testid="stAudioInput"] button {{
            background-color: var(--accent) !important;
            color: #FFFFFF !important;
            border-radius: 999px !important;
        }}
        div[data-testid="stAudioInput"] button svg {{
            fill: #FFFFFF !important;
            color: #FFFFFF !important;
        }}
        div[data-testid="stAudioInput"] [data-testid="stAudioInputWaveTimeCode"],
        div[data-testid="stAudioInput"] span {{
            color: var(--text-main) !important;
        }}
        @media (max-width: 768px) {{
            .st-key-raphinha_fab_container,
            div[data-testid="stVerticalBlockBorderWrapper"]:has(.raphinha-fab-anchor) {{
                bottom: 16px !important;
                right: 14px !important;
            }}
            .stApp:has([data-testid="stBottom"]) .st-key-raphinha_fab_container {{
                bottom: 124px !important;
            }}
            .st-key-raphinha_fab_container div[data-testid="stPopover"] > button,
            .st-key-raphinha_fab_popover button {{
                padding: 6px 14px 6px 50px !important;
                min-height: 48px !important;
                font-size: 0.72rem !important;
            }}
            .st-key-raphinha_fab_container div[data-testid="stPopover"] > button::before,
            .st-key-raphinha_fab_popover button::before {{
                width: 36px !important;
                height: 36px !important;
            }}
        }}

        /* Cartões dos 3 Bancos (Bradesco, Stone, Nubank) */
        .bank-card {{
            position: relative;
            background: var(--bg-card);
            padding: 18px 22px;
            border-radius: 18px 4px 18px 4px;
            border: 1px solid var(--border-color);
            box-shadow: {paleta["shadow"]};
            margin-bottom: 0.75rem;
            overflow: hidden;
        }}
        .bank-card::before {{
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            width: 3px;
            height: 100%;
            background: var(--accent);
            opacity: 0.85;
        }}
        .bank-card-header {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 6px;
        }}
        .bank-card-title {{
            font-family: 'Josefin Sans', sans-serif;
            font-size: 0.78rem;
            font-weight: 600;
            letter-spacing: 0.22em;
            text-transform: uppercase;
            color: var(--text-muted);
        }}
        .bank-dot {{
            width: 8px;
            height: 8px;
            border-radius: 50%;
            display: inline-block;
        }}
        .bank-card-date {{
            font-family: 'Cormorant Garamond', serif;
            font-size: 1.55rem;
            font-weight: 600;
            color: var(--text-main);
            line-height: 1.2;
            margin-bottom: 6px;
        }}
        .bank-card-badge {{
            font-size: 0.78rem;
            font-weight: 500;
            margin-bottom: 4px;
            letter-spacing: 0.02em;
        }}
        .bank-card-sub {{
            font-size: 0.72rem;
            color: var(--text-soft);
        }}

        /* Status Pill Minimalista */
        .status-pill {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 3px 10px;
            border-radius: 99px;
            font-size: 0.72rem;
            font-weight: 500;
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            color: var(--text-muted);
        }}
        .status-dot {{
            width: 6px;
            height: 6px;
            border-radius: 50%;
            display: inline-block;
        }}

        /* =====================================================================
           RESPONSIVIDADE MOBILE-FIRST (CELULARES IPHONE & ANDROID <= 768px)
           ===================================================================== */
        @media (max-width: 768px) {{
            .block-container {{
                padding-top: 0.65rem !important;
                padding-left: 0.75rem !important;
                padding-right: 0.75rem !important;
                padding-bottom: 2rem !important;
            }}
            .stApp::before {{
                width: 310px;
                height: 310px;
                left: 50%;
            }}
            .brand-header {{
                padding: 0.75rem 0.9rem 0.85rem 0.9rem;
                margin-bottom: 0.85rem;
                border-radius: 16px 3px 16px 3px;
            }}
            .brand-logo-top {{
                max-width: 175px;
            }}
            .brand-system-tag {{
                font-size: 0.62rem;
                letter-spacing: 0.16em;
            }}
            .action-box {{
                padding: 14px 14px;
                margin: 0.75rem 0;
                border-radius: 14px 3px 14px 3px;
            }}
            .bank-card {{
                padding: 13px 15px;
                margin-bottom: 0.5rem;
            }}
            .bank-card-date {{
                font-size: 1.28rem;
            }}
            div[data-testid="stMetric"] {{
                padding: 12px 14px !important;
                margin-bottom: 6px !important;
            }}
            div[data-testid="stMetricValue"] {{
                font-size: 1.38rem !important;
            }}
            .stButton > button[kind="primary"],
            .stButton > button[kind="secondary"],
            .stDownloadButton > button {{
                font-size: 0.76rem !important;
                padding: 0.5rem 0.7rem !important;
                min-height: 42px !important;
            }}
            button[data-baseweb="tab"] {{
                font-size: 0.72rem !important;
                padding: 0.45rem 0.65rem !important;
                letter-spacing: 0.06em !important;
            }}
        }}
        </style>
    """, unsafe_allow_html=True)

    if exibir_banner:
        st.markdown(f"""
            <div class="brand-header">
                <img src="{logo_completo_uri}" class="brand-logo-top" alt="Amanda Magalhães Atelier">
                <div class="brand-system-tag">Gestão Financeira &amp; Conciliação Automática · Web Locação</div>
            </div>
        """, unsafe_allow_html=True)


def renderizar_rodape_versao():
    """Exibe de forma discreta e elegante a versão atual do sistema no rodapé."""
    st.markdown(
        f"""
        <div class="atelier-footer">
            <span>Amanda Magalhães Atelier · Sistema de Gestão Financeira &amp; Inteligência</span>
            <span class="atelier-footer-ver">Versão {VERSAO_SISTEMA}</span>
        </div>
        """,
        unsafe_allow_html=True
    )


def renderizar_painel_controle_bancos():
    """Exibe no topo do sistema os cartões permanentes de Bradesco, Stone e Nubank com design editorial."""
    controle = carregar_controle_bancos()
    st.markdown('<div class="section-heading">Controle Permanente de Últimos Lançamentos por Banco (OFX)</div>', unsafe_allow_html=True)
    cores_instituicao = {"Bradesco": "#B85D57", "Stone": "#4B8F6E", "Nubank": "#7E5A9B"}
    cols = st.columns(3)

    for idx, nome_b in enumerate(BANCOS_PRINCIPAIS):
        dados_b = controle.get(nome_b, {})
        data_iso = dados_b.get("ultima_data_iso", "")
        titulo_data, badge_txt, cor_badge = formatar_status_data_banco(data_iso)
        conta_txt = f"Conta: {dados_b['conta']}" if dados_b.get("conta") else "Reconhecimento automático OFX"
        periodo_txt = f"Período OFX: {dados_b['periodo_ofx']}" if dados_b.get("periodo_ofx") else ""
        status_conc = dados_b.get("status_conciliacao", "")
        atualizado_em = dados_b.get("atualizado_em", "")
        rodape_extra = f"{periodo_txt} · {status_conc}" if (periodo_txt and status_conc) else (periodo_txt or status_conc or conta_txt)
        if atualizado_em:
            rodape_extra += f" ({atualizado_em})"
        cor_dot = cores_instituicao.get(nome_b, "#B8846F")

        with cols[idx]:
            st.markdown(f"""
                <div class="bank-card">
                    <div class="bank-card-header">
                        <span class="bank-card-title">{nome_b}</span>
                        <span class="bank-dot" style="background-color: {cor_dot};"></span>
                    </div>
                    <div class="bank-card-date">{titulo_data}</div>
                    <div class="bank-card-badge" style="color: {cor_badge};">{badge_txt}</div>
                    <div class="bank-card-sub">{rodape_extra}</div>
                </div>
            """, unsafe_allow_html=True)


def limpar_bases_editores():
    """Limpa os snapshots de base dos editores quando uma ação em lote altera o df_master."""
    chaves_remover = [k for k in st.session_state.keys() if k.startswith("base_ed_")]
    for k in chaves_remover:
        st.session_state.pop(k, None)


def sincronizar_edicao_master(chave_editor):
    """Sincroniza edições unitárias, em bloco (Shift+Espaço) e Modo Shift em 2 Cliques com o df_master e memória FITID."""
    if "df_master" not in st.session_state:
        return
    chave_base = f"base_{chave_editor}"
    base_df = st.session_state.get(chave_base)
    if base_df is None or base_df.empty:
        return

    estado_ed = st.session_state.get(chave_editor, {})
    edited_rows = estado_ed.get("edited_rows", {})
    indices_visiveis = list(base_df.index)
    colunas_editaveis = ["Lançar?", "Nome no Sistema", "Categoria", "Grupo"]

    indices_alterados = []
    indices_texto_editado = []
    indices_grupo_movido = []
    mudancas_lancar = []

    for pos, idx_real in enumerate(indices_visiveis):
        mudancas = edited_rows.get(pos, edited_rows.get(str(pos), {}))
        for col in colunas_editaveis:
            if col not in base_df.columns:
                continue
            val_final = mudancas[col] if col in mudancas else base_df.at[idx_real, col]
            val_atual_master = st.session_state["df_master"].at[idx_real, col]
            if val_atual_master != val_final:
                st.session_state["df_master"].at[idx_real, col] = val_final
                if idx_real not in indices_alterados:
                    indices_alterados.append(idx_real)
                if col == "Lançar?":
                    mudancas_lancar.append((pos, idx_real, bool(val_final)))
                elif col == "Grupo":
                    if idx_real not in indices_grupo_movido:
                        indices_grupo_movido.append(idx_real)
                    if val_final == "Duplicidade":
                        st.session_state["df_master"].at[idx_real, "Lançar?"] = False
                        st.session_state["df_master"].at[idx_real, "Detalhe"] = "Movido manualmente para Duplicidades"
                    else:
                        st.session_state["df_master"].at[idx_real, "Lançar?"] = True
                        st.session_state["df_master"].at[idx_real, "Detalhe"] = f"Movido manualmente para {val_final}"
                        if st.session_state["df_master"].at[idx_real, "Categoria"] == "Ignorar / Não Lançar":
                            st.session_state["df_master"].at[idx_real, "Categoria"] = "Gastos gerais"
                            if idx_real not in indices_texto_editado:
                                indices_texto_editado.append(idx_real)
                else:
                    if idx_real not in indices_texto_editado:
                        indices_texto_editado.append(idx_real)
                    if col == "Categoria" and val_final == "Ignorar / Não Lançar":
                        st.session_state["df_master"].at[idx_real, "Lançar?"] = False

    if st.session_state.get("modo_shift_sequencia", False) and len(mudancas_lancar) == 1:
        pos_clicada, _, valor_clicado = mudancas_lancar[0]
        partes_chave = chave_editor.split("_")
        id_tabela = partes_chave[1] if len(partes_chave) > 1 else chave_editor
        ancora = st.session_state.get("ancora_shift")

        if (
            ancora is not None
            and ancora.get("tabela") == id_tabela
            and ancora.get("pos") != pos_clicada
            and ancora.get("valor") == valor_clicado
        ):
            pos_ini = min(ancora["pos"], pos_clicada)
            pos_fim = max(ancora["pos"], pos_clicada)
            if pos_fim < len(indices_visiveis):
                indices_intervalo = indices_visiveis[pos_ini : pos_fim + 1]
                st.session_state["df_master"].loc[indices_intervalo, "Lançar?"] = valor_clicado
                for idx_int in indices_intervalo:
                    if idx_int not in indices_alterados:
                        indices_alterados.append(idx_int)
                acao_txt = "marcadas" if valor_clicado else "desmarcadas"
                st.session_state["aviso_shift_lote"] = (
                    f"Intervalo aplicado: linhas {pos_ini + 1} até {pos_fim + 1} "
                    f"({len(indices_intervalo)} despesas) foram {acao_txt}."
                )
                st.session_state["ancora_shift"] = None
                registrar_na_memoria_fitid(st.session_state["df_master"], indices_alterados, salvar_textos=False)
                if indices_texto_editado:
                    registrar_na_memoria_fitid(st.session_state["df_master"], indices_texto_editado, salvar_textos=True)
                limpar_bases_editores()
                st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
                return
        else:
            st.session_state["ancora_shift"] = {
                "tabela": id_tabela,
                "pos": pos_clicada,
                "valor": valor_clicado
            }
            acao_anc = "MARCAR" if valor_clicado else "DESMARCAR"
            st.session_state["aviso_shift_lote"] = (
                f"1º clique na Linha Nº {pos_clicada + 1}. Clique na linha final para {acao_anc} o intervalo."
            )
    elif len(mudancas_lancar) > 1:
        st.session_state["ancora_shift"] = None

    if indices_alterados:
        registrar_na_memoria_fitid(st.session_state["df_master"], indices_alterados, salvar_textos=False)
    if indices_texto_editado:
        registrar_na_memoria_fitid(st.session_state["df_master"], indices_texto_editado, salvar_textos=True)
    if indices_grupo_movido:
        registrar_na_memoria_fitid(st.session_state["df_master"], indices_grupo_movido, salvar_textos=False, salvar_grupo_manual=True)
        nomes_abas_bonitos = {"Pronto": "Prontos", "Sócios": "Sócios", "Revisão": "Equipe & Revisão", "Duplicidade": "Duplicidades"}
        ultimo_grp = st.session_state["df_master"].at[indices_grupo_movido[-1], "Grupo"]
        st.session_state["aviso_shift_lote"] = f"{len(indices_grupo_movido)} lançamento(s) movido(s) para {nomes_abas_bonitos.get(ultimo_grp, ultimo_grp)}."
        limpar_bases_editores()
        st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1


OPCOES_GRUPOS_MOVER = ["Pronto", "Sócios", "Revisão", "Duplicidade"]
MAPA_ROTULOS_MOVER = {
    "Mover para: Prontos": "Pronto",
    "Mover para: Sócios": "Sócios",
    "Mover para: Equipe & Revisão": "Revisão",
    "Mover para: Duplicidades": "Duplicidade"
}


def mover_lancamentos_para_grupo(indices_alvo, novo_grupo):
    """Move um conjunto de índices do df_master para outra aba ('Pronto', 'Sócios', 'Revisão', 'Duplicidade')."""
    if not len(indices_alvo) or novo_grupo not in OPCOES_GRUPOS_MOVER:
        return 0
    idx_list = list(indices_alvo)
    st.session_state["df_master"].loc[idx_list, "Grupo"] = novo_grupo
    if novo_grupo == "Duplicidade":
        st.session_state["df_master"].loc[idx_list, "Lançar?"] = False
        st.session_state["df_master"].loc[idx_list, "Detalhe"] = "Movido manualmente para Duplicidades"
    else:
        st.session_state["df_master"].loc[idx_list, "Lançar?"] = True
        st.session_state["df_master"].loc[idx_list, "Detalhe"] = f"Movido manualmente para {novo_grupo}"
        for ix in idx_list:
            if st.session_state["df_master"].at[ix, "Categoria"] == "Ignorar / Não Lançar":
                st.session_state["df_master"].at[ix, "Categoria"] = "Gastos gerais"
    registrar_na_memoria_fitid(st.session_state["df_master"], idx_list, salvar_textos=True, salvar_grupo_manual=True)
    st.session_state["ancora_shift"] = None
    limpar_bases_editores()
    st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
    return len(idx_list)


def aplicar_intervalo_linhas(df_visivel, linha_ini, linha_fim, novo_status=None, nova_categoria=None, novo_grupo=None):
    """Aplica marcação/desmarcação, categoria ou mudança de aba em um intervalo de linhas (1-based) apenas na visão atual."""
    if df_visivel.empty:
        return 0
    lista_categorias = carregar_tipos_pagamento()
    total_linhas = len(df_visivel)
    ini = max(1, min(int(linha_ini), int(linha_fim)))
    fim = min(total_linhas, max(int(linha_ini), int(linha_fim)))
    indices_alvo = list(df_visivel.index[ini - 1 : fim])
    if not indices_alvo:
        return 0

    if novo_grupo and novo_grupo in OPCOES_GRUPOS_MOVER:
        return mover_lancamentos_para_grupo(indices_alvo, novo_grupo)

    if novo_status is not None:
        st.session_state["df_master"].loc[indices_alvo, "Lançar?"] = bool(novo_status)
    mudou_cat = bool(nova_categoria and nova_categoria != "Manter categorias atuais")
    if mudou_cat:
        st.session_state["df_master"].loc[indices_alvo, "Categoria"] = normalizar_categoria_valida(nova_categoria, lista_categorias)

    registrar_na_memoria_fitid(st.session_state["df_master"], indices_alvo, salvar_textos=mudou_cat)
    st.session_state["ancora_shift"] = None
    limpar_bases_editores()
    st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
    return len(indices_alvo)


def renderizar_controles_intervalo(df_visivel, sufixo_id):
    """Exibe barra compacta para marcar/desmarcar, categorizar ou mover para outra aba um intervalo de linhas ou os itens marcados."""
    total_l = len(df_visivel)
    if total_l < 1:
        return
    lista_categorias = carregar_tipos_pagamento()

    c_mv1, c_mv2, c_mv3 = st.columns([2.0, 1.4, 2.6])
    with c_mv1:
        rotulo_dest = st.selectbox(
            "Mover para:",
            options=list(MAPA_ROTULOS_MOVER.keys()),
            key=f"sel_mv_aba_{sufixo_id}",
            label_visibility="collapsed"
        )
    with c_mv2:
        grp_alvo = MAPA_ROTULOS_MOVER[rotulo_dest]
        nome_curto_dest = rotulo_dest.replace("Mover para: ", "")
        indices_marcados_aba = list(df_visivel[df_visivel["Lançar?"] == True].index)
        if st.button(f"Mover Marcados ({len(indices_marcados_aba)}) → {nome_curto_dest}", key=f"btn_mv_marc_{sufixo_id}", use_container_width=True):
            if indices_marcados_aba:
                qtd_m = mover_lancamentos_para_grupo(indices_marcados_aba, grp_alvo)
                st.session_state["aviso_shift_lote"] = f"{qtd_m} lançamento(s) movido(s) para {nome_curto_dest}."
                st.rerun()
            else:
                st.warning("Marque a coluna 'Autorizar?' nos itens que deseja mover (ou altere diretamente na coluna 'Mover para' da linha).")
    with c_mv3:
        st.caption("Você também pode mover um item isolado alterando a coluna 'Mover para (Aba)' diretamente na linha da tabela.")

    if total_l <= 1:
        return

    with st.expander(f"Selecionar Intervalo por Número da Linha (Linhas 1 a {total_l})", expanded=False):
        c_i1, c_i2, c_i3, c_i4, c_i5, c_i6 = st.columns([0.9, 0.9, 1.2, 1.2, 1.8, 1.6])
        with c_i1:
            l_ini = st.number_input("Da linha Nº:", min_value=1, max_value=total_l, value=1, step=1, key=f"rng_ini_{sufixo_id}")
        with c_i2:
            l_fim = st.number_input("Até a linha Nº:", min_value=1, max_value=total_l, value=min(10, total_l), step=1, key=f"rng_fim_{sufixo_id}")
        with c_i3:
            st.write("")
            if st.button(f"Marcar ({int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))})", key=f"btn_rng_m_{sufixo_id}", use_container_width=True):
                qtd = aplicar_intervalo_linhas(df_visivel, l_ini, l_fim, novo_status=True)
                st.session_state["aviso_shift_lote"] = f"{qtd} lançamentos (linhas {int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))}) marcados."
                st.rerun()
        with c_i4:
            st.write("")
            if st.button(f"Desmarcar ({int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))})", key=f"btn_rng_d_{sufixo_id}", use_container_width=True):
                qtd = aplicar_intervalo_linhas(df_visivel, l_ini, l_fim, novo_status=False)
                st.session_state["aviso_shift_lote"] = f"{qtd} lançamentos (linhas {int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))}) desmarcados."
                st.rerun()
        with c_i5:
            cat_lote = st.selectbox(
                "Mudar categoria do intervalo:",
                options=["Manter categorias atuais"] + lista_categorias,
                key=f"rng_cat_{sufixo_id}"
            )
            if cat_lote != "Manter categorias atuais":
                if st.button("Aplicar Categoria", key=f"btn_rng_c_{sufixo_id}", use_container_width=True):
                    qtd = aplicar_intervalo_linhas(df_visivel, l_ini, l_fim, nova_categoria=cat_lote)
                    st.session_state["aviso_shift_lote"] = f"Categoria '{cat_lote}' aplicada nas linhas {int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))} ({qtd} itens)."
                    st.rerun()
        with c_i6:
            dest_rng = st.selectbox(
                "Mover intervalo para:",
                options=["Manter na aba atual"] + list(MAPA_ROTULOS_MOVER.keys()),
                key=f"rng_mv_{sufixo_id}"
            )
            if dest_rng != "Manter na aba atual":
                if st.button(f"Mover ({int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))})", key=f"btn_rng_mv_{sufixo_id}", use_container_width=True):
                    qtd = aplicar_intervalo_linhas(df_visivel, l_ini, l_fim, novo_grupo=MAPA_ROTULOS_MOVER[dest_rng])
                    st.session_state["aviso_shift_lote"] = f"Linhas {int(min(l_ini, l_fim))} a {int(max(l_ini, l_fim))} ({qtd} itens) movidas."
                    st.rerun()


def renderizar_editor_travado(df_fatia, colunas_exibir, config_colunas, chave_editor):
    """Renderiza o st.data_editor com altura total em pixels (inteiro positivo) para eliminar a barra de rolagem interna e nunca voltar ao topo."""
    chave_base = f"base_{chave_editor}"
    if chave_base not in st.session_state:
        df_copia = df_fatia.copy()
        df_copia["Nº"] = range(1, len(df_copia) + 1)
        st.session_state[chave_base] = df_copia

    colunas_com_num = ["Nº"] + [c for c in colunas_exibir if c != "Nº"]
    qtd_linhas = len(st.session_state[chave_base])
    altura_tabela = int(max(180, (qtd_linhas + 1) * 35 + 18))
    return st.data_editor(
        st.session_state[chave_base][colunas_com_num],
        column_config=config_colunas,
        hide_index=True,
        use_container_width=True,
        height=altura_tabela,
        key=chave_editor,
        on_change=sincronizar_edicao_master,
        args=(chave_editor,)
    )


def renderizar_sidebar(lista_categorias):
    """
    Renderiza a barra lateral limpa e executiva:
    - Sócio Conectado (Trocar Senha e Logout)
    - Aparência / Tema (Tema Claro | Tema Escuro)
    - Navegação entre os módulos liberados
    (Todas as configurações, regras, chaves de IA, credenciais do robô e permissões ficam centralizadas no menu '04 · Configurações & Preferências', exclusivo para Raphael Caiado).
    """
    u_atual = obter_usuario_logado()
    eh_adm_max = bool(
        u_atual and (
            u_atual.get("is_master_admin")
            or u_atual.get("email", "").lower() == EMAIL_ADM_MAXIMO
        )
    )
    mapa_perm = {
        OPCOES_MENU_SISTEMA[0]: "mod_conciliacao_ofx",
        OPCOES_MENU_SISTEMA[1]: "mod_relatorio_dre",
        OPCOES_MENU_SISTEMA[2]: "mod_consultoria_ia",
        OPCOES_MENU_SISTEMA[4]: "mod_relatorio_dre"
    }
    opcoes_menu = [m for m in (OPCOES_MENU_SISTEMA[0], OPCOES_MENU_SISTEMA[1], OPCOES_MENU_SISTEMA[2], OPCOES_MENU_SISTEMA[4]) if usuario_tem_permissao(mapa_perm[m])]
    if eh_adm_max:
        opcoes_menu.append(OPCOES_MENU_SISTEMA[3])
    if not opcoes_menu:
        opcoes_menu = [OPCOES_MENU_SISTEMA[1]]

    if "modulo_navegacao" not in st.session_state or st.session_state["modulo_navegacao"] not in opcoes_menu:
        st.session_state["modulo_navegacao"] = opcoes_menu[0]

    tema_atual = obter_tema_atual()

    def _ao_mudar_sidebar():
        st.session_state["modulo_navegacao"] = st.session_state["radio_menu_sidebar"]

    cfg_g = carregar_config_ia_e_google()
    email_robo = str(cfg_g.get("weblocacao_email", "rosario.kenneth3387@emailhub.kr")).strip() or "rosario.kenneth3387@emailhub.kr"
    senha_robo = str(cfg_g.get("weblocacao_senha", "UsuárioAI1!04")).strip() or "UsuárioAI1!04"
    incluir_obs = bool(cfg_g.get("weblocacao_incluir_obs", False))

    with st.sidebar:
        # 1. Identificação do Sócio Logado, Troca de Senha e Logout
        renderizar_painel_conta_e_admin_sidebar()

        # 2. Seletor de Tema Claro / Tema Escuro
        st.markdown('<div class="sidebar-section-label">Aparência / Tema</div>', unsafe_allow_html=True)
        c_t1, c_t2 = st.columns(2)
        with c_t1:
            if st.button(
                "Tema Claro",
                type="primary" if tema_atual == "claro" else "secondary",
                use_container_width=True,
                key="btn_tema_claro"
            ):
                st.session_state["tema_atelier"] = "claro"
                salvar_config_ia_e_google({"tema_atelier": "claro"})
                st.rerun()
        with c_t2:
            if st.button(
                "Tema Escuro",
                type="primary" if tema_atual == "escuro" else "secondary",
                use_container_width=True,
                key="btn_tema_escuro"
            ):
                st.session_state["tema_atelier"] = "escuro"
                salvar_config_ia_e_google({"tema_atelier": "escuro"})
                st.rerun()

        st.divider()
        st.markdown('<div class="sidebar-section-label">Navegação</div>', unsafe_allow_html=True)
        idx_menu = opcoes_menu.index(st.session_state["modulo_navegacao"]) if st.session_state["modulo_navegacao"] in opcoes_menu else 0
        st.radio(
            "Selecione o Módulo:",
            options=opcoes_menu,
            index=idx_menu,
            key="radio_menu_sidebar",
            on_change=_ao_mudar_sidebar,
            label_visibility="collapsed"
        )

        # Atalho rápido de 1 clique para Sincronizar com a Nuvem (visível somente para Raphael Caiado)
        if eh_adm_max:
            st.divider()
            st.markdown('<div class="sidebar-section-label">Nuvem dos Sócios</div>', unsafe_allow_html=True)
            if st.button("Sincronizar Dados com a Nuvem", type="primary", use_container_width=True, key="btn_sb_sync_cloud_fast"):
                with st.spinner("Enviando memória histórica, DRE, Caixa e configurações para a nuvem..."):
                    try:
                        from cloud_sync import sincronizar_sistema_com_github
                        res_sync = sincronizar_sistema_com_github()
                        st.success(f"Nuvem atualizada ({res_sync['arquivos_sincronizados']} arquivos · commit {res_sync['commit_sha']}).")
                    except Exception as e_sync:
                        st.error(f"Erro ao sincronizar com a nuvem: {e_sync}")

    return email_robo, senha_robo, incluir_obs


def renderizar_tela_configuracoes_e_preferencias(lista_categorias):
    """
    Módulo dedicado '04 · Configurações & Preferências' (EXCLUSIVO PARA RAPHAEL CAIADO - raphaelfcaiado@gmail.com).
    Reúne em um único lugar organizado por abas todas as configurações do sistema, sem nada espalhado pelas outras telas:
    1. Permissões & Acessos dos Sócios (Amanda e Breno)
    2. Regras Automáticas (De-Para) & Catálogo de Tipos de Pagamento
    3. Inteligência Artificial (Chave Gemini), Link Permanente Google & Nuvem
    4. Robô Web Locação, Base Histórica & Controle de Datas dos Bancos
    """
    u_atual = obter_usuario_logado()
    eh_adm_max = bool(
        u_atual and (
            u_atual.get("is_master_admin")
            or u_atual.get("email", "").lower() == EMAIL_ADM_MAXIMO
        )
    )
    if not eh_adm_max:
        st.error("Acesso restrito ao Administrador Máximo (Raphael Caiado).")
        return

    from gemini_service import renderizar_painel_config_google_e_gemini

    st.markdown('<div class="section-heading">04 · Configurações &amp; Preferências do Sistema (Exclusivo Administrador Máximo)</div>', unsafe_allow_html=True)
    st.caption(
        "Central administrativa exclusiva de **Raphael Caiado** (`raphaelfcaiado@gmail.com`). "
        "Todas as configurações técnicas, permissões de sócios, regras De-Para, chaves de IA e sincronização em nuvem ficam concentradas aqui."
    )

    aba_perm, aba_regras, aba_ia_google, aba_robo_hist = st.tabs([
        "1 · Acessos & Permissões dos Sócios",
        "2 · Regras Automáticas & Tipos",
        "3 · Chave Gemini IA & Link Google",
        "4 · Robô Web Locação & Base Histórica"
    ])

    with aba_perm:
        renderizar_painel_adm_maximo(forcar_exibicao=True)

    with aba_regras:
        cfg_g = carregar_config_ia_e_google()
        email_robo = str(cfg_g.get("weblocacao_email", "rosario.kenneth3387@emailhub.kr")).strip() or "rosario.kenneth3387@emailhub.kr"
        senha_robo = str(cfg_g.get("weblocacao_senha", "UsuárioAI1!04")).strip() or "UsuárioAI1!04"

        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        c_tp1, c_tp2 = st.columns([2.5, 1.5])
        with c_tp1:
            st.markdown("#### Catálogo de Tipos de Pagamento do Web Locação")
            st.caption(f"Atualmente há **{len(lista_categorias) - 1}** tipos de pagamento ativos sincronizados com o Web Locação.")
        with c_tp2:
            if st.button("Sincronizar Tipos com Web Locação", use_container_width=True, key="btn_cfg_sync_tipos"):
                box_sync = st.empty()
                try:
                    novos_t, total_wl = sincronizar_tipos_weblocacao(email_robo, senha_robo, box_sync)
                    if novos_t:
                        box_sync.success(f"{len(novos_t)} novo(s) tipo(s) adicionado(s): {', '.join(novos_t)}")
                    else:
                        box_sync.success(f"Catálogo sincronizado ({total_wl} tipos atualizados).")
                    time.sleep(1.0)
                    st.rerun()
                except Exception as e:
                    box_sync.error(f"Erro ao sincronizar tipos: {e}")
        st.markdown("</div>", unsafe_allow_html=True)

        # Formulário rápido de criação + Tabela completa de edição/exclusão
        cats_validas_regra = [c for c in lista_categorias if c != "Ignorar / Não Lançar"]
        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown("#### Cadastrar Nova Regra Automática (De-Para)")
        c_nr1, c_nr2, c_nr3, c_nr4 = st.columns([1.4, 1.4, 1.6, 1.0])
        with c_nr1:
            nova_palavra = st.text_input("Palavra no Extrato (ex: CESAN)", key="cfg_nova_palavra")
        with c_nr2:
            novo_nome_sis = st.text_input("Nome a lançar (ex: agua atelier)", key="cfg_novo_nome")
        with c_nr3:
            nova_cat_regra = st.selectbox("Tipo de Pagamento", options=cats_validas_regra, key="cfg_nova_cat")
        with c_nr4:
            st.write("")
            if st.button("Adicionar Regra", type="primary", use_container_width=True, key="btn_cfg_criar_regra"):
                if nova_palavra.strip() and novo_nome_sis.strip():
                    salvar_regra_customizada(nova_palavra, novo_nome_sis, nova_cat_regra)
                    st.session_state.pop("df_master", None)
                    limpar_bases_editores()
                    st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
                    st.success(f"Regra '{nova_palavra.strip().upper()}' adicionada.")
                    st.rerun()
                else:
                    st.warning("Preencha a Palavra e o Nome.")
        st.markdown("</div>", unsafe_allow_html=True)

        st.session_state["exibir_gerenciador_regras"] = True
        renderizar_painel_gerenciador_regras(lista_categorias, permitir_fechar=False)

    with aba_ia_google:
        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown("#### Configurações do Google Gemini IA & Link Permanente via Google")
        st.caption("Estas chaves e URLs são exclusivas da administração e nunca aparecem para os demais sócios.")
        renderizar_painel_config_google_e_gemini(contexto_key="menu_config_central")
        st.markdown("</div>", unsafe_allow_html=True)

    with aba_robo_hist:
        # 1. Editor Manual das Datas e Status dos Cartões dos 3 Bancos (Bradesco, Stone, Nubank)
        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown("#### Ajuste Manual de Datas e Status dos Bancos (Bradesco, Stone e Nubank)")
        st.caption(
            "Corrija manualmente a **Data do Último Lançamento**, o **Período do OFX** ou o **Status** exibido nos 3 cartões superiores "
            "(ideal para ajustar quando o extrato do banco exporta agendamentos ou lançamentos futuros)."
        )
        ctrl_bancos = carregar_controle_bancos()
        cols_ed_b = st.columns(3)
        novos_dados_bancos = {}

        for idx_b, nome_b in enumerate(BANCOS_PRINCIPAIS):
            info_b = ctrl_bancos.get(nome_b, {})
            iso_salva = info_b.get("ultima_data_iso", "")
            dt_padrao_b = date.today()
            if iso_salva:
                try:
                    dt_padrao_b = datetime.strptime(iso_salva, "%Y-%m-%d").date()
                except Exception:
                    dt_padrao_b = date.today()

            with cols_ed_b[idx_b]:
                st.markdown(f"**{nome_b}**")
                dt_nova_b = st.date_input(
                    f"Última data conciliada ({nome_b}):",
                    value=dt_padrao_b,
                    format="DD/MM/YYYY",
                    key=f"cfg_dt_banco_{nome_b}"
                )
                per_novo_b = st.text_input(
                    f"Período exibido ({nome_b}):",
                    value=info_b.get("periodo_ofx", f"Até {dt_padrao_b.strftime('%d/%m/%Y')}"),
                    key=f"cfg_per_banco_{nome_b}"
                )
                st_novo_b = st.text_input(
                    f"Status ({nome_b}):",
                    value=info_b.get("status_conciliacao", "Extrato OFX Carregado"),
                    key=f"cfg_st_banco_{nome_b}"
                )
                novos_dados_bancos[nome_b] = {
                    "ultima_data_iso": dt_nova_b.strftime("%Y-%m-%d"),
                    "ultima_data_br": dt_nova_b.strftime("%d/%m/%Y"),
                    "periodo_ofx": per_novo_b.strip(),
                    "conta": info_b.get("conta", ""),
                    "nome_arquivo": info_b.get("nome_arquivo", ""),
                    "status_conciliacao": st_novo_b.strip(),
                    "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M")
                }

        if st.button("Salvar Datas e Status dos Bancos", type="primary", use_container_width=True, key="btn_cfg_salvar_datas_bancos"):
            for nb, db_novo in novos_dados_bancos.items():
                ctrl_bancos[nb] = db_novo
            salvar_controle_bancos(ctrl_bancos)
            try:
                from cloud_sync import sincronizar_sistema_com_github
                sincronizar_sistema_com_github(mensagem_commit="Ajuste manual de datas dos bancos pelo Administrador")
            except Exception:
                pass
            st.success("Datas e status dos bancos atualizados e salvos na nuvem com sucesso!")
            time.sleep(0.6)
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

        cfg_g = carregar_config_ia_e_google()
        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown("#### Credenciais do Robô Web Locação")
        c_rb1, c_rb2, c_rb3 = st.columns([1.6, 1.4, 1.2])
        with c_rb1:
            em_w = st.text_input("E-mail / Login do Agente no Web Locação:", value=cfg_g.get("weblocacao_email", "rosario.kenneth3387@emailhub.kr"), key="cfg_wl_email")
        with c_rb2:
            sh_w = st.text_input("Senha do Web Locação:", value=cfg_g.get("weblocacao_senha", "UsuárioAI1!04"), type="password", key="cfg_wl_senha")
        with c_rb3:
            st.write("")
            obs_w = st.checkbox("Incluir FITID nas Observações", value=bool(cfg_g.get("weblocacao_incluir_obs", False)), key="cfg_wl_obs")
        if st.button("Salvar Credenciais do Web Locação", type="primary", key="btn_cfg_save_wl"):
            salvar_config_ia_e_google({
                "weblocacao_email": em_w.strip(),
                "weblocacao_senha": sh_w.strip(),
                "weblocacao_incluir_obs": obs_w
            })
            st.success("Credenciais do Web Locação salvas.")
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        st.markdown("#### Importação de Planilhas & Manutenção da Base Histórica")
        planilha_antiga = st.file_uploader("Importar planilha Contas a Pagar (.xlsx) para a Memória Permanente da IA e Anti-Duplicidade", type=["xlsx"], key="cfg_up_xlsx")
        if planilha_antiga is not None:
            id_planilha = f"{planilha_antiga.name}_{planilha_antiga.size}"
            if st.session_state.get("planilha_carregada_id") != id_planilha:
                try:
                    df_antigo = pd.read_excel(planilha_antiga)
                    if "DataPagamento" in df_antigo.columns and "Valor" in df_antigo.columns:
                        novas_ch = []
                        for _, r_ant in df_antigo.iterrows():
                            if pd.notna(r_ant["DataPagamento"]) and pd.notna(r_ant["Valor"]):
                                d_fmt = pd.to_datetime(r_ant["DataPagamento"]).strftime("%d/%m/%Y")
                                novas_ch.append(f"{d_fmt}_{float(r_ant['Valor']):.2f}")
                        salvar_no_historico_batch([], novas_ch)
                        qtd_aprendida = aprender_regras_da_planilha(df_antigo)
                        qtd_mem_ia = registrar_planilha_na_memoria_historica(df_antigo, nome_arquivo=planilha_antiga.name)
                        st.session_state["planilha_carregada_id"] = id_planilha
                        st.session_state.pop("df_master", None)
                        st.success(f"Planilha importada ({qtd_aprendida} novos padrões e {qtd_mem_ia} lançamentos salvos na memória da IA).")
                except Exception as e:
                    st.error(f"Erro ao processar planilha: {e}")

        hist_atual = carregar_historico()
        mem_ia_sb = carregar_memoria_historica_ia()
        qtd_mem_ia_total = len(mem_ia_sb.get("transacoes", {}))
        st.caption(
            f"**{len(hist_atual['fitids'])}** identificadores anti-duplicidade registrados · "
            f"**{qtd_mem_ia_total}** lançamentos salvos na Memória Permanente da IA."
        )
        c_m1, c_m2 = st.columns(2)
        with c_m1:
            if st.button("Limpar Histórico Anti-Duplicidade Local", use_container_width=True, key="btn_cfg_limpar_hist"):
                if os.path.exists(ARQUIVO_HISTORICO):
                    os.remove(ARQUIVO_HISTORICO)
                st.session_state.pop("planilha_carregada_id", None)
                st.session_state.pop("df_master", None)
                st.success("Histórico anti-duplicidade reiniciado.")
                st.rerun()
        with c_m2:
            if st.button("Limpar Datas dos Cartões de Bancos (OFX)", use_container_width=True, key="btn_cfg_limpar_bancos"):
                if os.path.exists(ARQUIVO_CONTROLE_BANCOS):
                    os.remove(ARQUIVO_CONTROLE_BANCOS)
                st.success("Controle de datas dos bancos reiniciado.")
                st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)


def renderizar_painel_gerenciador_regras(lista_categorias, permitir_fechar=True):
    """Renderiza uma tabela interativa completa para ver, editar, apagar e adicionar Regras Automáticas."""
    if permitir_fechar and not st.session_state.get("exibir_gerenciador_regras", False):
        return

    regras_dict = carregar_regras_customizadas()
    cats_validas = [c for c in lista_categorias if c != "Ignorar / Não Lançar"]

    st.markdown('<div class="action-box">', unsafe_allow_html=True)
    if permitir_fechar:
        c_tit, c_fechar = st.columns([3.5, 1.0])
        with c_tit:
            st.markdown("#### Gerenciador de Regras Automáticas (De-Para)")
            st.caption(
                "Edite com duplo clique qualquer palavra, nome ou tipo de pagamento. "
                "Para remover regras, marque a coluna `Excluir?` e clique em **Salvar Alterações nas Regras**."
            )
        with c_fechar:
            if st.button("Fechar Painel", use_container_width=True, key="btn_fechar_ger_regras"):
                st.session_state["exibir_gerenciador_regras"] = False
                st.rerun()
    else:
        st.markdown("#### Tabela Completa de Regras Automáticas (Editar / Excluir)")
        st.caption(
            "Edite com duplo clique qualquer palavra, nome ou tipo de pagamento. "
            "Para remover regras, marque a coluna `Excluir?` e clique em **Salvar Alterações nas Regras**."
        )

    linhas_regras = []
    for k_reg, val_reg in reversed(list(regras_dict.items())):
        n_reg = str(val_reg[0]).strip() if len(val_reg) > 0 else ""
        c_reg = normalizar_categoria_valida(val_reg[1], cats_validas) if len(val_reg) > 1 else cats_validas[0]
        linhas_regras.append({
            "Excluir?": False,
            "Palavra no Extrato": str(k_reg).strip(),
            "Nome a Lançar": n_reg,
            "Tipo de Pagamento": c_reg
        })

    df_regras = pd.DataFrame(
        linhas_regras,
        columns=["Excluir?", "Palavra no Extrato", "Nome a Lançar", "Tipo de Pagamento"]
    )

    altura_ed_regras = int(max(240, min(650, (len(df_regras) + 2) * 36 + 20)))
    df_editado = st.data_editor(
        df_regras,
        column_config={
            "Excluir?": st.column_config.CheckboxColumn("Excluir?", default=False, width="small"),
            "Palavra no Extrato": st.column_config.TextColumn("Palavra no Extrato (ex: CESAN)", required=True),
            "Nome a Lançar": st.column_config.TextColumn("Nome a Lançar no Sistema", required=True),
            "Tipo de Pagamento": st.column_config.SelectboxColumn("Tipo de Pagamento", options=cats_validas, required=True)
        },
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        height=altura_ed_regras,
        key="editor_tabela_regras_custom"
    )

    c_btn_salvar, c_dica = st.columns([1.8, 2.5])
    with c_btn_salvar:
        if st.button("Salvar Alterações nas Regras", type="primary", use_container_width=True, key="btn_salvar_tabela_regras"):
            palavras_antigas = set(regras_dict.keys())
            novas_regras_ordem_normal = []
            palavras_afetadas = list(palavras_antigas)

            for _, r_ed in df_editado.iterrows():
                if bool(r_ed.get("Excluir?", False)):
                    continue
                pal = str(r_ed.get("Palavra no Extrato", "") or "").strip().upper()
                nom = str(r_ed.get("Nome a Lançar", "") or "").strip()
                cat = str(r_ed.get("Tipo de Pagamento", "") or "").strip()
                if pal and nom and pal != "NONE" and nom != "NONE":
                    novas_regras_ordem_normal.append((pal, [nom, normalizar_categoria_valida(cat, cats_validas)]))
                    palavras_afetadas.append(pal)

            novo_dict_final = {}
            for p_k, p_v in reversed(novas_regras_ordem_normal):
                novo_dict_final[p_k] = p_v

            salvar_todas_regras_customizadas(novo_dict_final)
            limpar_cache_fitid_por_palavras(palavras_afetadas)
            st.session_state.pop("df_master", None)
            limpar_bases_editores()
            st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
            st.success(f"Regras atualizadas com sucesso ({len(novo_dict_final)} regras ativas).")
            st.rerun()
    with c_dica:
        st.caption("Você também pode adicionar uma nova regra clicando na última linha em branco (`+`) da tabela acima.")
    st.markdown("</div>", unsafe_allow_html=True)


def renderizar_painel_subdivisao_lancamento(lista_categorias, banco_chave_atual="OFX", nome_arquivo_ofx=""):
    """
    Painel editorial 'Subdividir / Ratear Lançamento' na aba 01 · Conciliação Bancária (OFX).
    Permite dividir qualquer lançamento pendente em 2+ fatias (com aritmética exata em centavos,
    rateio percentual sobre qualquer fatia, edição de divisão existente e desfazer divisão).
    """
    if "df_master" not in st.session_state or st.session_state["df_master"].empty:
        return

    df_m = garantir_colunas_auxiliares_divisao(st.session_state["df_master"])
    st.session_state["df_master"] = df_m

    cats_validas = [c for c in lista_categorias if c != "Ignorar / Não Lançar"]
    grupos_validos = ["Pronto", "Sócios", "Revisão"]

    # Monta catálogo de lançamentos elegíveis (não duplicados), agrupando divisões ativas pelo Divisao_ID
    opcoes_catalogo = []
    mapa_catalogo = {}
    div_ids_vistos = set()
    qtd_divisoes_ativas = 0

    for idx_r, row_r in df_m.iterrows():
        div_id = str(row_r.get("Divisao_ID", "") or "").strip().upper()
        if div_id:
            if div_id in div_ids_vistos:
                continue
            div_ids_vistos.add(div_id)
            irmas = df_m[df_m["Divisao_ID"].astype(str).str.strip().str.upper() == div_id]
            # Pula se todas as irmãs já foram para Duplicidade
            if (irmas["Grupo"] == "Duplicidade").all():
                continue
            qtd_divisoes_ativas += 1
            pai_ch = str(irmas.iloc[0].get("Pai_Chave_V2", "") or "").strip()
            pai_val = centavos_para_valor(valor_para_centavos(irmas.iloc[0].get("Pai_Valor_Original", irmas["Valor (R$)"].sum())))
            data_p = str(irmas.iloc[0].get("Data", "")).strip()
            memo_p = str(irmas.iloc[0].get("Descrição Banco (MEMO)", "")).strip()
            rotulo = (
                f"[DIVIDIDO EM {len(irmas)} PARTES · #{div_id}] {data_p} · {formatar_reais_br(pai_val)} · "
                f"{memo_p[:45]}"
            )
            opcoes_catalogo.append(rotulo)
            mapa_catalogo[rotulo] = {
                "ja_dividido": True,
                "div_id": div_id,
                "chave_v2_pai": pai_ch,
                "data": data_p,
                "memo": memo_p,
                "valor_original": pai_val,
                "valor_original_cents": valor_para_centavos(pai_val),
                "fatias_atuais": [
                    {
                        "nome": str(rf.get("Nome no Sistema", "")).strip(),
                        "valor_cents": valor_para_centavos(rf.get("Valor (R$)", 0.0)),
                        "categoria": normalizar_categoria_valida(rf.get("Categoria", "Gastos gerais"), cats_validas),
                        "grupo": str(rf.get("Grupo", "Pronto")) if str(rf.get("Grupo", "Pronto")) in grupos_validos else "Pronto",
                    }
                    for _, rf in irmas.iterrows()
                ],
            }
        else:
            if str(row_r.get("Grupo", "")) == "Duplicidade":
                continue
            ch_v2 = obter_chave_fitid(row_r)
            val_p = centavos_para_valor(valor_para_centavos(row_r.get("Valor (R$)", 0.0)))
            if val_p <= 0:
                continue
            data_p = str(row_r.get("Data", "")).strip()
            nome_p = str(row_r.get("Nome no Sistema", "")).strip()
            memo_p = str(row_r.get("Descrição Banco (MEMO)", "")).strip()
            cat_p = normalizar_categoria_valida(row_r.get("Categoria", "Gastos gerais"), cats_validas)
            grp_p = str(row_r.get("Grupo", "Revisão"))
            if grp_p not in grupos_validos:
                grp_p = "Revisão"
            rotulo = f"{data_p} · {formatar_reais_br(val_p)} · {nome_p or memo_p[:35]} ({memo_p[:32]})"
            if rotulo in mapa_catalogo:
                rotulo = f"{rotulo} [#{idx_r}]"
            opcoes_catalogo.append(rotulo)
            mapa_catalogo[rotulo] = {
                "ja_dividido": False,
                "div_id": "",
                "chave_v2_pai": ch_v2,
                "data": data_p,
                "memo": memo_p,
                "nome_original": nome_p,
                "categoria_original": cat_p,
                "grupo_original": grp_p,
                "valor_original": val_p,
                "valor_original_cents": valor_para_centavos(val_p),
            }

    if not opcoes_catalogo:
        return

    titulo_exp = (
        f"Subdividir / Ratear Lançamento ({qtd_divisoes_ativas} divisão(ões) ativa(s) neste extrato)"
        if qtd_divisoes_ativas > 0
        else "Subdividir / Ratear Lançamento (Dividir 1 débito OFX em 2+ despesas / rateio %)"
    )

    with st.expander(titulo_exp, expanded=bool(st.session_state.get("div_expander_aberto", False))):
        st.caption(
            "Divida um lançamento bancário em 2 ou mais despesas independentes (ex.: fatura de cartão com parte carro 30%/70% + obras). "
            "A soma deve fechar **100% exatos (centavo a centavo)**."
        )

        sel_rotulo = st.selectbox(
            "Selecione o lançamento para subdividir, editar ou desfazer divisão:",
            options=opcoes_catalogo,
            key="sel_lancamento_divisao",
        )
        item_sel = mapa_catalogo[sel_rotulo]
        ch_pai_sel = item_sel["chave_v2_pai"]
        total_orig_c = item_sel["valor_original_cents"]
        total_orig_val = item_sel["valor_original"]

        # Inicializa ou troca o estado do editor quando muda o lançamento selecionado
        if st.session_state.get("div_editor_chave_ativa") != ch_pai_sel:
            st.session_state["div_editor_chave_ativa"] = ch_pai_sel
            st.session_state["div_editor_ver"] = st.session_state.get("div_editor_ver", 0) + 1
            st.session_state["div_rateio_idx_aberto"] = None
            if item_sel["ja_dividido"]:
                st.session_state["div_editor_fatias"] = [dict(f) for f in item_sel["fatias_atuais"]]
            else:
                st.session_state["div_editor_fatias"] = [
                    {
                        "nome": item_sel.get("nome_original") or "",
                        "valor_cents": total_orig_c,
                        "categoria": item_sel.get("categoria_original") or cats_validas[0],
                        "grupo": item_sel.get("grupo_original") or "Pronto",
                    }
                ]

        fatias_ed = st.session_state["div_editor_fatias"]
        ed_ver = st.session_state.get("div_editor_ver", 0)

        # Se já estiver dividido, exibe barra rápida de status + Desfazer Divisão
        if item_sel["ja_dividido"]:
            c_st_d1, c_st_d2, c_st_d3 = st.columns([2.6, 1.2, 1.4])
            with c_st_d1:
                st.info(
                    f"**Divisão ativa `#{item_sel['div_id']}`:** {item_sel['data']} · "
                    f"Original `{formatar_reais_br(total_orig_val)}` dividido em **{len(item_sel['fatias_atuais'])} partes**."
                )
            with c_st_d2:
                if st.button("Recarregar Fatias Salvas", use_container_width=True, key=f"btn_div_recarregar_{ed_ver}"):
                    st.session_state["div_editor_fatias"] = [dict(f) for f in item_sel["fatias_atuais"]]
                    st.session_state["div_editor_ver"] = ed_ver + 1
                    st.session_state["div_rateio_idx_aberto"] = None
                    st.session_state["div_expander_aberto"] = True
                    st.rerun()
            with c_st_d3:
                if st.button("Desfazer Divisão (Restaurar Original)", use_container_width=True, key=f"btn_div_desfazer_{item_sel['div_id']}"):
                    df_rest, _ = desfazer_divisao_no_df_e_persistencia(
                        st.session_state["df_master"],
                        item_sel["div_id"],
                        banco_nome=banco_chave_atual,
                        nome_arquivo=nome_arquivo_ofx,
                    )
                    st.session_state["df_master"] = df_rest
                    st.session_state["div_editor_chave_ativa"] = None
                    st.session_state["div_rateio_idx_aberto"] = None
                    st.session_state["div_expander_aberto"] = False
                    limpar_bases_editores()
                    st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
                    st.session_state["aviso_shift_lote"] = (
                        f"Divisão #{item_sel['div_id']} desfeita. Lançamento original ({formatar_reais_br(total_orig_val)}) restaurado."
                    )
                    st.rerun()

        # Renderiza lista editável de fatias e captura edições em tempo real
        indice_remover = None
        for idx_f, fat in enumerate(fatias_ed):
            val_atual_f = centavos_para_valor(fat["valor_cents"])
            pct_atual_f = (fat["valor_cents"] / total_orig_c * 100.0) if total_orig_c > 0 else 0.0
            cat_atual = normalizar_categoria_valida(fat.get("categoria", "Gastos gerais"), cats_validas)
            idx_cat_f = cats_validas.index(cat_atual) if cat_atual in cats_validas else 0
            grp_atual = fat.get("grupo", "Pronto") if fat.get("grupo") in grupos_validos else "Pronto"
            idx_grp_f = grupos_validos.index(grp_atual)

            st.markdown(f"**Fatia {idx_f + 1}** · `{pct_atual_f:.2f}%` do total")
            col_n, col_c, col_g, col_v, col_act = st.columns([1.8, 1.9, 0.95, 1.05, 1.15])
            with col_n:
                novo_nome = st.text_input(
                    "Nome no Web Locação",
                    value=fat.get("nome", ""),
                    key=f"div_nom_{ed_ver}_{idx_f}",
                    placeholder="Ex.: Retirada pessoal carro",
                    label_visibility="collapsed",
                )
            with col_c:
                nova_cat = st.selectbox(
                    "Tipo de Pagamento",
                    options=cats_validas,
                    index=idx_cat_f,
                    key=f"div_cat_{ed_ver}_{idx_f}",
                    label_visibility="collapsed",
                )
            # Se trocou para categoria do centro de custo 'Sócios', sugere automaticamente Grupo = 'Sócios'
            cat_mudou = (nova_cat != cat_atual)
            if cat_mudou and obter_centro_custo_categoria(nova_cat) == "Sócios" and grp_atual != "Sócios":
                fat["categoria"] = nova_cat
                fat["grupo"] = "Sócios"
                st.session_state["div_editor_ver"] = ed_ver + 1
                st.session_state["div_expander_aberto"] = True
                st.rerun()

            with col_g:
                novo_grp = st.selectbox(
                    "Aba",
                    options=grupos_validos,
                    index=idx_grp_f,
                    key=f"div_grp_{ed_ver}_{idx_f}",
                    label_visibility="collapsed",
                )
            with col_v:
                max_val_fatia = float(max(total_orig_val * 2, val_atual_f, 0.01) if total_orig_val > 0 else 999999.0)
                val_init_fatia = float(min(max(val_atual_f, 0.0), max_val_fatia))
                key_val_fatia = f"div_val_{ed_ver}_{idx_f}"
                if key_val_fatia in st.session_state:
                    try:
                        v_ss = float(st.session_state[key_val_fatia])
                        if v_ss > max_val_fatia or v_ss < 0.0:
                            st.session_state[key_val_fatia] = val_init_fatia
                    except (TypeError, ValueError):
                        st.session_state[key_val_fatia] = val_init_fatia
                novo_val = st.number_input(
                    "Valor (R$)",
                    min_value=0.0,
                    max_value=max_val_fatia,
                    value=val_init_fatia,
                    step=10.0,
                    format="%.2f",
                    key=key_val_fatia,
                    label_visibility="collapsed",
                )
            with col_act:
                c_b_rat, c_b_rem = st.columns([1.6, 0.7])
                with c_b_rat:
                    if st.button("Ratear %", key=f"btn_div_rat_{ed_ver}_{idx_f}", use_container_width=True, help="Divide esta fatia em 2 aplicando um percentual exato"):
                        st.session_state["div_rateio_idx_aberto"] = (
                            None if st.session_state.get("div_rateio_idx_aberto") == idx_f else idx_f
                        )
                        st.session_state["div_expander_aberto"] = True
                        st.rerun()
                with c_b_rem:
                    if len(fatias_ed) > 1:
                        if st.button("X", key=f"btn_div_rem_{ed_ver}_{idx_f}", use_container_width=True, help="Remover fatia"):
                            indice_remover = idx_f

            fat["nome"] = novo_nome.strip()
            fat["categoria"] = nova_cat
            fat["grupo"] = novo_grp
            fat["valor_cents"] = valor_para_centavos(novo_val)

            # Subpainel inline de Rateio Percentual sobre ESTA fatia (ex: R$ 2.000,00 -> 30% + 70%)
            if st.session_state.get("div_rateio_idx_aberto") == idx_f and fat["valor_cents"] >= 2:
                st.markdown('<div class="action-box" style="padding:12px 16px;margin:0.35rem 0 0.75rem 0;">', unsafe_allow_html=True)
                st.caption(
                    f"**Rateio percentual sobre a Fatia {idx_f + 1} ({formatar_reais_br(centavos_para_valor(fat['valor_cents']))}):** "
                    "Informe o percentual da nova subfatia; o restante permanece nesta fatia sem perda de centavos."
                )
                cr1, cr2, cr3, cr4, cr5 = st.columns([0.85, 1.5, 1.6, 0.9, 1.1])
                with cr1:
                    pct_sub = st.number_input(
                        "% Subfatia",
                        min_value=0.01,
                        max_value=99.99,
                        value=30.0,
                        step=5.0,
                        format="%.2f",
                        key=f"rat_pct_{ed_ver}_{idx_f}",
                    )
                sub_c, rest_c = calcular_rateio_percentual_centavos(fat["valor_cents"], pct_sub)
                with cr2:
                    nm_sub = st.text_input(
                        "Nome da subfatia",
                        value="",
                        placeholder="Ex.: Retirada pessoal carro",
                        key=f"rat_nom_{ed_ver}_{idx_f}",
                    )
                with cr3:
                    cat_sub = st.selectbox(
                        "Tipo de Pagamento",
                        options=cats_validas,
                        index=cats_validas.index("Retirada Raphael") if "Retirada Raphael" in cats_validas else 0,
                        key=f"rat_cat_{ed_ver}_{idx_f}",
                    )
                grp_sug_sub = "Sócios" if obter_centro_custo_categoria(cat_sub) == "Sócios" else "Pronto"
                with cr4:
                    grp_sub = st.selectbox(
                        "Aba",
                        options=grupos_validos,
                        index=grupos_validos.index(grp_sug_sub),
                        key=f"rat_grp_{ed_ver}_{idx_f}",
                    )
                with cr5:
                    st.caption(f"Subfatia: **{formatar_reais_br(centavos_para_valor(sub_c))}** · Resta: **{formatar_reais_br(centavos_para_valor(rest_c))}**")
                    if st.button("Aplicar Rateio %", type="primary", use_container_width=True, key=f"btn_aplica_rat_{ed_ver}_{idx_f}"):
                        if sub_c <= 0 or rest_c <= 0:
                            st.warning("Percentual inválido para este valor.")
                        else:
                            fatias_ed[idx_f]["valor_cents"] = rest_c
                            fatias_ed.insert(
                                idx_f + 1,
                                {
                                    "nome": nm_sub.strip() or cat_sub,
                                    "valor_cents": sub_c,
                                    "categoria": cat_sub,
                                    "grupo": grp_sub,
                                },
                            )
                            st.session_state["div_rateio_idx_aberto"] = None
                            st.session_state["div_editor_ver"] = ed_ver + 1
                            st.session_state["div_expander_aberto"] = True
                            st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)

        if indice_remover is not None:
            fatias_ed.pop(indice_remover)
            st.session_state["div_rateio_idx_aberto"] = None
            st.session_state["div_editor_ver"] = ed_ver + 1
            st.session_state["div_expander_aberto"] = True
            st.rerun()

        # Validação em tempo real (100% em centavos inteiros)
        ok_div, erros_div, resumo_div = validar_fatias_divisao(total_orig_val, fatias_ed, lista_categorias=lista_categorias)
        restante_c = resumo_div["restante_cents"]
        soma_c = resumo_div["soma_cents"]
        pct_aloc = resumo_div["pct_alocado"]

        st.divider()
        m_d1, m_d2, m_d3 = st.columns(3)
        m_d1.metric("Valor Original do Extrato", formatar_reais_br(total_orig_val))
        m_d2.metric("Total Alocado", formatar_reais_br(centavos_para_valor(soma_c)), f"{pct_aloc:.2f}%")
        m_d3.metric(
            "Restante a Alocar",
            formatar_reais_br(centavos_para_valor(restante_c)),
            "100% fechado" if restante_c == 0 else f"{100.0 - pct_aloc:.2f}%",
        )

        if ok_div:
            st.success("Fechamento 100% exato (R$ 0,00 restante). Pronto para confirmar a divisão!")
        else:
            for err_d in erros_div[:4]:
                st.warning(err_d)

        # Ações rápidas: Adicionar Fatia por R$ ou %, Preencher Restante, Confirmar Divisão
        ca1, ca2, ca3, ca4 = st.columns([1.2, 1.3, 1.3, 1.5])
        with ca1:
            modo_add = st.radio(
                "Modo de adição",
                options=["Por R$", "Por %"],
                horizontal=True,
                key=f"div_modo_add_{ed_ver}",
                label_visibility="collapsed",
            )
        with ca2:
            if modo_add == "Por R$":
                max_val_add = float(max(total_orig_val * 2, 0.01) if total_orig_val > 0 else 999999.0)
                sug_val_add = (
                    float(centavos_para_valor(restante_c))
                    if restante_c > 0
                    else min(100.0, float(total_orig_val) if total_orig_val > 0 else max_val_add)
                )
                val_init_add = float(min(max(sug_val_add, 0.01), max_val_add))
                key_add_val = f"div_add_val_{ed_ver}"
                if key_add_val in st.session_state:
                    try:
                        v_add_ss = float(st.session_state[key_add_val])
                        if v_add_ss > max_val_add or v_add_ss < 0.01:
                            st.session_state[key_add_val] = val_init_add
                    except (TypeError, ValueError):
                        st.session_state[key_add_val] = val_init_add
                val_add_in = st.number_input(
                    "Valor da nova fatia (R$)",
                    min_value=0.01,
                    max_value=max_val_add,
                    value=val_init_add,
                    step=10.0,
                    format="%.2f",
                    key=key_add_val,
                    label_visibility="collapsed",
                )
                novo_add_c = valor_para_centavos(val_add_in)
            else:
                pct_add_in = st.number_input(
                    "% do total original",
                    min_value=0.01,
                    max_value=100.0,
                    value=min(100.0, max(1.0, round((restante_c / total_orig_c * 100.0), 2))) if (restante_c > 0 and total_orig_c > 0) else 50.0,
                    step=5.0,
                    format="%.2f",
                    key=f"div_add_pct_{ed_ver}",
                    label_visibility="collapsed",
                )
                novo_add_c, _ = calcular_rateio_percentual_centavos(total_orig_c, pct_add_in)
        with ca3:
            if st.button("+ Adicionar Fatia", use_container_width=True, key=f"btn_div_add_{ed_ver}"):
                fatias_ed.append({
                    "nome": "",
                    "valor_cents": max(1, novo_add_c),
                    "categoria": cats_validas[0],
                    "grupo": "Pronto",
                })
                st.session_state["div_editor_ver"] = ed_ver + 1
                st.session_state["div_expander_aberto"] = True
                st.rerun()
        with ca4:
            if restante_c > 0:
                if st.button(f"Preencher Restante ({formatar_reais_br(centavos_para_valor(restante_c))})", use_container_width=True, key=f"btn_div_rest_{ed_ver}"):
                    fatias_ed.append({
                        "nome": "",
                        "valor_cents": restante_c,
                        "categoria": cats_validas[0],
                        "grupo": "Pronto",
                    })
                    st.session_state["div_editor_ver"] = ed_ver + 1
                    st.session_state["div_expander_aberto"] = True
                    st.rerun()

        if st.button(
            "Confirmar Divisão",
            type="primary",
            use_container_width=True,
            disabled=not ok_div,
            key=f"btn_confirmar_div_{ed_ver}",
        ):
            try:
                df_atualizado, novo_div_id = aplicar_divisao_no_df_e_persistencia(
                    st.session_state["df_master"],
                    ch_pai_sel,
                    fatias_ed,
                    banco_nome=banco_chave_atual,
                    nome_arquivo=nome_arquivo_ofx,
                )
                st.session_state["df_master"] = df_atualizado
                st.session_state["div_editor_chave_ativa"] = None
                st.session_state["div_rateio_idx_aberto"] = None
                st.session_state["div_expander_aberto"] = False
                limpar_bases_editores()
                st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
                st.session_state["aviso_shift_lote"] = (
                    f"Divisão #{novo_div_id} confirmada com sucesso ({len(fatias_ed)} fatias · {formatar_reais_br(total_orig_val)})."
                )
                st.rerun()
            except Exception as e_div:
                st.error(f"Não foi possível confirmar a divisão: {e_div}")


def renderizar_tela_principal(email_robo, senha_robo, incluir_obs, lista_categorias):
    """Renderiza a tela principal de controle de bancos, upload OFX, busca, abas de edição e disparo para o Web Locação."""
    container_painel_bancos = st.container()

    arquivo_ofx = st.file_uploader("Selecione ou arraste o extrato bancário (.OFX) do Atelier (Bradesco, Stone, Nubank)", type=["ofx"])

    if arquivo_ofx is not None:
        id_arquivo_puro = f"{arquivo_ofx.name}_{arquivo_ofx.size}"
        if st.session_state.get("ofx_arquivo_puro_id") != id_arquivo_puro:
            st.session_state["chaves_remotas"] = None
            st.session_state["ofx_arquivo_puro_id"] = id_arquivo_puro

        if "chaves_remotas" not in st.session_state:
            st.session_state["chaves_remotas"] = None
        if "editor_ver" not in st.session_state:
            st.session_state["editor_ver"] = 0
        if "memoria_fitid" not in st.session_state:
            st.session_state["memoria_fitid"] = carregar_rascunho_fitid()

        conteudo_ofx = decodificar_conteudo_ofx(arquivo_ofx.getvalue())
        banco_identificado = identificar_banco_ofx(conteudo_ofx, arquivo_ofx.name)
        banco_chave_atual, _ = classificar_banco_controle(conteudo_ofx, arquivo_ofx.name)
        resumo_datas_atual = extrair_resumo_datas_ofx(conteudo_ofx)

        rem_atual = st.session_state["chaves_remotas"]
        tag_rem = "none" if rem_atual is None else f"scan_{len(rem_atual)}"
        id_ofx = f"v4_{arquivo_ofx.name}_{arquivo_ofx.size}_{tag_rem}"
        if st.session_state.get("ofx_atual_id") != id_ofx or "df_master" not in st.session_state:
            st.session_state["memoria_fitid"] = carregar_rascunho_fitid()
            registrar_ofx_no_controle_bancos(
                conteudo_ofx,
                nome_arquivo=arquivo_ofx.name,
                status_acao="Extrato OFX Carregado"
            )
            df_bruto = parse_ofx(conteudo_ofx)
            df_cat = categorizar_transacoes(
                df_bruto,
                chaves_sistema_remoto=rem_atual
            )
            st.session_state["df_master"] = aplicar_memoria_fitid(df_cat)
            registrar_df_ofx_na_memoria_historica(
                st.session_state["df_master"],
                banco_nome=banco_chave_atual,
                nome_arquivo=arquivo_ofx.name
            )
            st.session_state["ofx_atual_id"] = id_ofx
            limpar_bases_editores()
            st.session_state["editor_ver"] += 1

        st.caption(
            f"**Instituição reconhecida no OFX:** `{banco_identificado}` · "
            f"**Última data no OFX:** `{resumo_datas_atual.get('ultima_data_br') or 'N/D'}` · "
            f"**Memória de Seleção Ativa:** `{len(st.session_state['memoria_fitid'])}` item(ns) preservado(s)"
        )

    with container_painel_bancos:
        renderizar_painel_controle_bancos()

    if arquivo_ofx is not None:
        col_varrer, col_reset_mem = st.columns([2.2, 1.2])
        with col_varrer:
            if st.button("Etapa 1 · Varrer Duplicidades no Web Locação (Tempo Real)", use_container_width=True):
                df_temp = st.session_state["df_master"]
                if df_temp.empty or "Data" not in df_temp.columns:
                    st.warning("Nenhum lançamento de saída (débito) encontrado neste extrato para varrer.")
                    st.stop()
                datas_extrato = pd.to_datetime(df_temp["Data"], format="%d/%m/%Y", errors="coerce").dropna()
                d_ini = datas_extrato.min().strftime("%d/%m/%Y")
                d_fim = datas_extrato.max().strftime("%d/%m/%Y")
                datas_alvo_ofx = sorted(set(datas_extrato.dt.strftime("%d/%m/%Y")))
                aviso_varredura = st.empty()
                with st.spinner(f"Verificando Web Locação de {d_ini} a {d_fim} (suas seleções atuais serão preservadas)..."):
                    try:
                        registrar_na_memoria_fitid(st.session_state["df_master"], salvar_textos=False)
                        encontrados = varrer_duplicidades_weblocacao(
                            email_robo, senha_robo, d_ini, d_fim, aviso_varredura, datas_alvo=datas_alvo_ofx
                        )
                        st.session_state["chaves_remotas"] = encontrados
                        st.session_state["diag_varredura"] = obter_ultimo_diagnostico_varredura()
                        st.session_state.pop("df_master", None)
                        aviso_varredura.success(f"Varredura concluída: {len(encontrados)} lançamentos verificados no Web Locação.")
                        st.rerun()
                    except Exception as e:
                        aviso_varredura.error(f"Falha na varredura: {e}")

        with col_reset_mem:
            if st.button("Restaurar Padrão Inicial do Extrato", use_container_width=True, help="Desfaz marcações e edições manuais feitas neste extrato e volta ao padrão automático."):
                st.session_state["memoria_fitid"] = {}
                st.session_state["ancora_shift"] = None
                if os.path.exists(ARQUIVO_RASCUNHO_FITID):
                    try:
                        os.remove(ARQUIVO_RASCUNHO_FITID)
                    except Exception:
                        pass
                st.session_state.pop("df_master", None)
                limpar_bases_editores()
                st.session_state["editor_ver"] += 1
                st.rerun()

        diag_varr = st.session_state.get("diag_varredura")
        if isinstance(diag_varr, dict):
            partes_diag = []
            enriq = diag_varr.get("enriquecimento")
            if isinstance(enriq, dict):
                partes_diag.append(
                    f"Observações lidas no Web Locação: {enriq.get('consultados', 0)} consultado(s), "
                    f"{enriq.get('com_obs', 0)} com observação, {enriq.get('falhas', 0)} falha(s)"
                )
            motivo_ex = str(diag_varr.get("motivo_excel", "") or "").strip()
            if motivo_ex:
                partes_diag.append(f"Fallback Excel: {motivo_ex}")
            if partes_diag:
                st.caption("🔎 " + " · ".join(partes_diag))

        df_master = st.session_state["df_master"]

        df_p_full = df_master[df_master["Grupo"] == "Pronto"].copy()
        df_s_full = df_master[df_master["Grupo"] == "Sócios"].copy()
        df_r_full = df_master[df_master["Grupo"] == "Revisão"].copy()
        df_d_full = df_master[df_master["Grupo"] == "Duplicidade"].copy()

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Prontos (Automáticos)", f"{len(df_p_full)} itens", f"R$ {df_p_full['Valor (R$)'].sum():,.2f}")
        m2.metric("Sócios (Amanda · Raphael · Breno)", f"{len(df_s_full)} itens", f"R$ {df_s_full['Valor (R$)'].sum():,.2f}")
        m3.metric("Equipe & Revisão", f"{len(df_r_full)} itens", f"R$ {df_r_full['Valor (R$)'].sum():,.2f}")
        m4.metric("Duplicidades / Bloqueados", f"{len(df_d_full)} itens", f"R$ {df_d_full['Valor (R$)'].sum():,.2f}")

        st.write("")
        col_g1, col_g2, _ = st.columns([1.8, 1.8, 2.4])
        with col_g1:
            if st.button("Desmarcar Tudo em Todas as Abas", use_container_width=True):
                st.session_state["df_master"]["Lançar?"] = False
                st.session_state["ancora_shift"] = None
                registrar_na_memoria_fitid(st.session_state["df_master"], salvar_textos=False)
                limpar_bases_editores()
                st.session_state["editor_ver"] += 1
                st.rerun()
        with col_g2:
            if st.button("Marcar Todos (Prontos + Sócios + Revisão)", use_container_width=True):
                mask_nao_dup = st.session_state["df_master"]["Grupo"] != "Duplicidade"
                st.session_state["df_master"].loc[mask_nao_dup, "Lançar?"] = True
                st.session_state["ancora_shift"] = None
                registrar_na_memoria_fitid(st.session_state["df_master"], st.session_state["df_master"][mask_nao_dup].index, salvar_textos=False)
                limpar_bases_editores()
                st.session_state["editor_ver"] += 1
                st.rerun()

        st.markdown('<div class="section-heading">Filtro Rápido &amp; Seleção em Sequência (Shift)</div>', unsafe_allow_html=True)
        if "campo_busca_lupa" not in st.session_state:
            st.session_state["campo_busca_lupa"] = ""
        if "modo_shift_sequencia" not in st.session_state:
            st.session_state["modo_shift_sequencia"] = True

        def limpar_busca():
            st.session_state["campo_busca_lupa"] = ""
            st.session_state["ancora_shift"] = None
            limpar_bases_editores()
            st.session_state["editor_ver"] += 1

        def ao_mudar_busca():
            st.session_state["ancora_shift"] = None
            limpar_bases_editores()
            st.session_state["editor_ver"] += 1

        col_busca, col_limpar, col_modo_busca, col_modo_shift = st.columns([2.8, 0.8, 1.4, 1.8])
        with col_busca:
            termo_busca = st.text_input(
                "Pesquisar por favorecido, palavra-chave (ex: água, tecido, aviamento), data ou valor exato (ex: 150,00):",
                key="campo_busca_lupa",
                on_change=ao_mudar_busca,
                placeholder="Digite para filtrar (ex: água, maynah, 150,00, 256,43, tecido)..."
            )
        with col_limpar:
            st.write("")
            st.button("Limpar Filtro", on_click=limpar_busca, use_container_width=True)
        with col_modo_busca:
            st.write("")
            unificar_busca = st.checkbox("Unificar busca em 1 tabela", value=True, on_change=ao_mudar_busca)
        with col_modo_shift:
            st.write("")
            modo_shift = st.checkbox(
                "Modo Shift (Clique no 1º e no Último)",
                key="modo_shift_sequencia",
                help="Quando ativo, clique na 1ª caixinha e depois na última caixinha do bloco para marcar ou desmarcar todas as linhas do intervalo de uma vez."
            )
            if not modo_shift:
                st.session_state["ancora_shift"] = None

        if st.session_state.get("aviso_shift_lote"):
            msg_toast = st.session_state.pop("aviso_shift_lote")
            try:
                st.toast(msg_toast)
            except Exception:
                pass

        df_master = st.session_state["df_master"]
        df_p_full = df_master[df_master["Grupo"] == "Pronto"].copy()
        df_s_full = df_master[df_master["Grupo"] == "Sócios"].copy()
        df_r_full = df_master[df_master["Grupo"] == "Revisão"].copy()
        df_d_full = df_master[df_master["Grupo"] == "Duplicidade"].copy()

        busca_ativa = bool(termo_busca and str(termo_busca).strip())
        df_p = filtrar_por_busca(df_p_full, termo_busca) if busca_ativa else df_p_full
        df_s = filtrar_por_busca(df_s_full, termo_busca) if busca_ativa else df_s_full
        df_r = filtrar_por_busca(df_r_full, termo_busca) if busca_ativa else df_r_full
        df_d = filtrar_por_busca(df_d_full, termo_busca) if busca_ativa else df_d_full
        df_busca_total = filtrar_por_busca(df_master, termo_busca) if busca_ativa else df_master

        if busca_ativa:
            st.info(
                f"**Filtro ativo para `{termo_busca}`:** **{len(df_busca_total)}** lançamento(s) encontrado(s) "
                f"(Prontos: **{len(df_p)}** | Sócios: **{len(df_s)}** | Equipe & Revisão: **{len(df_r)}** | Duplicidades: **{len(df_d)}**) — "
                f"Soma filtrada: **R$ {df_busca_total['Valor (R$)'].sum():,.2f}**"
            )
            if not df_busca_total.empty:
                c_f1, c_f2, c_f3, c_f4 = st.columns([1.6, 1.6, 1.8, 1.2])
                with c_f1:
                    if st.button(f"Marcar Apenas os {len(df_busca_total)} Filtrados", key="btn_m_so_filtrados", use_container_width=True):
                        st.session_state["df_master"].loc[df_busca_total.index, "Lançar?"] = True
                        registrar_na_memoria_fitid(st.session_state["df_master"], df_busca_total.index, salvar_textos=False)
                        st.session_state["ancora_shift"] = None
                        limpar_bases_editores()
                        st.session_state["editor_ver"] += 1
                        st.rerun()
                with c_f2:
                    if st.button(f"Desmarcar Apenas os {len(df_busca_total)} Filtrados", key="btn_d_so_filtrados", use_container_width=True):
                        st.session_state["df_master"].loc[df_busca_total.index, "Lançar?"] = False
                        registrar_na_memoria_fitid(st.session_state["df_master"], df_busca_total.index, salvar_textos=False)
                        st.session_state["ancora_shift"] = None
                        limpar_bases_editores()
                        st.session_state["editor_ver"] += 1
                        st.rerun()
                with c_f3:
                    cat_filtro_lote = st.selectbox(
                        "Mudar categoria dos filtrados",
                        options=["Manter categorias atuais"] + lista_categorias,
                        key="sel_cat_so_filtrados",
                        label_visibility="collapsed"
                    )
                with c_f4:
                    if st.button("Aplicar nos Filtrados", key="btn_cat_so_filtrados", use_container_width=True):
                        if cat_filtro_lote != "Manter categorias atuais":
                            st.session_state["df_master"].loc[df_busca_total.index, "Categoria"] = normalizar_categoria_valida(cat_filtro_lote, lista_categorias)
                            registrar_na_memoria_fitid(st.session_state["df_master"], df_busca_total.index, salvar_textos=True)
                            limpar_bases_editores()
                            st.session_state["editor_ver"] += 1
                            st.rerun()

        # Painel dedicado de Subdivisão / Rateio de Lançamentos OFX
        renderizar_painel_subdivisao_lancamento(
            lista_categorias,
            banco_chave_atual=banco_chave_atual,
            nome_arquivo_ofx=arquivo_ofx.name,
        )

        config_colunas = {
            "Nº": st.column_config.NumberColumn("Nº", disabled=True, width="small"),
            "Lançar?": st.column_config.CheckboxColumn("Autorizar?", default=True),
            "Data": st.column_config.TextColumn("Data", disabled=True),
            "Descrição Banco (MEMO)": st.column_config.TextColumn("Descrição no Extrato", disabled=True),
            "Nome no Sistema": st.column_config.TextColumn("Nome no Web Locação", required=True),
            "Valor (R$)": st.column_config.NumberColumn("Valor (R$)", format="R$ %.2f", disabled=True),
            "Categoria": st.column_config.SelectboxColumn("Tipo de Pagamento", options=lista_categorias, required=True),
            "Grupo": st.column_config.SelectboxColumn(
                "Mover para (Aba)",
                options=OPCOES_GRUPOS_MOVER,
                required=True,
                help="Escolha 'Pronto', 'Sócios', 'Revisão' ou 'Duplicidade' para mover este lançamento de aba imediatamente."
            ),
            "Detalhe": st.column_config.TextColumn("Status / Motivo", disabled=True),
            "FITID": st.column_config.TextColumn("ID Banco", disabled=True),
        }
        colunas_exibir = ["Lançar?", "Data", "Descrição Banco (MEMO)", "Nome no Sistema", "Valor (R$)", "Categoria", "Grupo", "Detalhe", "FITID"]

        ver = st.session_state["editor_ver"]
        sufixo_busca = re.sub(r'\W+', '_', str(termo_busca).strip()) if busca_ativa else "all"

        if busca_ativa and unificar_busca:
            st.subheader(f"Resultados Encontrados ({len(df_busca_total)} itens)")
            st.caption("Com o 'Modo Shift' ativo, clique na 1ª e na última caixinha do bloco para marcar ou desmarcar todas as linhas do intervalo.")
            renderizar_controles_intervalo(df_busca_total, f"busca_{sufixo_busca}")
            chave_ed_busca = f"ed_busca_{ver}_{sufixo_busca}"
            renderizar_editor_travado(df_busca_total, colunas_exibir, config_colunas, chave_ed_busca)
        else:
            aba_prontos, aba_socios, aba_revisao, aba_duplicados = st.tabs([
                f"Prontos ({len(df_p)})",
                f"Sócios ({len(df_s)})",
                f"Equipe & Revisão ({len(df_r)})",
                f"Duplicidades ({len(df_d)})"
            ])

            with aba_prontos:
                c_a1, c_a2 = st.columns([1, 1])
                lbl_m_p = f"Marcar {len(df_p)} Filtrados de Prontos" if busca_ativa else "Marcar Todos de Prontos"
                lbl_d_p = f"Desmarcar {len(df_p)} Filtrados de Prontos" if busca_ativa else "Desmarcar Todos de Prontos"
                if c_a1.button(lbl_m_p, key="btn_m_p", use_container_width=True):
                    st.session_state["df_master"].loc[df_p.index, "Lançar?"] = True
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_p.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                if c_a2.button(lbl_d_p, key="btn_d_p", use_container_width=True):
                    st.session_state["df_master"].loc[df_p.index, "Lançar?"] = False
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_p.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                renderizar_controles_intervalo(df_p, f"p_{sufixo_busca}")
                chave_p = f"ed_prontos_{ver}_{sufixo_busca}"
                renderizar_editor_travado(df_p, colunas_exibir, config_colunas, chave_p)

            with aba_socios:
                c_s1, c_s2 = st.columns([1, 1])
                lbl_m_s = f"Marcar {len(df_s)} Filtrados de Sócios" if busca_ativa else "Marcar Todos de Sócios"
                lbl_d_s = f"Desmarcar {len(df_s)} Filtrados de Sócios" if busca_ativa else "Desmarcar Todos de Sócios"
                if c_s1.button(lbl_m_s, key="btn_m_s", use_container_width=True):
                    st.session_state["df_master"].loc[df_s.index, "Lançar?"] = True
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_s.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                if c_s2.button(lbl_d_s, key="btn_d_s", use_container_width=True):
                    st.session_state["df_master"].loc[df_s.index, "Lançar?"] = False
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_s.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                renderizar_controles_intervalo(df_s, f"s_{sufixo_busca}")
                chave_s = f"ed_socios_{ver}_{sufixo_busca}"
                renderizar_editor_travado(df_s, colunas_exibir, config_colunas, chave_s)

            with aba_revisao:
                c_r1, c_r2, c_r3 = st.columns([1.0, 1.0, 1.3])
                lbl_m_r = f"Marcar {len(df_r)} Filtrados de Revisão" if busca_ativa else "Marcar Todos de Revisão"
                lbl_d_r = f"Desmarcar {len(df_r)} Filtrados de Revisão" if busca_ativa else "Desmarcar Todos de Revisão"
                if c_r1.button(lbl_m_r, key="btn_m_r", use_container_width=True):
                    st.session_state["df_master"].loc[df_r.index, "Lançar?"] = True
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_r.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                if c_r2.button(lbl_d_r, key="btn_d_r", use_container_width=True):
                    st.session_state["df_master"].loc[df_r.index, "Lançar?"] = False
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_r.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                if c_r3.button("Classificar Revisão com Gemini IA", key="btn_ia_revisao", use_container_width=True):
                    api_k_rev = obter_gemini_api_key()
                    if not api_k_rev:
                        st.warning("Configure sua Chave da API do Gemini na barra lateral para usar a classificação inteligente.")
                    elif df_r.empty:
                        st.info("Não há itens pendentes nesta visão para classificar.")
                    else:
                        with st.spinner("Analisando lançamentos de revisão e sugerindo os Tipos de Pagamento..."):
                            try:
                                sugestoes = sugerir_classificacao_ofx_gemini(df_r, lista_categorias, api_key=api_k_rev)
                                indices_mod = []
                                for sug in sugestoes:
                                    idx_s = sug["idx"]
                                    if idx_s in st.session_state["df_master"].index:
                                        if sug.get("nome_sugerido"):
                                            st.session_state["df_master"].at[idx_s, "Nome no Sistema"] = sug["nome_sugerido"]
                                        st.session_state["df_master"].at[idx_s, "Categoria"] = sug["categoria_sugerida"]
                                        st.session_state["df_master"].at[idx_s, "Detalhe"] = f"Sugerido pelo Gemini: {sug.get('motivo', '')}"
                                        indices_mod.append(idx_s)
                                if indices_mod:
                                    registrar_na_memoria_fitid(st.session_state["df_master"], indices_mod, salvar_textos=True)
                                    limpar_bases_editores()
                                    st.session_state["editor_ver"] += 1
                                    st.session_state["aviso_shift_lote"] = f"Gemini classificou {len(indices_mod)} lançamento(s) na aba de Revisão."
                                    st.rerun()
                                else:
                                    st.info("Nenhuma alteração de categoria foi sugerida.")
                            except Exception as e_ia:
                                st.error(f"Erro ao classificar com o Gemini: {e_ia}")
                renderizar_controles_intervalo(df_r, f"r_{sufixo_busca}")
                chave_r = f"ed_revisao_{ver}_{sufixo_busca}"
                renderizar_editor_travado(df_r, colunas_exibir, config_colunas, chave_r)

            with aba_duplicados:
                c_d1, c_d2 = st.columns([1, 1])
                lbl_m_d = f"Marcar {len(df_d)} Filtrados de Duplicados" if busca_ativa else "Marcar Todos de Duplicados"
                lbl_d_d = f"Desmarcar {len(df_d)} Filtrados de Duplicados" if busca_ativa else "Desmarcar Todos de Duplicados"
                if c_d1.button(lbl_m_d, key="btn_m_d", use_container_width=True):
                    st.session_state["df_master"].loc[df_d.index, "Lançar?"] = True
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_d.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                if c_d2.button(lbl_d_d, key="btn_d_d", use_container_width=True):
                    st.session_state["df_master"].loc[df_d.index, "Lançar?"] = False
                    registrar_na_memoria_fitid(st.session_state["df_master"], df_d.index, salvar_textos=False)
                    st.session_state["ancora_shift"] = None
                    limpar_bases_editores()
                    st.session_state["editor_ver"] += 1
                    st.rerun()
                renderizar_controles_intervalo(df_d, f"d_{sufixo_busca}")
                chave_d = f"ed_duplicados_{ver}_{sufixo_busca}"
                renderizar_editor_travado(df_d, colunas_exibir, config_colunas, chave_d)

        df_final = st.session_state["df_master"]
        df_autorizados = df_final[
            (df_final["Lançar?"] == True) &
            (df_final["Categoria"] != "Ignorar / Não Lançar") &
            (df_final["Categoria"] != "")
        ].copy()

        qtd_p = int(((df_final["Grupo"] == "Pronto") & (df_final["Lançar?"] == True)).sum())
        qtd_s = int(((df_final["Grupo"] == "Sócios") & (df_final["Lançar?"] == True)).sum())
        qtd_r = int(((df_final["Grupo"] == "Revisão") & (df_final["Lançar?"] == True)).sum())
        qtd_d = int(((df_final["Grupo"] == "Duplicidade") & (df_final["Lançar?"] == True)).sum())

        st.markdown('<div class="action-box">', unsafe_allow_html=True)
        c_info, c_botao = st.columns([2.2, 1.2])
        div_ids_prontos = []
        if "Divisao_ID" in df_autorizados.columns:
            div_ids_prontos = [
                str(x).strip()
                for x in df_autorizados["Divisao_ID"].dropna().unique().tolist()
                if str(x).strip()
            ]
        ok_integridade_div, erros_integridade_div = validar_integridade_divisoes_para_envio(df_final, df_autorizados)

        with c_info:
            st.markdown("#### Resumo dos Lançamentos Autorizados para Envio")
            total_itens = len(df_autorizados)
            total_reais = df_autorizados["Valor (R$)"].sum() if not df_autorizados.empty else 0.0
            st.write(f"**Total autorizado:** `{total_itens}` despesas unitárias (`R$ {total_reais:,.2f}`)")
            st.caption(f"Prontos: {qtd_p} · Sócios: {qtd_s} · Equipe/Revisão: {qtd_r} · Duplicidades: {qtd_d}")
            if div_ids_prontos:
                st.caption(f"Inclui **{len(div_ids_prontos)} lançamento(s) subdividido(s)** (`{', '.join('#' + d for d in div_ids_prontos)}`) com tag rastreável nas Observações.")
            if not ok_integridade_div:
                for e_int in erros_integridade_div:
                    st.error(e_int)
            if 0 < total_itens <= 10:
                st.caption("Itens selecionados para envio imediato:")
                for _, r_sel in df_autorizados.iterrows():
                    st.write(f"• `{r_sel['Data']}` | **{r_sel['Nome no Sistema']}** → *{r_sel['Categoria']}* (**R$ {r_sel['Valor (R$)']:.2f}**)")
        with c_botao:
            st.write("")
            if usuario_tem_permissao("acao_lancar_weblocacao"):
                disparar = st.button(
                    "Etapa 2 · Lançar no Web Locação",
                    type="primary",
                    use_container_width=True,
                    disabled=not ok_integridade_div,
                )
            else:
                disparar = False
                st.info("Seu perfil está em modo de consulta/revisão. O disparo para o Web Locação é restrito pelo Administrador Máximo.")
        st.markdown('</div>', unsafe_allow_html=True)

        if disparar:
            if df_autorizados.empty:
                st.warning("Nenhum lançamento está marcado na coluna 'Autorizar?'. Marque os itens que deseja enviar.")
            elif not ok_integridade_div:
                for e_int in erros_integridade_div:
                    st.error(e_int)
            else:
                barra = st.progress(0)
                status_box = st.empty()
                indices_subiram = []
                try:
                    ok, falhas = lancar_no_weblocacao(
                        df_autorizados,
                        email_robo,
                        senha_robo,
                        barra,
                        status_box,
                        preencher_obs=incluir_obs,
                        indices_sucesso_out=indices_subiram,
                    )
                except Exception as e_lanc:
                    ok, falhas = 0, []
                    status_box.error(f"Falha ao conectar/lançar no Web Locação: {e_lanc}")
                else:
                    if ok > 0:
                        idx_mover = indices_subiram if indices_subiram else list(df_autorizados.index)
                        df_lancados_ok = st.session_state["df_master"].loc[idx_mover]
                        atualizar_controle_apos_lancamento(banco_chave_atual, df_lancados_ok)
                        st.session_state["df_master"].loc[idx_mover, "Lançar?"] = False
                        st.session_state["df_master"].loc[idx_mover, "Grupo"] = "Duplicidade"
                        st.session_state["df_master"].loc[idx_mover, "Detalhe"] = "Já lançado no Web Locação nesta sessão"
                        registrar_na_memoria_fitid(st.session_state["df_master"], idx_mover, salvar_textos=True)
                        limpar_bases_editores()
                        st.session_state["editor_ver"] = st.session_state.get("editor_ver", 0) + 1
                        try:
                            from cloud_sync import sincronizar_sistema_com_github
                            sincronizar_sistema_com_github(mensagem_commit=f"Auto-sync apos lancar {ok} despesa(s) no Web Locacao")
                            status_box.success(f"Envio concluído: {ok} lançamentos cadastrados no Web Locação e sincronizados automaticamente com a nuvem.")
                        except Exception:
                            status_box.success(f"Envio concluído: {ok} lançamentos cadastrados no Web Locação.")
                    else:
                        status_box.success(f"Envio concluído: {ok} lançamentos cadastrados no Web Locação.")
                    if falhas:
                        st.error("Lançamentos com pendência (permanecem marcados para nova tentativa):")
                        for falha in falhas:
                            st.write(f"- {falha}")
                    elif ok > 0:
                        time.sleep(1.0)
                        st.rerun()
