import auth_service


def test_login_tres_socios_bloqueio_intruso_e_troca_senha(tmp_path, monkeypatch):
    # Usa arquivo isolado temporário para nunca alterar usuarios_seguranca.json real
    arq_temp = tmp_path / "usuarios_teste.json"
    monkeypatch.setattr(auth_service, "ARQUIVO_USUARIOS_AUTH", str(arq_temp))

    # Garante estado limpo de tentativas
    auth_service.st.session_state.clear()

    dados = auth_service.carregar_usuarios_seguranca()
    assert set(dados["usuarios"].keys()) == {
        "raphaelfcaiado@gmail.com",
        "amandammbarbalho@gmail.com",
        "correiodobreno@gmail.com",
    }

    # Login válido dos 3 sócios (case-insensitive para e-mail da Amanda)
    ok_r, _, u_r = auth_service.autenticar_socio("raphaelfcaiado@gmail.com", "Senha123!")
    ok_a, _, u_a = auth_service.autenticar_socio("Amandammbarbalho@gmail.com", "Senha123!")
    ok_b, _, u_b = auth_service.autenticar_socio("correiodobreno@gmail.com", "Senha123!")

    assert ok_r and u_r["is_master_admin"] is True
    assert ok_a and u_a["is_master_admin"] is False
    assert ok_b and u_b["is_master_admin"] is False

    # Bloqueio de e-mail não autorizado
    ok_intruso, msg_intruso, _ = auth_service.autenticar_socio("estranho@empresa.com", "Senha123!")
    assert ok_intruso is False
    assert "Acesso negado" in msg_intruso

    # Token 'Lembrar de mim' válido antes da troca de senha e invalidado após troca de senha
    tok_breno_antigo = auth_service._gerar_token_lembrar(u_b)
    assert auth_service._validar_token_lembrar(tok_breno_antigo) is not None

    ok_pw, _ = auth_service.alterar_senha_socio("correiodobreno@gmail.com", "Senha123!", "BrenoNova99!", "BrenoNova99!")
    assert ok_pw is True
    assert auth_service._validar_token_lembrar(tok_breno_antigo) is None

    # Senha antiga deixa de funcionar e nova passa a funcionar
    assert auth_service.autenticar_socio("correiodobreno@gmail.com", "Senha123!")[0] is False
    ok_b_novo, _, u_b_novo = auth_service.autenticar_socio("correiodobreno@gmail.com", "BrenoNova99!")
    assert ok_b_novo is True
    assert auth_service._validar_token_lembrar(auth_service._gerar_token_lembrar(u_b_novo)) is not None


def test_trava_anti_forca_bruta(tmp_path, monkeypatch):
    arq_temp = tmp_path / "usuarios_bf.json"
    monkeypatch.setattr(auth_service, "ARQUIVO_USUARIOS_AUTH", str(arq_temp))
    auth_service.st.session_state.clear()
    auth_service.carregar_usuarios_seguranca()

    for _ in range(5):
        ok, _, _ = auth_service.autenticar_socio("correiodobreno@gmail.com", "SenhaErrada!")
        assert ok is False

    # Na 6ª tentativa (mesmo com senha certa), o bloqueio temporário deve impedir
    ok_bloq, msg_bloq, _ = auth_service.autenticar_socio("correiodobreno@gmail.com", "Senha123!")
    assert ok_bloq is False
    assert "Muitas tentativas" in msg_bloq


def test_permissoes_adm_maximo_vs_outros_socios(tmp_path, monkeypatch):
    arq_temp = tmp_path / "usuarios_perm.json"
    monkeypatch.setattr(auth_service, "ARQUIVO_USUARIOS_AUTH", str(arq_temp))
    auth_service.st.session_state.clear()
    auth_service.carregar_usuarios_seguranca()

    # Loga como Amanda: não pode ter permissão acao_config_sistema por padrão
    auth_service.st.session_state["auth_email_logado"] = "amandammbarbalho@gmail.com"
    assert auth_service.usuario_tem_permissao("mod_relatorio_dre") is True
    assert auth_service.usuario_tem_permissao("acao_config_sistema") is False

    # Loga como Raphael Caiado: tem 100% de todas as permissões sempre
    auth_service.st.session_state["auth_email_logado"] = "raphaelfcaiado@gmail.com"
    for chave_p in auth_service.CATALOGO_PERMISSOES.keys():
        assert auth_service.usuario_tem_permissao(chave_p) is True
