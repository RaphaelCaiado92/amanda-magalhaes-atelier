import os
import sys
import asyncio
import streamlit as st

if sys.platform == "win32" and hasattr(asyncio, "WindowsProactorEventLoopPolicy"):
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    except Exception:
        pass

from persistencia import carregar_tipos_pagamento
from auth_service import (
    EMAIL_ADM_MAXIMO,
    obter_usuario_logado,
    usuario_tem_permissao,
    renderizar_tela_login
)
from interface import (
    OPCOES_MENU_SISTEMA,
    aplicar_estilos_e_cabecalho,
    renderizar_rodape_versao,
    renderizar_sidebar,
    renderizar_tela_principal,
    renderizar_tela_configuracoes_e_preferencias
)
from relatorios import renderizar_tela_relatorios
from interface_fluxo_caixa import renderizar_fluxo_caixa
from gemini_service import (
    renderizar_tela_consultor_gemini,
    renderizar_botao_flutuante_voz_raphinha
)

MAPA_MODULO_PERMISSAO = {
    OPCOES_MENU_SISTEMA[0]: "mod_conciliacao_ofx",
    OPCOES_MENU_SISTEMA[1]: "mod_relatorio_dre",
    OPCOES_MENU_SISTEMA[2]: "mod_consultoria_ia",
    OPCOES_MENU_SISTEMA[3]: "acao_config_sistema",
    OPCOES_MENU_SISTEMA[4]: "mod_relatorio_dre"
}

ROTULOS_CURTOS_WINDOWS = {
    OPCOES_MENU_SISTEMA[0]: "Conciliação Bancária (OFX)",
    OPCOES_MENU_SISTEMA[1]: "Relatório DRE & Caixa",
    OPCOES_MENU_SISTEMA[2]: "Consultoria Executiva IA",
    OPCOES_MENU_SISTEMA[3]: "Configurações & Preferências",
    OPCOES_MENU_SISTEMA[4]: "Fluxo de Caixa"
}


def main():
    # Ícone oficial do Amanda Magalhães Atelier para a aba do navegador e para a tela inicial do celular (iPhone/Android)
    caminho_icone_app = "assets_marca/app_icon_atelier.png"
    icone_pagina = caminho_icone_app if os.path.exists(caminho_icone_app) else "atelier_icone.ico"

    st.set_page_config(
        page_title="Amanda Magalhães Atelier",
        page_icon=icone_pagina,
        layout="wide",
        initial_sidebar_state="collapsed"
    )

    usuario_atual = obter_usuario_logado()

    # Se não houver sócio autenticado, exibe apenas a Tela de Login Criptografada
    if not usuario_atual:
        aplicar_estilos_e_cabecalho(exibir_banner=False)
        renderizar_tela_login()
        renderizar_rodape_versao()
        return

    # Carrega lista atualizada de Tipos de Pagamento
    lista_categorias = carregar_tipos_pagamento()

    # Barra Lateral limpa (Conta do Sócio, Tema Claro/Escuro e Sincronização Nuvem)
    email_robo, senha_robo, incluir_obs = renderizar_sidebar(lista_categorias)

    # Identidade Visual Oficial e Cabeçalho Compacto
    aplicar_estilos_e_cabecalho(exibir_banner=True)

    eh_adm_max = bool(
        usuario_atual.get("is_master_admin")
        or usuario_atual.get("email", "").lower() == EMAIL_ADM_MAXIMO
    )

    # Filtra apenas os módulos liberados para o sócio logado
    opcoes_liberadas = []
    for m in OPCOES_MENU_SISTEMA:
        if m == OPCOES_MENU_SISTEMA[3]:
            if eh_adm_max:
                opcoes_liberadas.append(m)
        elif usuario_tem_permissao(MAPA_MODULO_PERMISSAO[m]):
            opcoes_liberadas.append(m)

    if not opcoes_liberadas:
        st.warning("Nenhum módulo está liberado para o seu perfil no momento. Solicite a liberação ao Administrador Máximo (Raphael Caiado).")
        return

    modulo_atual = st.session_state.get("modulo_navegacao", opcoes_liberadas[0])
    if modulo_atual not in opcoes_liberadas:
        modulo_atual = opcoes_liberadas[0]
        st.session_state["modulo_navegacao"] = modulo_atual

    em_tela_cheia = (
        modulo_atual == OPCOES_MENU_SISTEMA[1]
        and st.session_state.get("modo_tela_cheia_dre", False)
    )

    # Barra de Abas Superior no padrão de programas do Windows (100% da largura para as abas não cortarem texto)
    if not em_tela_cheia:
        tema_atual = st.session_state.get("tema_atelier", "claro")

        # Linha 1: Barra de Status Compacta no topo direito (Sócio Logado + Ambiente + Tema + Sincronizar Nuvem)
        from weblocacao_service import eh_ambiente_nuvem_headless
        eh_nuvem = eh_ambiente_nuvem_headless()
        selo_ambiente = (
            '<span style="display:inline-block;margin-left:8px;padding:1px 8px;border-radius:99px;'
            'font-size:0.68rem;font-weight:600;letter-spacing:0.06em;border:1px solid var(--border-strong);'
            'background:var(--bg-card-elev);color:var(--text-muted);">MODO NUVEM</span>'
            if eh_nuvem else
            '<span style="display:inline-block;margin-left:8px;padding:1px 8px;border-radius:99px;'
            'font-size:0.68rem;font-weight:600;letter-spacing:0.06em;border:1px solid var(--accent);'
            'background:var(--bg-card);color:var(--accent);">LOCAL · PC (WEB LOCAÇÃO ATIVO)</span>'
        )
        c_status_esq, c_status_dir1, c_status_dir2 = st.columns([3.8, 0.9, 1.0])
        with c_status_esq:
            st.markdown(
                f'<div style="font-size:0.78rem; color:var(--text-muted); padding-top:6px;">'
                f'Sócio conectado: <b>{usuario_atual["nome"]}</b> ({usuario_atual["cargo"]}){selo_ambiente}'
                f'</div>',
                unsafe_allow_html=True
            )
        with c_status_dir1:
            lbl_tema = "Modo Escuro" if tema_atual == "claro" else "Modo Claro"
            novo_t = "escuro" if tema_atual == "claro" else "claro"
            if st.button(lbl_tema, use_container_width=True, key="btn_top_toggle_tema"):
                from gemini_service import salvar_config_ia_e_google
                st.session_state["tema_atelier"] = novo_t
                salvar_config_ia_e_google({"tema_atelier": novo_t})
                st.rerun()
        with c_status_dir2:
            if eh_adm_max:
                if st.button("Salvar na Nuvem", use_container_width=True, key="btn_top_sync_cloud", help="Grava na nuvem todas as alterações feitas"):
                    with st.spinner("Sincronizando com a nuvem..."):
                        try:
                            from cloud_sync import sincronizar_sistema_com_github
                            res_s = sincronizar_sistema_com_github()
                            st.success(f"Nuvem atualizada ({res_s['commit_sha']}).")
                        except Exception as e_s:
                            st.error(f"Erro: {e_s}")

        # Linha 2: Abas de Pasta do Windows ocupando 100% da largura (sem cortar os títulos!)
        st.markdown('<div class="win-tabs-row">', unsafe_allow_html=True)
        cols_nav = st.columns(len(opcoes_liberadas))
        for idx_m, mod_nome in enumerate(opcoes_liberadas):
            rotulo_win = ROTULOS_CURTOS_WINDOWS.get(mod_nome, mod_nome)
            ativo_m = (modulo_atual == mod_nome)
            idx_real_mod = OPCOES_MENU_SISTEMA.index(mod_nome) if mod_nome in OPCOES_MENU_SISTEMA else idx_m
            with cols_nav[idx_m]:
                if st.button(
                    rotulo_win,
                    type="primary" if ativo_m else "secondary",
                    use_container_width=True,
                    key=f"btn_topo_mod_{idx_real_mod}"
                ):
                    st.session_state["modulo_navegacao"] = mod_nome
                    st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)
        st.markdown('<div class="win-tabs-divider"></div>', unsafe_allow_html=True)

    # Tela Principal conforme a aba superior selecionada
    if modulo_atual == OPCOES_MENU_SISTEMA[1]:
        renderizar_tela_relatorios(email_robo, senha_robo)
    elif modulo_atual == OPCOES_MENU_SISTEMA[2]:
        renderizar_tela_consultor_gemini(email_robo, senha_robo)
    elif modulo_atual == OPCOES_MENU_SISTEMA[3] and eh_adm_max:
        renderizar_tela_configuracoes_e_preferencias(lista_categorias)
    elif modulo_atual == OPCOES_MENU_SISTEMA[4]:
        renderizar_fluxo_caixa(email_robo=email_robo, senha_robo=senha_robo)
    else:
        renderizar_tela_principal(email_robo, senha_robo, incluir_obs, lista_categorias)

    # Ícone flutuante do chat por voz do Diretor Executivo Raphinha das Finanças acompanhando todas as abas
    if not em_tela_cheia and usuario_tem_permissao("mod_consultoria_ia"):
        renderizar_botao_flutuante_voz_raphinha(email_robo, senha_robo)

    if not em_tela_cheia:
        renderizar_rodape_versao()


if __name__ == "__main__":
    main()
