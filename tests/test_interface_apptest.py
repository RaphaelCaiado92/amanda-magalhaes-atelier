import os
from streamlit.testing.v1 import AppTest
import config

CAMINHO_MAIN = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "main.py"))


def test_tela_login_sem_excecoes():
    at = AppTest.from_file(CAMINHO_MAIN, default_timeout=20)
    at.run()
    assert not at.exception, f"Exceção na tela de login: {at.exception}"
    # Confirma que a versão aparece no rodapé
    html_markdowns = "\n".join(m.value for m in at.markdown)
    assert config.VERSAO_SISTEMA in html_markdowns


def test_navegacao_completa_adm_maximo_raphael():
    at = AppTest.from_file(CAMINHO_MAIN, default_timeout=25)
    at.session_state["auth_email_logado"] = "raphaelfcaiado@gmail.com"
    at.session_state["auth_lembrar_ativo"] = False
    at.run()
    assert not at.exception, f"Exceção na aba inicial (Conciliação) como Raphael: {at.exception}"

    # Raphael deve ver o botão de Configurações & Preferências (btn_topo_mod_3)
    chaves_botoes = [b.key for b in at.button if b.key]
    assert "btn_topo_mod_0" in chaves_botoes
    assert "btn_topo_mod_1" in chaves_botoes
    assert "btn_topo_mod_2" in chaves_botoes
    assert "btn_topo_mod_3" in chaves_botoes

    # Navega para DRE & Caixa
    at.button(key="btn_topo_mod_1").click().run()
    assert not at.exception, f"Exceção na aba DRE & Caixa: {at.exception}"

    # Navega para Consultoria Executiva IA
    at.button(key="btn_topo_mod_2").click().run()
    assert not at.exception, f"Exceção na aba Consultoria IA: {at.exception}"

    # Navega para Configurações & Preferências
    at.button(key="btn_topo_mod_3").click().run()
    assert not at.exception, f"Exceção na aba Configurações & Preferências: {at.exception}"

    # Alterna Tema Claro <-> Tema Escuro
    at.button(key="btn_top_toggle_tema").click().run()
    assert not at.exception, f"Exceção ao alternar tema: {at.exception}"


def test_visao_restrita_amanda_e_breno_sem_menu_configuracoes():
    for email_socio in ("amandammbarbalho@gmail.com", "correiodobreno@gmail.com"):
        at = AppTest.from_file(CAMINHO_MAIN, default_timeout=25)
        at.session_state["auth_email_logado"] = email_socio
        at.session_state["auth_lembrar_ativo"] = False
        at.run()
        assert not at.exception, f"Exceção no acesso de {email_socio}: {at.exception}"

        # Garante que nenhum botão de Configurações & Preferências ou Salvar na Nuvem aparece para Amanda/Breno
        chaves_botoes = [b.key for b in at.button if b.key]
        assert "btn_topo_mod_3" not in chaves_botoes, f"{email_socio} não deveria ver a aba Configurações!"
        assert "btn_top_sync_cloud" not in chaves_botoes, f"{email_socio} não deveria ver o botão Salvar na Nuvem!"
        labels_botoes = [b.label for b in at.button]
        assert "Configurações & Preferências" not in labels_botoes
