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
    renderizar_sidebar,
    renderizar_tela_principal,
    renderizar_tela_configuracoes_e_preferencias
)
from relatorios import renderizar_tela_relatorios
from gemini_service import renderizar_tela_consultor_gemini

MAPA_MODULO_PERMISSAO = {
    OPCOES_MENU_SISTEMA[0]: "mod_conciliacao_ofx",
    OPCOES_MENU_SISTEMA[1]: "mod_relatorio_dre",
    OPCOES_MENU_SISTEMA[2]: "mod_consultoria_ia",
    OPCOES_MENU_SISTEMA[3]: "acao_config_sistema"
}


def main():
    # Ícone oficial do Amanda Magalhães Atelier para a aba do navegador e para a tela inicial do celular (iPhone/Android)
    caminho_icone_app = "assets_marca/app_icon_atelier.png"
    icone_pagina = caminho_icone_app if os.path.exists(caminho_icone_app) else "atelier_icone.ico"

    st.set_page_config(
        page_title="Amanda Magalhães Atelier",
        page_icon=icone_pagina,
        layout="wide",
        initial_sidebar_state="auto"
    )

    usuario_atual = obter_usuario_logado()

    # Se não houver sócio autenticado, exibe apenas a Tela de Login Criptografada
    if not usuario_atual:
        aplicar_estilos_e_cabecalho(exibir_banner=False)
        renderizar_tela_login()
        return

    # Carrega lista atualizada de Tipos de Pagamento
    lista_categorias = carregar_tipos_pagamento()

    # Barra Lateral limpa (apenas Conta do Sócio, Tema Claro/Escuro e Navegação)
    email_robo, senha_robo, incluir_obs = renderizar_sidebar(lista_categorias)

    # Identidade Visual Oficial e Cabeçalho Editorial Responsivo
    aplicar_estilos_e_cabecalho(exibir_banner=True)

    eh_adm_max = bool(
        usuario_atual.get("is_master_admin")
        or usuario_atual.get("email", "").lower() == EMAIL_ADM_MAXIMO
    )

    # Filtra apenas os módulos liberados para o sócio logado
    # O módulo 04 · Configurações & Preferências é estritamente exclusivo do Raphael Caiado (Adm Máximo)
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

    if not em_tela_cheia and len(opcoes_liberadas) > 1:
        cols_nav = st.columns(len(opcoes_liberadas))
        for idx_m, mod_nome in enumerate(opcoes_liberadas):
            with cols_nav[idx_m]:
                if st.button(
                    mod_nome,
                    type="primary" if modulo_atual == mod_nome else "secondary",
                    use_container_width=True,
                    key=f"btn_topo_mod_{idx_m}"
                ):
                    st.session_state["modulo_navegacao"] = mod_nome
                    st.rerun()

        st.write("")

    # Tela Principal conforme seleção ativa e permissão validada
    if modulo_atual == OPCOES_MENU_SISTEMA[1]:
        renderizar_tela_relatorios(email_robo, senha_robo)
    elif modulo_atual == OPCOES_MENU_SISTEMA[2]:
        renderizar_tela_consultor_gemini()
    elif modulo_atual == OPCOES_MENU_SISTEMA[3] and eh_adm_max:
        renderizar_tela_configuracoes_e_preferencias(lista_categorias)
    else:
        renderizar_tela_principal(email_robo, senha_robo, incluir_obs, lista_categorias)


if __name__ == "__main__":
    main()
