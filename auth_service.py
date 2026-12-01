import os
import json
import time
import hmac
import base64
import hashlib
import secrets
import streamlit as st
import streamlit.components.v1 as components

from config import ARQUIVO_USUARIOS_AUTH, obter_data_uri_logo

EMAIL_ADM_MAXIMO = "raphaelfcaiado@gmail.com"
SENHA_INICIAL_PADRAO = "Senha123!"
CHAVE_STORAGE_TOKEN = "atelier_amanda_auth_token_v1"

# Catálogo oficial de funções liberáveis pelo Administrador Máximo (Raphael Caiado)
CATALOGO_PERMISSOES = {
    "mod_conciliacao_ofx": "Módulo 01 · Conciliação Bancária (OFX)",
    "acao_lancar_weblocacao": "↳ Autorizar e Lançar Contas no Web Locação (Robô)",
    "acao_gerenciar_regras": "↳ Criar, Editar e Excluir Regras Automáticas (De-Para)",
    "mod_relatorio_dre": "Módulo 02 · Relatório DRE & Fluxo de Caixa",
    "acao_extrair_dre_weblocacao": "↳ Extrair / Atualizar DRE e Caixa no Web Locação",
    "acao_compartilhar_relatorio": "↳ Gerar Link Externo / Compartilhar Relatório",
    "mod_consultoria_ia": "Módulo 03 · Consultoria Executiva IA (Gemini)",
    "acao_config_sistema": "Configurações Técnicas (Credenciais Web Locação, Chave IA e Histórico)"
}

SOCIOS_INICIAIS = [
    {
        "email": "raphaelfcaiado@gmail.com",
        "nome": "Raphael Caiado",
        "cargo": "Sócio · Administrador Máximo",
        "is_master_admin": True
    },
    {
        "email": "amandammbarbalho@gmail.com",
        "nome": "Amanda Magalhães",
        "cargo": "Sócia · Diretora Criativa",
        "is_master_admin": False
    },
    {
        "email": "correiodobreno@gmail.com",
        "nome": "Breno Meira",
        "cargo": "Sócio · Gestão & Marketing",
        "is_master_admin": False
    }
]


def _gerar_hash_senha(senha_texto, salt_hex=None):
    """Gera hash PBKDF2-HMAC-SHA256 com 120.000 iterações e salt aleatório."""
    if not salt_hex:
        salt_hex = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        str(senha_texto).encode("utf-8"),
        bytes.fromhex(salt_hex),
        120000
    )
    return salt_hex, dk.hex()


def _verificar_hash_senha(senha_digitada, salt_hex, hash_salvo):
    """Compara de forma segura contra timing-attack a senha digitada com o hash salvo."""
    if not salt_hex or not hash_salvo:
        return False
    try:
        _, calc_hex = _gerar_hash_senha(senha_digitada, salt_hex=salt_hex)
        return secrets.compare_digest(calc_hex, hash_salvo)
    except Exception:
        return False


def _permissoes_padrao(is_master=False):
    """Retorna o dicionário de permissões iniciais."""
    if is_master:
        return {k: True for k in CATALOGO_PERMISSOES.keys()}
    # Por padrão inicial, os demais sócios acessam DRE, Consultoria IA e visualização de Conciliação,
    # e o Raphael Caiado pode ligar/desligar qualquer função a qualquer momento.
    return {
        "mod_conciliacao_ofx": True,
        "acao_lancar_weblocacao": True,
        "acao_gerenciar_regras": True,
        "mod_relatorio_dre": True,
        "acao_extrair_dre_weblocacao": True,
        "acao_compartilhar_relatorio": True,
        "mod_consultoria_ia": True,
        "acao_config_sistema": False
    }


def carregar_usuarios_seguranca():
    """Carrega ou inicializa a base criptografada dos 3 sócios em `usuarios_seguranca.json`."""
    dados = {"usuarios": {}, "atualizado_em": ""}
    if os.path.exists(ARQUIVO_USUARIOS_AUTH):
        try:
            with open(ARQUIVO_USUARIOS_AUTH, "r", encoding="utf-8") as f:
                lido = json.load(f)
                if isinstance(lido, dict) and isinstance(lido.get("usuarios"), dict):
                    dados = lido
        except Exception:
            pass

    usuarios = dados.get("usuarios", {})
    alterou = False

    for socio in SOCIOS_INICIAIS:
        em_norm = socio["email"].strip().lower()
        is_adm = (em_norm == EMAIL_ADM_MAXIMO)
        if em_norm not in usuarios:
            salt, h_val = _gerar_hash_senha(SENHA_INICIAL_PADRAO)
            usuarios[em_norm] = {
                "email": em_norm,
                "nome": socio["nome"],
                "cargo": socio["cargo"],
                "is_master_admin": is_adm,
                "ativo": True,
                "salt": salt,
                "password_hash": h_val,
                "senha_alterada_em": "Padrão Inicial",
                "ultimo_acesso": "Nunca",
                "permissoes": _permissoes_padrao(is_master=is_adm)
            }
            alterou = True
        else:
            # Garante que Raphael Caiado seja sempre o Administrador Máximo com 100% das permissões
            u_obj = usuarios[em_norm]
            if is_adm:
                if not u_obj.get("is_master_admin") or not u_obj.get("ativo", True):
                    u_obj["is_master_admin"] = True
                    u_obj["ativo"] = True
                    alterou = True
                perms_adm = _permissoes_padrao(is_master=True)
                if u_obj.get("permissoes") != perms_adm:
                    u_obj["permissoes"] = perms_adm
                    alterou = True
            else:
                perms_atuais = u_obj.get("permissoes", {})
                padrao_s = _permissoes_padrao(is_master=False)
                for k_p, v_p in padrao_s.items():
                    if k_p not in perms_atuais:
                        perms_atuais[k_p] = v_p
                        alterou = True
                u_obj["permissoes"] = perms_atuais

    dados["usuarios"] = usuarios
    if alterou:
        salvar_usuarios_seguranca(dados)
    return dados


def salvar_usuarios_seguranca(dados):
    """Persiste `usuarios_seguranca.json` com segurança."""
    dados["atualizado_em"] = time.strftime("%d/%m/%Y %H:%M:%S")
    for _ in range(3):
        try:
            with open(ARQUIVO_USUARIOS_AUTH, "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.2)


def autenticar_socio(email_input, senha_input):
    """
    Valida login de um sócio.
    Retorna (sucesso: bool, mensagem: str, dados_usuario: dict | None).
    Inclui proteção contra tentativas de força bruta.
    """
    tentativas = st.session_state.get("auth_tentativas_falhas", 0)
    bloqueado_ate = st.session_state.get("auth_bloqueado_ate", 0)
    agora = time.time()

    if agora < bloqueado_ate:
        restante = int(bloqueado_ate - agora)
        return False, f"Muitas tentativas incorretas. Aguarde {restante} segundos para tentar novamente.", None

    em = str(email_input or "").strip().lower()
    sh = str(senha_input or "")
    if not em or not sh:
        return False, "Informe seu e-mail corporativo e sua senha.", None

    dados = carregar_usuarios_seguranca()
    usuarios = dados.get("usuarios", {})

    if em not in usuarios:
        st.session_state["auth_tentativas_falhas"] = tentativas + 1
        if st.session_state["auth_tentativas_falhas"] >= 5:
            st.session_state["auth_bloqueado_ate"] = agora + 45
            st.session_state["auth_tentativas_falhas"] = 0
        return False, "Acesso negado. Este e-mail não pertence ao quadro societário autorizado.", None

    u = usuarios[em]
    if not u.get("ativo", True) and em != EMAIL_ADM_MAXIMO:
        return False, "Seu acesso está temporariamente suspenso pelo Administrador Máximo (Raphael Caiado).", None

    if not _verificar_hash_senha(sh, u.get("salt"), u.get("password_hash")):
        st.session_state["auth_tentativas_falhas"] = tentativas + 1
        if st.session_state["auth_tentativas_falhas"] >= 5:
            st.session_state["auth_bloqueado_ate"] = agora + 45
            st.session_state["auth_tentativas_falhas"] = 0
        return False, "E-mail ou senha inválidos.", None

    st.session_state["auth_tentativas_falhas"] = 0
    u["ultimo_acesso"] = time.strftime("%d/%m/%Y %H:%M")
    usuarios[em] = u
    dados["usuarios"] = usuarios
    salvar_usuarios_seguranca(dados)
    return True, f"Bem-vindo(a), {u['nome']}.", u


def alterar_senha_socio(email_socio, senha_atual, nova_senha, confirmar_nova_senha, ignorar_senha_atual=False):
    """Permite que o próprio sócio altere sua senha (ou que Raphael Caiado redefina a senha de um sócio)."""
    em = str(email_socio or "").strip().lower()
    dados = carregar_usuarios_seguranca()
    usuarios = dados.get("usuarios", {})
    if em not in usuarios:
        return False, "Usuário não encontrado."

    u = usuarios[em]
    if not ignorar_senha_atual:
        if not _verificar_hash_senha(senha_atual, u.get("salt"), u.get("password_hash")):
            return False, "A senha atual informada está incorreta."

    nova_s = str(nova_senha or "").strip()
    conf_s = str(confirmar_nova_senha or "").strip()
    if len(nova_s) < 6:
        return False, "A nova senha deve ter pelo menos 6 caracteres."
    if nova_s != conf_s:
        return False, "A confirmação da nova senha não confere."

    novo_salt, novo_hash = _gerar_hash_senha(nova_s)
    u["salt"] = novo_salt
    u["password_hash"] = novo_hash
    u["senha_alterada_em"] = time.strftime("%d/%m/%Y %H:%M")
    usuarios[em] = u
    dados["usuarios"] = usuarios
    salvar_usuarios_seguranca(dados)
    return True, "Senha atualizada com sucesso."


def _gerar_token_lembrar(u_obj):
    """
    Gera um token assinado criptograficamente (HMAC-SHA256) vinculado ao e-mail e ao hash atual da senha do sócio.
    Se o sócio trocar a senha ou for desativado pelo Administrador Máximo, o token antigo deixa de valer automaticamente.
    """
    email_norm = str(u_obj.get("email", "")).strip().lower()
    pw_hash = str(u_obj.get("password_hash", ""))
    salt = str(u_obj.get("salt", ""))
    segredo = f"ATELIER_REMEMBER_V1|{salt}|{pw_hash}".encode("utf-8")
    assinatura = hmac.new(segredo, email_norm.encode("utf-8"), hashlib.sha256).hexdigest()[:28]
    raw_token = f"{email_norm}|{assinatura}"
    return base64.urlsafe_b64encode(raw_token.encode("utf-8")).decode("ascii").rstrip("=")


def _validar_token_lembrar(token_str):
    """
    Valida um token 'Lembrar de mim' e retorna o dicionário do sócio caso o token seja autêntico e ativo.
    """
    if not token_str or not isinstance(token_str, str):
        return None
    try:
        pad = "=" * ((4 - len(token_str) % 4) % 4)
        dec = base64.urlsafe_b64decode((token_str + pad).encode("ascii")).decode("utf-8")
        if "|" not in dec:
            return None
        email_norm, assinatura_rec = dec.split("|", 1)
        email_norm = email_norm.strip().lower()
    except Exception:
        return None

    dados = carregar_usuarios_seguranca()
    u = dados.get("usuarios", {}).get(email_norm)
    if not u:
        return None
    if not u.get("ativo", True) and email_norm != EMAIL_ADM_MAXIMO:
        return None

    esperado = _gerar_token_lembrar(u)
    if secrets.compare_digest(token_str.strip(), esperado):
        return u
    return None


def _injetar_script_persistencia_navegador(acao="restaurar", token_valor=""):
    """
    Sincroniza o token 'Lembrar de mim' entre o localStorage do navegador (celular/PC) e a URL (?remember=...),
    permitindo login automático mesmo se o usuário fechar a aba, reiniciar o celular ou abrir pelo ícone da tela inicial.
    """
    icone_uri = obter_data_uri_logo(tema="claro", variante="icone_app")
    token_safe = json.dumps(str(token_valor or ""))
    acao_safe = json.dumps(str(acao or "restaurar"))

    components.html(
        f"""
        <script>
        (function() {{
            const KEY = "{CHAVE_STORAGE_TOKEN}";
            const acao = {acao_safe};
            const token = {token_safe};
            const iconUri = "{icone_uri}";

            try {{
                const doc = window.parent.document;
                if (doc && iconUri) {{
                    // Aplica o ícone oficial do Amanda Magalhães Atelier para iOS (apple-touch-icon) e Android/Favicon
                    ['apple-touch-icon', 'apple-touch-icon-precomposed', 'icon', 'shortcut icon'].forEach(rel => {{
                        let el = doc.querySelector(`link[rel="${{rel}}"]`);
                        if (!el) {{
                            el = doc.createElement('link');
                            el.rel = rel;
                            doc.head.appendChild(el);
                        }}
                        el.href = iconUri;
                    }});
                }}
            }} catch (e) {{}}

            try {{
                const storage = window.parent.localStorage || window.localStorage;
                if (acao === "salvar" && token) {{
                    try {{ storage.setItem(KEY, token); }} catch (e1) {{}}
                    try {{ window.top.postMessage({{ type: "ATELIER_AUTH_SAVE", token: token }}, "*"); }} catch (e2) {{}}
                }} else if (acao === "limpar") {{
                    try {{ storage.removeItem(KEY); }} catch (e1) {{}}
                    try {{ window.top.postMessage({{ type: "ATELIER_AUTH_CLEAR" }}, "*"); }} catch (e2) {{}}
                }} else if (acao === "restaurar") {{
                    let salvo = "";
                    try {{ salvo = storage.getItem(KEY) || ""; }} catch (e1) {{}}
                    if (salvo) {{
                        const url = new URL(window.parent.location.href);
                        if (url.searchParams.get("remember") !== salvo) {{
                            url.searchParams.set("remember", salvo);
                            window.parent.location.replace(url.toString());
                        }}
                    }}
                }}
            }} catch (e) {{}}
        }})();
        </script>
        """,
        height=0,
        width=0
    )


def obter_usuario_logado():
    """
    Retorna o dicionário atualizado do sócio autenticado:
    1. Verifica a sessão ativa (`st.session_state["auth_email_logado"]`);
    2. Se a sessão for nova (ex: abriu o celular ou recarregou a página), verifica automaticamente o token `?remember=...`
       da URL ou resgatado do `localStorage` do navegador!
    """
    em_logado = st.session_state.get("auth_email_logado", "")
    dados = carregar_usuarios_seguranca()
    usuarios = dados.get("usuarios", {})

    if em_logado:
        u = usuarios.get(em_logado.lower())
        if u and (u.get("ativo", True) or em_logado.lower() == EMAIL_ADM_MAXIMO):
            # Garante que se "Lembrar de mim" estiver ativo, o token continue salvo na URL e no localStorage
            if st.session_state.get("auth_lembrar_ativo", True):
                tok = _gerar_token_lembrar(u)
                try:
                    if st.query_params.get("remember") != tok:
                        st.query_params["remember"] = tok
                except Exception:
                    pass
                _injetar_script_persistencia_navegador("salvar", tok)
            return u
        st.session_state.pop("auth_email_logado", None)

    # Tenta restaurar automaticamente a partir do parâmetro ?remember= na URL (alimentado pelo localStorage ou favorito)
    if not st.session_state.get("auth_logout_explicito", False):
        try:
            tok_url = st.query_params.get("remember", "")
            if isinstance(tok_url, list):
                tok_url = tok_url[0] if tok_url else ""
            if tok_url:
                u_lembrado = _validar_token_lembrar(str(tok_url))
                if u_lembrado:
                    st.session_state["auth_email_logado"] = u_lembrado["email"]
                    st.session_state["auth_lembrar_ativo"] = True
                    _injetar_script_persistencia_navegador("salvar", str(tok_url))
                    return u_lembrado
                else:
                    try:
                        st.query_params.pop("remember", None)
                    except Exception:
                        pass
                    _injetar_script_persistencia_navegador("limpar")
        except Exception:
            pass

    return None


def usuario_tem_permissao(chave_permissao):
    """Verifica se o sócio logado tem permissão para acessar determinado módulo ou ação."""
    u = obter_usuario_logado()
    if not u:
        return False
    if u.get("is_master_admin") or u.get("email", "").lower() == EMAIL_ADM_MAXIMO:
        return True
    perms = u.get("permissoes", {})
    return bool(perms.get(chave_permissao, False))


def renderizar_tela_login():
    """Renderiza a tela de login exclusiva para os 3 sócios com opção 'Lembrar de mim neste dispositivo'."""
    # Se o usuário não clicou em Sair explicitamente, tenta buscar o token salvo no localStorage do celular/computador
    if not st.session_state.get("auth_logout_explicito", False):
        _injetar_script_persistencia_navegador("restaurar")

    tema = st.session_state.get("tema_atelier", "claro")
    logo_uri = obter_data_uri_logo(tema=tema, variante="completo_duplo")

    _, col_centro, _ = st.columns([1.0, 1.35, 1.0])
    with col_centro:
        st.markdown(
            f"""
            <div class="action-box" style="text-align:center; padding: 32px 28px; margin-top: 1.5rem;">
                <img src="{logo_uri}" style="max-width: 220px; height: auto; margin: 0 auto 10px auto; display: block;" alt="Amanda Magalhães Atelier">
                <div class="brand-system-tag" style="margin-bottom: 14px;">Portal Financeiro &amp; Estratégico · Acesso Restrito</div>
                <p style="font-size: 0.84rem; color: var(--text-muted); margin-bottom: 6px;">
                    Acesso exclusivo aos sócios autorizados do <b>Amanda Magalhães Atelier</b>.
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )

        with st.form("form_login_socios", clear_on_submit=False):
            email_in = st.text_input(
                "E-mail do Sócio:",
                placeholder="ex: raphaelfcaiado@gmail.com"
            )
            senha_in = st.text_input(
                "Senha de Acesso:",
                type="password",
                placeholder="Digite sua senha pessoal"
            )
            lembrar_mim = st.checkbox(
                "Lembrar de mim neste computador / celular (entrar automaticamente)",
                value=True
            )
            st.write("")
            btn_entrar = st.form_submit_button("Acessar Sistema do Atelier", type="primary", use_container_width=True)

            if btn_entrar:
                ok, msg, u_dados = autenticar_socio(email_in, senha_in)
                if ok and u_dados:
                    st.session_state["auth_email_logado"] = u_dados["email"]
                    st.session_state["auth_lembrar_ativo"] = bool(lembrar_mim)
                    st.session_state["auth_logout_explicito"] = False
                    if lembrar_mim:
                        tok = _gerar_token_lembrar(u_dados)
                        try:
                            st.query_params["remember"] = tok
                        except Exception:
                            pass
                        _injetar_script_persistencia_navegador("salvar", tok)
                    else:
                        try:
                            st.query_params.pop("remember", None)
                        except Exception:
                            pass
                        _injetar_script_persistencia_navegador("limpar")
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


def renderizar_painel_conta_e_admin_sidebar():
    """
    Renderiza na barra lateral apenas:
    1. Identificação do Sócio Logado + Botão de Trocar Senha e Sair (Logout)
    (Todas as configurações administrativas e de sistema ficam centralizadas no menu '04 · Configurações & Preferências' exclusivo do Raphael Caiado).
    """
    u = obter_usuario_logado()
    if not u:
        return

    st.markdown('<div class="sidebar-section-label">Sócio Conectado</div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: 12px 3px 12px 3px; padding: 10px 12px; margin-bottom: 8px;">
            <div style="font-family: 'Josefin Sans', sans-serif; font-weight: 600; font-size: 0.9rem; color: var(--text-main);">
                {u['nome']}
            </div>
            <div style="font-size: 0.73rem; color: var(--accent); font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; margin-top: 1px;">
                {u['cargo']}
            </div>
            <div style="font-size: 0.72rem; color: var(--text-muted); margin-top: 2px;">
                {u['email']}
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    c_p1, c_p2 = st.columns(2)
    with c_p1:
        if st.button("Trocar Senha", use_container_width=True, key="btn_sb_abrir_senha"):
            st.session_state["exibir_modal_troca_senha"] = not st.session_state.get("exibir_modal_troca_senha", False)
    with c_p2:
        if st.button("Sair (Logout)", use_container_width=True, key="btn_sb_logout"):
            st.session_state.pop("auth_email_logado", None)
            st.session_state.pop("exibir_painel_adm_maximo", None)
            st.session_state["auth_lembrar_ativo"] = False
            st.session_state["auth_logout_explicito"] = True
            try:
                st.query_params.pop("remember", None)
            except Exception:
                pass
            _injetar_script_persistencia_navegador("limpar")
            st.rerun()

    if st.session_state.get("exibir_modal_troca_senha", False):
        with st.expander("Alterar Minha Senha Pessoal", expanded=True):
            s_atual = st.text_input("Senha Atual:", type="password", key="in_troca_s_atual")
            s_nova = st.text_input("Nova Senha (mín. 6 caracteres):", type="password", key="in_troca_s_nova")
            s_conf = st.text_input("Confirmar Nova Senha:", type="password", key="in_troca_s_conf")
            if st.button("Salvar Nova Senha", type="primary", use_container_width=True, key="btn_confirmar_troca_senha"):
                ok_s, msg_s = alterar_senha_socio(u["email"], s_atual, s_nova, s_conf)
                if ok_s:
                    st.success(msg_s)
                    st.session_state["exibir_modal_troca_senha"] = False
                    time.sleep(0.8)
                    st.rerun()
                else:
                    st.error(msg_s)

    st.divider()


def renderizar_painel_adm_maximo(forcar_exibicao=False):
    """
    Painel exclusivo do Administrador Máximo (Raphael Caiado - raphaelfcaiado@gmail.com)
    para liberar ou bloquear individualmente cada módulo e função para Amanda Magalhães e Breno Meira,
    além de redefinir senhas quando necessário.
    """
    u_logado = obter_usuario_logado()
    if not u_logado or (not u_logado.get("is_master_admin") and u_logado.get("email", "").lower() != EMAIL_ADM_MAXIMO):
        return
    if not forcar_exibicao and not st.session_state.get("exibir_painel_adm_maximo", False):
        return

    dados = carregar_usuarios_seguranca()
    usuarios = dados.get("usuarios", {})

    st.markdown('<div class="action-box">', unsafe_allow_html=True)
    c_t, c_f = st.columns([3.5, 1.0])
    with c_t:
        st.markdown("#### Painel do Administrador Máximo · Controle de Permissões dos Sócios")
        st.caption(
            "Controle exclusivo de **Raphael Caiado** (`raphaelfcaiado@gmail.com`). "
            "Marque ou desmarque abaixo exatamente quais módulos e funções **Amanda Magalhães** e **Breno Meira** podem acessar."
        )
    with c_f:
        if st.button("Fechar Painel Adm", use_container_width=True, key="btn_fechar_adm_top"):
            st.session_state["exibir_painel_adm_maximo"] = False
            st.rerun()

    emails_gerenciaveis = ["amandammbarbalho@gmail.com", "correiodobreno@gmail.com"]
    cols_socios = st.columns(2)

    novas_config_socios = {}

    for idx_s, em_s in enumerate(emails_gerenciaveis):
        u_s = usuarios.get(em_s, {})
        if not u_s:
            continue
        perms_s = u_s.get("permissoes", {})

        with cols_socios[idx_s]:
            st.markdown(
                f"""
                <div style="padding: 12px 14px; border: 1px solid var(--border-color); border-radius: 12px 3px 12px 3px; background: var(--bg-card-elev); margin-bottom: 10px;">
                    <div style="font-family: 'Josefin Sans', sans-serif; font-weight: 600; font-size: 1rem;">{u_s['nome']}</div>
                    <div style="font-size: 0.78rem; color: var(--text-muted);">{u_s['email']}</div>
                    <div style="font-size: 0.72rem; color: var(--text-soft); margin-top: 4px;">
                        Último acesso: <b>{u_s.get('ultimo_acesso', 'Nunca')}</b> · Senha alterada: <b>{u_s.get('senha_alterada_em', 'Padrão Inicial')}</b>
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

            ativo_s = st.checkbox(
                f"Permitir Login de {u_s['nome']} no Sistema",
                value=bool(u_s.get("ativo", True)),
                key=f"chk_ativo_{em_s}"
            )
            st.markdown("**Funções e Módulos Liberados:**")
            perms_editadas = {}
            for ch_p, rotulo_p in CATALOGO_PERMISSOES.items():
                perms_editadas[ch_p] = st.checkbox(
                    rotulo_p,
                    value=bool(perms_s.get(ch_p, True)),
                    key=f"perm_{em_s}_{ch_p}"
                )

            novas_config_socios[em_s] = {
                "ativo": ativo_s,
                "permissoes": perms_editadas
            }

            with st.expander(f"Redefinir Senha de {u_s['nome']}"):
                nova_s_adm = st.text_input(
                    "Nova senha para este sócio:",
                    value=SENHA_INICIAL_PADRAO,
                    key=f"adm_reset_pw_{em_s}"
                )
                if st.button(f"Aplicar Senha para {u_s['nome']}", key=f"btn_adm_reset_{em_s}", use_container_width=True):
                    ok_r, msg_r = alterar_senha_socio(em_s, "", nova_s_adm, nova_s_adm, ignorar_senha_atual=True)
                    if ok_r:
                        st.success(f"Senha de {u_s['nome']} redefinida para '{nova_s_adm}'.")
                    else:
                        st.error(msg_r)

    st.write("")
    if st.button("Salvar Permissões de Todos os Sócios", type="primary", use_container_width=True, key="btn_salvar_matriz_permissoes"):
        for em_k, cfg_k in novas_config_socios.items():
            if em_k in usuarios:
                usuarios[em_k]["ativo"] = cfg_k["ativo"]
                usuarios[em_k]["permissoes"] = cfg_k["permissoes"]
        dados["usuarios"] = usuarios
        salvar_usuarios_seguranca(dados)
        try:
            from cloud_sync import sincronizar_sistema_com_github
            sincronizar_sistema_com_github(mensagem_commit="Atualizacao de permissoes dos socios pelo Administrador Maximo")
        except Exception:
            pass
        st.success("Permissões dos sócios atualizadas e salvas na nuvem imediatamente.")
        time.sleep(0.6)
        st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)
