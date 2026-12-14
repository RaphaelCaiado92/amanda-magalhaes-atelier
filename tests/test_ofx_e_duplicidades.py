from datetime import date, timedelta
import pandas as pd

import persistencia
import ofx_processor


def _gerar_ofx_sintetico(transacoes_xml, bankid="237", org="BANCO BRADESCO S.A."):
    blocos = "\n".join(transacoes_xml)
    return f"""OFXHEADER:100
DATA:OFXSGML
<OFX>
<SIGNONMSGSRSV1><SONRS><FI><ORG>{org}<FID>{bankid}</FI></SONRS></SIGNONMSGSRSV1>
<BANKMSGSRSV1><STMTTRNRS><STMTRS>
<BANKACCTFROM><BANKID>{bankid}<ACCTID>51166</BANKACCTFROM>
<BANKTRANLIST>
<DTSTART>20261101
<DTEND>20261215
{blocos}
</BANKTRANLIST>
</STMTRS></STMTTRNRS></BANKMSGSRSV1>
</OFX>"""


def test_identificacao_bancos_principais():
    assert ofx_processor.classificar_banco_controle("<BANKID>0237<ACCTID>51166")[0] == "Bradesco"
    assert ofx_processor.classificar_banco_controle("<ORG>STONE PAGAMENTOS<BANKID>197")[0] == "Stone"
    assert ofx_processor.classificar_banco_controle("<ORG>NU PAGAMENTOS S.A.<BANKID>260")[0] == "Nubank"


def test_ignora_lancamentos_futuros_no_parse_e_resumo():
    hoje = date.today()
    ontem_raw = (hoje - timedelta(days=1)).strftime("%Y%m%d")
    futuro_raw = (hoje + timedelta(days=10)).strftime("%Y%m%d")

    ofx_txt = _gerar_ofx_sintetico([
        f"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{ontem_raw}<TRNAMT>-120.50<FITID>N101AA<MEMO>EDP ESPIRITO SANTO</STMTTRN>",
        f"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{futuro_raw}<TRNAMT>-999.00<FITID>N101BB<MEMO>BOLETO AGENDADO FUTURO</STMTTRN>",
    ])

    df = ofx_processor.parse_ofx(ofx_txt, ignorar_lancamentos_futuros=True)
    assert len(df) == 1
    assert df.iloc[0]["Valor (R$)"] == 120.50

    resumo = ofx_processor.extrair_resumo_datas_ofx(ofx_txt, ignorar_lancamentos_futuros=True)
    assert resumo["ultima_data_iso"] == (hoje - timedelta(days=1)).strftime("%Y-%m-%d")
    assert resumo["lancamentos_futuros_ignorados"] == 1


def test_estorno_no_mesmo_dia_bloqueado_como_duplicidade():
    ontem_raw = (date.today() - timedelta(days=1)).strftime("%Y%m%d")
    ofx_txt = _gerar_ofx_sintetico([
        f"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{ontem_raw}<TRNAMT>-250.00<FITID>N101CC<MEMO>PIX ENVIADO DES: TESTE</STMTTRN>",
        f"<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>{ontem_raw}<TRNAMT>250.00<FITID>N101DD<MEMO>ESTORNO PIX ENVIADO</STMTTRN>",
    ])
    df = ofx_processor.parse_ofx(ofx_txt)
    assert len(df) == 1
    assert bool(df.iloc[0]["Lançar?"]) is False
    assert df.iloc[0]["Grupo"] == "Duplicidade"
    assert df.iloc[0]["Detalhe"] == "Estornado no mesmo dia"


def test_fitid_curto_bradesco_nunca_e_confiavel():
    assert persistencia.eh_fitid_unico_confiavel("N101AC") is False
    assert persistencia.eh_fitid_unico_confiavel("N10204") is False
    assert persistencia.eh_fitid_unico_confiavel("123456") is False
    assert persistencia.eh_fitid_unico_confiavel("V2|23/11/2026|60.00|N10272|PIX ENVIADO") is True
    assert persistencia.eh_fitid_unico_confiavel("6980b7ea-8c29-4646-8766-916b7cb9409b") is True


def test_casamento_1_para_1_evita_conflito_de_pessoas_e_aceita_reembolso_renomeado(monkeypatch):
    # Isola disco para não ler rascunho/histórico real
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: {"fitids": [], "chaves_data_valor": [], "registros_lancados": []})
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", lambda: {})
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", lambda: {})

    df_bruto = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "19/11/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: DANIEL DE AZEVEDO MAR 19/11",
            "Nome no Sistema": "",
            "Valor (R$)": 170.00,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N10101"
        },
        {
            "Lançar?": True,
            "Data": "19/11/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: NICOLY SILVA ALVES 19/11",
            "Nome no Sistema": "",
            "Valor (R$)": 170.00,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N10102"
        },
        {
            "Lançar?": True,
            "Data": "19/11/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: ODILAINE PEREIRA BARR 19/11",
            "Nome no Sistema": "",
            "Valor (R$)": 60.00,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N10103"
        },
        {
            "Lançar?": True,
            "Data": "19/11/2026",
            "Descrição Banco (MEMO)": "TARIFA BANCARIA TRANSF PGTO PIX",
            "Nome no Sistema": "",
            "Valor (R$)": 1.75,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N10104"
        },
    ])

    # Web Locação tem apenas 1 pagamento de R$ 170 (Daniel) e 1 reembolso de R$ 60 renomeado como 'Colchetes de Body'
    remotos = [
        {"data": "19/11/2026", "valor": 170.00, "nome": "motouber daniel"},
        {"data": "19/11/2026", "valor": 60.00, "nome": "Colchetes de Body"},
    ]

    df_res = ofx_processor.categorizar_transacoes(df_bruto.copy(), chaves_sistema_remoto=remotos)

    # Daniel R$ 170 já está no Web Locação -> Duplicidade
    assert df_res.iloc[0]["Grupo"] == "Duplicidade"
    # Nicoly R$ 170 NÃO está no Web Locação -> permanece em Revisão (não pode ser bloqueada pelo pagamento do Daniel!)
    assert df_res.iloc[1]["Grupo"] == "Revisão"
    # Odilaine R$ 60 (reembolso lançado como 'Colchetes de Body') -> casa e vai para Duplicidade!
    assert df_res.iloc[2]["Grupo"] == "Duplicidade"
    # Tarifa Pix -> sempre 'tarifa pix' / 'Tarifa Pix' em Pronto
    assert df_res.iloc[3]["Nome no Sistema"] == "tarifa pix"
    assert df_res.iloc[3]["Categoria"] == "Tarifa Pix"
    assert df_res.iloc[3]["Grupo"] == "Pronto"


def test_busca_sem_acento_e_por_valor_br():
    df = pd.DataFrame([
        {
            "Data": "23/11/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: ÁGUA CESAN",
            "Nome no Sistema": "agua cesan",
            "Valor (R$)": 156.43,
            "Categoria": "ÁGUA",
            "Grupo": "Pronto",
            "Detalhe": "OK",
            "FITID": "1"
        },
        {
            "Data": "24/11/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: MAYNAH EVELYN",
            "Nome no Sistema": "Maynah",
            "Valor (R$)": 1200.00,
            "Categoria": "Folha de pagamento",
            "Grupo": "Revisão",
            "Detalhe": "Equipe",
            "FITID": "2"
        },
    ])

    assert len(ofx_processor.filtrar_por_busca(df, "agua")) == 1
    assert len(ofx_processor.filtrar_por_busca(df, "156,43")) == 1
    assert len(ofx_processor.filtrar_por_busca(df, "1.200,00")) == 1
    assert len(ofx_processor.filtrar_por_busca(df, "maynah")) == 1


def test_cenario_a_bradesco_fitid_volatil_bloqueado_no_historico_local(monkeypatch):
    """Cenário A: Bradesco muda FITID sequencial (N10500/N10516/N10556 -> N101AA/N101BB/N101CC) e todas as 3 são bloqueadas antes da varredura."""
    hist_mock = {
        "fitids": [
            "V2|07/12/2026|200.00|N10500|PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0",
            "V2|07/12/2026|1084.69|N10516|OPERACAO CAPITAL GIRO",
            "V2|07/12/2026|160.00|N10556|PIX ENVIADO DES: AMANDA DE MEIRA MAGAL 0",
        ],
        "chaves_data_valor": [],
        "registros_lancados": [
            {
                "data": "07/12/2026",
                "valor": 200.00,
                "nome": "Retirada Raphael",
                "chave_v2": "V2|07/12/2026|200.00|N10500|PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0",
            },
            {
                "data": "07/12/2026",
                "valor": 1084.69,
                "nome": "Empréstimo Bradesco",
                "chave_v2": "V2|07/12/2026|1084.69|N10516|OPERACAO CAPITAL GIRO",
            },
            {
                "data": "07/12/2026",
                "valor": 160.00,
                "nome": "Retirada Amanda",
                "chave_v2": "V2|07/12/2026|160.00|N10556|PIX ENVIADO DES: AMANDA DE MEIRA MAGAL 0",
            },
        ],
        "divisoes_lancadas": [],
    }
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: hist_mock)
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", lambda: {})
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", lambda: {})

    df_ofx = pd.DataFrame([
        {
            "Lançar?": True, "Data": "07/12/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0",
            "Nome no Sistema": "", "Valor (R$)": 200.00, "Categoria": "", "Grupo": "", "Detalhe": "", "FITID": "N101AA",
        },
        {
            "Lançar?": True, "Data": "07/12/2026",
            "Descrição Banco (MEMO)": "OPERACAO CAPITAL GIRO CONTR 016564442 PARC 024/041",
            "Nome no Sistema": "", "Valor (R$)": 1084.69, "Categoria": "", "Grupo": "", "Detalhe": "", "FITID": "N101BB",
        },
        {
            "Lançar?": True, "Data": "07/12/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: AMANDA DE MEIRA MAGAL 0",
            "Nome no Sistema": "", "Valor (R$)": 160.00, "Categoria": "", "Grupo": "", "Detalhe": "", "FITID": "N101CC",
        },
    ])

    df_res = ofx_processor.categorizar_transacoes(df_ofx.copy(), chaves_sistema_remoto=None)
    assert (df_res["Grupo"] == "Duplicidade").all()
    assert (df_res["Lançar?"] == False).all()  # noqa: E712
    assert all("Histórico Local" in det for det in df_res["Detalhe"])


def test_cenario_b_multiplas_tarifas_pix_consumo_estrito_1_para_1(monkeypatch):
    """Cenário B: 16 tarifas de R$ 1,75 no histórico local + 18 no OFX com FITIDs novos -> exatamente 16 Duplicidade e 2 Pronto."""
    regs_16 = [
        {
            "data": "09/12/2026",
            "valor": 1.75,
            "nome": "tarifa pix",
            "chave_v2": f"V2|09/12/2026|1.75|N10A{i:02d}|TARIFA BANCARIA TRANSF PGTO PIX",
        }
        for i in range(16)
    ]
    hist_mock = {
        "fitids": [r["chave_v2"] for r in regs_16],
        "chaves_data_valor": [],
        "registros_lancados": regs_16,
        "divisoes_lancadas": [],
    }
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: hist_mock)
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", lambda: {})
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", lambda: {})

    df_18 = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "09/12/2026",
            "Descrição Banco (MEMO)": "TARIFA BANCARIA TRANSF PGTO PIX",
            "Nome no Sistema": "",
            "Valor (R$)": 1.75,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": f"N10B{i:02d}",
        }
        for i in range(18)
    ])

    # Antes da varredura
    df_pre = ofx_processor.categorizar_transacoes(df_18.copy(), chaves_sistema_remoto=None)
    assert int((df_pre["Grupo"] == "Duplicidade").sum()) == 16
    assert int((df_pre["Grupo"] == "Pronto").sum()) == 2
    assert int((df_pre["Lançar?"] == True).sum()) == 2  # noqa: E712

    # Depois da varredura com as mesmas 16 no Web Locação (não pode bloquear as 2 novas!)
    remotos_16 = [{"data": "09/12/2026", "valor": 1.75, "nome": "tarifa pix"} for _ in range(16)]
    df_pos = ofx_processor.categorizar_transacoes(df_18.copy(), chaves_sistema_remoto=remotos_16)
    assert int((df_pos["Grupo"] == "Duplicidade").sum()) == 16
    assert int((df_pos["Grupo"] == "Pronto").sum()) == 2
    assert int((df_pos["Lançar?"] == True).sum()) == 2  # noqa: E712


def test_cenario_c_uniao_conservadora_na_varredura_nao_ressuscita_historico_local(monkeypatch):
    """Cenário C: item consta no Histórico Local mas ausente na varredura remota -> permanece em Duplicidade (Lançar?=False)."""
    hist_mock = {
        "fitids": ["V2|07/12/2026|200.00|N10500|PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0"],
        "chaves_data_valor": [],
        "registros_lancados": [
            {
                "data": "07/12/2026",
                "valor": 200.00,
                "nome": "Retirada Raphael",
                "chave_v2": "V2|07/12/2026|200.00|N10500|PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0",
            }
        ],
        "divisoes_lancadas": [],
    }
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: hist_mock)
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", lambda: {})
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", lambda: {})

    df_ofx = pd.DataFrame([
        {
            "Lançar?": True, "Data": "07/12/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0",
            "Nome no Sistema": "", "Valor (R$)": 200.00, "Categoria": "", "Grupo": "", "Detalhe": "", "FITID": "N101AA",
        }
    ])

    # Varredura remota retorna lista vazia (item não localizado no Web Locação)
    df_res = ofx_processor.categorizar_transacoes(df_ofx.copy(), chaves_sistema_remoto=[])
    assert df_res.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(df_res.iloc[0]["Lançar?"]) is False
    assert "Já consta no Histórico Local" in df_res.iloc[0]["Detalhe"]


def test_cenario_d_liberacao_manual_explicita_e_bloqueio_auto_autorizacao(monkeypatch):
    """Cenário D: Grupo_Manual='Pronto' é respeitado; sem Grupo_Manual, Duplicidade força Lançar?=False e nunca auto-autoriza."""
    df_base = pd.DataFrame([
        {
            "Lançar?": False,
            "Data": "07/12/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: RAPHAEL FROZI CAIADO  0",
            "Nome no Sistema": "Retirada Raphael",
            "Valor (R$)": 200.00,
            "Categoria": "Retirada Raphael",
            "Grupo": "Duplicidade",
            "Detalhe": "Já consta no Histórico Local (não localizado na varredura do Web Locação — verifique se foi excluído lá)",
            "FITID": "N101AA",
        }
    ])
    ch = persistencia.obter_chave_fitid(df_base.iloc[0])

    # 1) Usuário libera manualmente via Grupo_Manual = "Pronto" e Lançar? = True -> respeitado!
    persistencia.st.session_state["memoria_fitid"] = {
        ch: {
            "Lançar?": True,
            "Grupo_Salvo": "Pronto",
            "Grupo_Manual": "Pronto",
            "Detalhe_Manual": "Liberado manualmente após exclusão no Web Locação",
        }
    }
    df_manual = persistencia.aplicar_memoria_fitid(df_base.copy())
    assert df_manual.iloc[0]["Grupo"] == "Pronto"
    assert bool(df_manual.iloc[0]["Lançar?"]) is True

    # 2) Sem Grupo_Manual: mesmo se salvo tiver Grupo_Salvo='Duplicidade' e Lançar?=False,
    # nunca deve promover automaticamente para Lançar?=True se o grupo mudar para Revisão/Pronto
    df_nao_dup = df_base.copy()
    df_nao_dup.loc[0, "Grupo"] = "Revisão"
    df_nao_dup.loc[0, "Lançar?"] = False
    persistencia.st.session_state["memoria_fitid"] = {
        ch: {
            "Lançar?": False,
            "Grupo_Salvo": "Duplicidade",
        }
    }
    df_conserv = persistencia.aplicar_memoria_fitid(df_nao_dup.copy())
    assert bool(df_conserv.iloc[0]["Lançar?"]) is False


def test_cenario_e_divisao_movida_reconhecida_antes_e_depois_sem_conflito_pool_local(monkeypatch):
    """Cenário E: Divisão [DIV#9D6B94] de R$ 2.349,06 (10/12/2026 Boleto Movida) é Duplicidade antes e depois da varredura."""
    hist_mock = {
        "fitids": [
            "V2|10/12/2026|1644.34|N1072C|PAGTO ELETRON  COBRANCA BOLETO MOVIDA|DIV:9D6B94:1/2",
            "V2|10/12/2026|704.72|N1072C|PAGTO ELETRON  COBRANCA BOLETO MOVIDA|DIV:9D6B94:2/2",
        ],
        "chaves_data_valor": [],
        "registros_lancados": [
            {
                "data": "10/12/2026",
                "valor": 1644.34,
                "nome": "Boleto Movida",
                "chave_v2": "V2|10/12/2026|1644.34|N1072C|PAGTO ELETRON  COBRANCA BOLETO MOVIDA|DIV:9D6B94:1/2",
                "divisao_id": "9D6B94",
            },
            {
                "data": "10/12/2026",
                "valor": 704.72,
                "nome": "Retirada pessoal carro",
                "chave_v2": "V2|10/12/2026|704.72|N1072C|PAGTO ELETRON  COBRANCA BOLETO MOVIDA|DIV:9D6B94:2/2",
                "divisao_id": "9D6B94",
            },
        ],
        "divisoes_lancadas": [
            {
                "div_id": "9D6B94",
                "assinatura_estavel": "10/12/2026|2349.06|PAGTO ELETRON  COBRANCA BOLETO MOVIDA",
                "chave_v2_pai": "V2|10/12/2026|2349.06|N1072C|PAGTO ELETRON  COBRANCA BOLETO MOVIDA",
                "fitid_pai": "N1072C",
                "data": "10/12/2026",
                "valor_original": 2349.06,
                "memo_original": "PAGTO ELETRON  COBRANCA BOLETO MOVIDA",
                "status": "completa",
                "fatias": [
                    {"parte": 1, "total_partes": 2, "nome": "Boleto Movida", "valor": 1644.34, "lancada": True},
                    {"parte": 2, "total_partes": 2, "nome": "Retirada pessoal carro", "valor": 704.72, "lancada": True},
                ],
            }
        ],
    }
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: hist_mock)
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", lambda: {})
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", lambda: {})

    # Novo OFX com FITID diferente (N109ZZ)
    df_movida = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "10/12/2026",
            "Descrição Banco (MEMO)": "PAGTO ELETRON  COBRANCA BOLETO MOVIDA",
            "Nome no Sistema": "",
            "Valor (R$)": 2349.06,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N109ZZ",
        }
    ])

    # 1) Antes da varredura -> Duplicidade via divisoes_lancadas
    res_pre = ofx_processor.categorizar_transacoes(df_movida.copy(), chaves_sistema_remoto=None)
    assert res_pre.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(res_pre.iloc[0]["Lançar?"]) is False
    assert "Dividido em 2 partes" in res_pre.iloc[0]["Detalhe"]

    # 2) Depois da varredura COM as 2 fatias tagueadas -> Camada 1 marca Duplicidade
    remotos_tag = [
        {"data": "10/12/2026", "valor": 1644.34, "nome": "Boleto Movida", "observacoes": "[DIV#9D6B94|TOT:2349.06|P1/2]"},
        {"data": "10/12/2026", "valor": 704.72, "nome": "Retirada pessoal carro", "observacoes": "[DIV#9D6B94|TOT:2349.06|P2/2]"},
    ]
    res_pos_tag = ofx_processor.categorizar_transacoes(df_movida.copy(), chaves_sistema_remoto=remotos_tag)
    assert res_pos_tag.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(res_pos_tag.iloc[0]["Lançar?"]) is False

    # 3) Depois da varredura SEM retorno remoto -> União conservadora mantém Duplicidade via divisoes_lancadas
    res_pos_vazio = ofx_processor.categorizar_transacoes(df_movida.copy(), chaves_sistema_remoto=[])
    assert res_pos_vazio.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(res_pos_vazio.iloc[0]["Lançar?"]) is False
    assert "Histórico Local" in res_pos_vazio.iloc[0]["Detalhe"]
