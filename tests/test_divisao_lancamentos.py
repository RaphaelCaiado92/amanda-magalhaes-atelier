import pandas as pd
import pytest

import persistencia
import ofx_processor


def _df_pai_stone_5000():
    return pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "30/11/2026",
            "Descrição Banco (MEMO)": "Cartão de crédito Stone - Fatura",
            "Nome no Sistema": "Cartão de crédito Stone",
            "Valor (R$)": 5000.00,
            "Categoria": "Cartão de Crédito",
            "Grupo": "Revisão",
            "Detalhe": "Fornecedor Desconhecido",
            "FITID": "f370729c-9750-5dcc-9f69-5282707a93cb",
        }
    ])


def test_cenario_real_5000_com_rateio_30_70_sobre_2000_e_restante_3000(tmp_path, monkeypatch):
    # Isola arquivos de persistência
    monkeypatch.setattr(persistencia, "ARQUIVO_RASCUNHO_FITID", str(tmp_path / "rasc.json"))
    monkeypatch.setattr(persistencia, "ARQUIVO_MEMORIA_IA", str(tmp_path / "mem.json"))
    monkeypatch.setattr(persistencia, "ARQUIVO_HISTORICO", str(tmp_path / "hist.json"))
    persistencia.st.session_state["memoria_fitid"] = {}

    df = _df_pai_stone_5000()
    ch_pai = persistencia.obter_chave_fitid(df.iloc[0])

    # Bloco R$ 2.000,00 -> rateio 30% / 70%
    sub_30_c, rest_70_c = persistencia.calcular_rateio_percentual_centavos(200000, 30)
    assert sub_30_c == 60000
    assert rest_70_c == 140000

    fatias = [
        {
            "nome": "Retirada pessoal carro",
            "valor_cents": sub_30_c,
            "categoria": "Retirada Raphael",
            "grupo": "Sócios",
        },
        {
            "nome": "Carro empresa",
            "valor_cents": rest_70_c,
            "categoria": "Manutenção e melhoria veicular",
            "grupo": "Pronto",
        },
        {
            "nome": "Gastos de obras",
            "valor_cents": 300000,
            "categoria": "Obras e instalações elétricas",
            "grupo": "Pronto",
        },
    ]

    df_div, div_id = persistencia.aplicar_divisao_no_df_e_persistencia(df, ch_pai, fatias, banco_nome="Stone")
    assert len(df_div) == 3
    assert sum(persistencia.valor_para_centavos(v) for v in df_div["Valor (R$)"]) == 500000
    assert list(df_div["Grupo"]) == ["Sócios", "Pronto", "Pronto"]
    assert all(df_div["Divisao_ID"] == div_id)
    assert df_div.iloc[0]["Obs_WebLocacao"] == f"[DIV#{div_id}|TOT:5000.00|P1/3]"
    assert df_div.iloc[1]["Obs_WebLocacao"] == f"[DIV#{div_id}|TOT:5000.00|P2/3]"
    assert df_div.iloc[2]["Obs_WebLocacao"] == f"[DIV#{div_id}|TOT:5000.00|P3/3]"

    # Verifica que a memória histórica tem SOMENTE as 3 fatias (soma R$ 5.000,00), sem o pai
    mem = persistencia.carregar_memoria_historica_ia()
    assert ch_pai not in mem["transacoes"]
    soma_mem_c = sum(persistencia.valor_para_centavos(t["valor"]) for t in mem["transacoes"].values())
    assert soma_mem_c == 500000


def test_arredondamento_critico_de_centavos():
    # R$ 2.742,44 com 30% / 70%
    tot_c = persistencia.valor_para_centavos(2742.44)
    p30, p70 = persistencia.calcular_rateio_percentual_centavos(tot_c, 30)
    assert p30 + p70 == tot_c
    assert p30 == 82273  # R$ 822,73
    assert p70 == 191971  # R$ 1.919,71

    # R$ 100,00 em 3 partes (33,33% + 33,33% + restante)
    tot100 = persistencia.valor_para_centavos(100.00)
    f1, resto1 = persistencia.calcular_rateio_percentual_centavos(tot100, 33.33)
    f2, f3 = persistencia.calcular_rateio_percentual_centavos(resto1, 50)
    assert f1 + f2 + f3 == 10000


def test_bloqueio_confirmacao_quando_soma_nao_fecha_100_por_cento():
    # Falta R$ 0,01
    ok1, errs1, res1 = persistencia.validar_fatias_divisao(
        100.00,
        [
            {"nome": "Parte A", "valor_cents": 5000, "categoria": "Gastos gerais", "grupo": "Pronto"},
            {"nome": "Parte B", "valor_cents": 4999, "categoria": "Gastos gerais", "grupo": "Pronto"},
        ],
    )
    assert ok1 is False
    assert res1["restante_cents"] == 1
    assert any("Faltam" in e for e in errs1)

    # Sobra R$ 0,01
    ok2, errs2, res2 = persistencia.validar_fatias_divisao(
        100.00,
        [
            {"nome": "Parte A", "valor_cents": 5000, "categoria": "Gastos gerais", "grupo": "Pronto"},
            {"nome": "Parte B", "valor_cents": 5001, "categoria": "Gastos gerais", "grupo": "Pronto"},
        ],
    )
    assert ok2 is False
    assert res2["restante_cents"] == -1
    assert any("excede" in e for e in errs2)

    # Categoria "Ignorar / Não Lançar" ou nome vazio bloqueados
    ok3, errs3, _ = persistencia.validar_fatias_divisao(
        100.00,
        [
            {"nome": "", "valor_cents": 5000, "categoria": "Ignorar / Não Lançar", "grupo": "Pronto"},
            {"nome": "Parte B", "valor_cents": 5000, "categoria": "Gastos gerais", "grupo": "Pronto"},
        ],
    )
    assert ok3 is False
    assert len(errs3) >= 2


def test_duas_fatias_de_mesmo_valor_geram_chaves_distintas():
    pai = {
        "Data": "30/11/2026",
        "Descrição Banco (MEMO)": "FATURA CARTAO",
        "Valor (R$)": 1000.00,
        "FITID": "N105EE",
    }
    fatias = [
        {"nome": "Fatia A", "valor_cents": 50000, "categoria": "Gastos gerais", "grupo": "Pronto"},
        {"nome": "Fatia B", "valor_cents": 50000, "categoria": "Retirada Raphael", "grupo": "Sócios"},
    ]
    linhas = persistencia.construir_linhas_fatias_divisao(pai, fatias)
    ch1 = persistencia.obter_chave_fitid(linhas[0])
    ch2 = persistencia.obter_chave_fitid(linhas[1])
    assert ch1 != ch2
    assert "|DIV:" in ch1 and ":1/2" in ch1
    assert "|DIV:" in ch2 and ":2/2" in ch2


def test_desfazer_divisao_restaura_pai_no_df_rascunho_e_memoria_ia(tmp_path, monkeypatch):
    monkeypatch.setattr(persistencia, "ARQUIVO_RASCUNHO_FITID", str(tmp_path / "rasc.json"))
    monkeypatch.setattr(persistencia, "ARQUIVO_MEMORIA_IA", str(tmp_path / "mem.json"))
    monkeypatch.setattr(persistencia, "ARQUIVO_HISTORICO", str(tmp_path / "hist.json"))
    persistencia.st.session_state["memoria_fitid"] = {}

    df = _df_pai_stone_5000()
    ch_pai = persistencia.obter_chave_fitid(df.iloc[0])

    fatias = [
        {"nome": "Parte 1", "valor_cents": 200000, "categoria": "Retirada Raphael", "grupo": "Sócios"},
        {"nome": "Parte 2", "valor_cents": 300000, "categoria": "Gastos gerais", "grupo": "Pronto"},
    ]
    df_div, div_id = persistencia.aplicar_divisao_no_df_e_persistencia(df, ch_pai, fatias, banco_nome="Stone")
    assert len(df_div) == 2

    df_rest, _ = persistencia.desfazer_divisao_no_df_e_persistencia(df_div, div_id, banco_nome="Stone")
    assert len(df_rest) == 1
    assert df_rest.iloc[0]["Valor (R$)"] == 5000.00
    assert df_rest.iloc[0]["Divisao_ID"] == ""

    # Rascunho não tem mais Divisao_Rascunho
    rasc = persistencia.carregar_rascunho_fitid()
    assert "Divisao_Rascunho" not in rasc.get(ch_pai, {})

    # Memória histórica tem APENAS o pai (R$ 5.000,00), sem nenhuma fatia filha
    mem = persistencia.carregar_memoria_historica_ia()
    assert ch_pai in mem["transacoes"]
    assert len(mem["transacoes"]) == 1
    assert mem["transacoes"][ch_pai]["valor"] == 5000.00


def test_antiduplicidade_camada_1_tag_observacoes_com_fitid_bradesco_alterado(monkeypatch):
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: {"fitids": [], "chaves_data_valor": [], "registros_lancados": [], "divisoes_lancadas": []})
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", dict)
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", dict)

    memo_brad = "PAGTO ELETRON COBRANCA CARTAO STONE"
    # Divisão foi criada quando o FITID do Bradesco era N105EE
    div_id = persistencia.gerar_divisao_id("30/11/2026", 5000.00, memo_brad)

    # Na reimportação do mês inteiro, o Bradesco mudou o FITID de N105EE para N109FF!
    df_reimportado = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "30/11/2026",
            "Descrição Banco (MEMO)": memo_brad,
            "Nome no Sistema": "",
            "Valor (R$)": 5000.00,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N109FF",
        }
    ])

    remotos = [
        {"data": "30/11/2026", "valor": 600.00, "nome": "Retirada pessoal carro", "observacoes": f"[DIV#{div_id}|TOT:5000.00|P1/3]"},
        {"data": "30/11/2026", "valor": 1400.00, "nome": "Carro empresa", "observacoes": f"[DIV#{div_id}|TOT:5000.00|P2/3]"},
        {"data": "30/11/2026", "valor": 3000.00, "nome": "Gastos de obras", "observacoes": f"[DIV#{div_id}|TOT:5000.00|P3/3]"},
    ]

    df_res = ofx_processor.categorizar_transacoes(df_reimportado, chaves_sistema_remoto=remotos)
    assert df_res.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(df_res.iloc[0]["Lançar?"]) is False
    assert "Dividido em 3 partes" in df_res.iloc[0]["Detalhe"]


def test_antiduplicidade_camada_2_historico_sem_observacoes_e_caso_incompleto(monkeypatch):
    memo_orig = "FATURA CARTAO STONE - PAGAMENTO"
    div_id = persistencia.gerar_divisao_id("30/11/2026", 5000.00, memo_orig)
    ass = persistencia.gerar_assinatura_estavel_divisao("30/11/2026", 5000.00, memo_orig)

    hist_fake = {
        "fitids": [],
        "chaves_data_valor": [],
        "registros_lancados": [],
        "divisoes_lancadas": [
            {
                "div_id": div_id,
                "assinatura_estavel": ass,
                "chave_v2_pai": f"V2|30/11/2026|5000.00|N105EE|{memo_orig[:40]}",
                "fitid_pai": "N105EE",
                "data": "30/11/2026",
                "valor_original": 5000.00,
                "memo_original": memo_orig,
                "status": "completa",
                "fatias": [
                    {"parte": 1, "total_partes": 3, "nome": "Retirada pessoal carro", "valor": 600.00, "lancada": True},
                    {"parte": 2, "total_partes": 3, "nome": "Carro empresa", "valor": 1400.00, "lancada": True},
                    {"parte": 3, "total_partes": 3, "nome": "Gastos de obras", "valor": 3000.00, "lancada": True},
                ],
            }
        ],
    }
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: hist_fake)
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", dict)
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", dict)

    df_ofx = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "30/11/2026",
            "Descrição Banco (MEMO)": memo_orig,
            "Nome no Sistema": "",
            "Valor (R$)": 5000.00,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N109FF",
        }
    ])

    # 1) Retorno remoto SEM observações mas com as 3 fatias -> Duplicidade confirmada pela Camada 2
    remotos_ok = [
        {"data": "30/11/2026", "valor": 600.00, "nome": "Retirada pessoal carro", "observacoes": ""},
        {"data": "30/11/2026", "valor": 1400.00, "nome": "Carro empresa", "observacoes": ""},
        {"data": "30/11/2026", "valor": 3000.00, "nome": "Gastos de obras", "observacoes": ""},
    ]
    res_ok = ofx_processor.categorizar_transacoes(df_ofx.copy(), chaves_sistema_remoto=remotos_ok)
    assert res_ok.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(res_ok.iloc[0]["Lançar?"]) is False

    # 2) 1 fatia foi apagada manualmente no Web Locação -> Revisão com alerta (NÃO Duplicidade)
    remotos_faltando = [
        {"data": "30/11/2026", "valor": 600.00, "nome": "Retirada pessoal carro", "observacoes": ""},
        {"data": "30/11/2026", "valor": 1400.00, "nome": "Carro empresa", "observacoes": ""},
    ]
    res_incomp = ofx_processor.categorizar_transacoes(df_ofx.copy(), chaves_sistema_remoto=remotos_faltando)
    assert res_incomp.iloc[0]["Grupo"] == "Revisão"
    assert bool(res_incomp.iloc[0]["Lançar?"]) is False
    assert "incompleta" in res_incomp.iloc[0]["Detalhe"].lower()


def test_antiduplicidade_camada_4_multibanco_zero_falso_positivo_e_alerta_real(monkeypatch):
    # Simula 26 lançamentos legítimos do Bradesco no dia 30/11 que já constam em registros_lancados
    # (inclusive combinações que poderiam somar R$ 2.742,44 por coincidência!)
    valores_bradesco = [
        1000.00, 1742.44, 150.00, 89.90, 45.00, 320.00, 12.50, 210.00, 75.00, 400.00,
        55.00, 180.00, 62.00, 95.00, 130.00, 250.00, 48.00, 110.00, 33.00, 80.00,
        19.90, 65.00, 140.00, 22.00, 500.00, 90.00,
    ]
    registros_bradesco = [
        {"data": "30/11/2026", "valor": v, "nome": f"Fornecedor Bradesco {i}", "chave_v2": f"V2|30/11/2026|{v:.2f}|N10{i:03d}|BRAD {i}"}
        for i, v in enumerate(valores_bradesco, start=1)
    ]
    remotos_bradesco = [
        {"data": "30/11/2026", "valor": v, "nome": f"Fornecedor Bradesco {i}", "observacoes": ""}
        for i, v in enumerate(valores_bradesco, start=1)
    ]

    hist_fake = {
        "fitids": [],
        "chaves_data_valor": [],
        "registros_lancados": registros_bradesco,
        "divisoes_lancadas": [],
    }
    monkeypatch.setattr(ofx_processor, "carregar_historico", lambda: hist_fake)
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", dict)
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", dict)

    # Fatura Stone de R$ 2.742,44 ainda NÃO lançada no Web Locação
    df_stone = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "30/11/2026",
            "Descrição Banco (MEMO)": "PAGAMENTO FATURA CARTAO STONE",
            "Nome no Sistema": "",
            "Valor (R$)": 2742.44,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "stone-uuid-1111-2222-3333-444455556666",
        }
    ])

    # 1) ZERO falsos positivos com os 26 itens do Bradesco!
    res_limpo = ofx_processor.categorizar_transacoes(df_stone.copy(), chaves_sistema_remoto=remotos_bradesco)
    assert "Possível correspondência com soma" not in res_limpo.iloc[0]["Detalhe"]
    assert res_limpo.iloc[0]["Grupo"] != "Duplicidade"

    # 2) Agora adiciona 2 itens manuais NÃO tagueados no Web Locação somando R$ 2.741,50 (dif. R$ 0,94 <= R$ 2,00 e <= 0,25%)
    remotos_com_div_manual = remotos_bradesco + [
        {"data": "30/11/2026", "valor": 1741.50, "nome": "Fatura parte empresa", "observacoes": ""},
        {"data": "30/11/2026", "valor": 1000.00, "nome": "Fatura parte socio", "observacoes": ""},
    ]
    res_alerta = ofx_processor.categorizar_transacoes(df_stone.copy(), chaves_sistema_remoto=remotos_com_div_manual)
    assert res_alerta.iloc[0]["Grupo"] == "Revisão"
    assert bool(res_alerta.iloc[0]["Lançar?"]) is False
    assert "Possível correspondência com soma no Web Locação" in res_alerta.iloc[0]["Detalhe"]


def test_bloqueio_envio_parcial_etapa_2_quando_fatia_irma_desmarcada(tmp_path, monkeypatch):
    monkeypatch.setattr(persistencia, "ARQUIVO_RASCUNHO_FITID", str(tmp_path / "rasc.json"))
    monkeypatch.setattr(persistencia, "ARQUIVO_MEMORIA_IA", str(tmp_path / "mem.json"))
    monkeypatch.setattr(persistencia, "ARQUIVO_HISTORICO", str(tmp_path / "hist.json"))
    persistencia.st.session_state["memoria_fitid"] = {}

    df = _df_pai_stone_5000()
    ch_pai = persistencia.obter_chave_fitid(df.iloc[0])
    fatias = [
        {"nome": "Retirada carro", "valor_cents": 60000, "categoria": "Retirada Raphael", "grupo": "Sócios"},
        {"nome": "Carro empresa", "valor_cents": 140000, "categoria": "Manutenção e melhoria veicular", "grupo": "Pronto"},
        {"nome": "Obras", "valor_cents": 300000, "categoria": "Obras e instalações elétricas", "grupo": "Pronto"},
    ]
    df_div, div_id = persistencia.aplicar_divisao_no_df_e_persistencia(df, ch_pai, fatias)

    # Todas marcadas -> permitido
    ok_all, errs_all = persistencia.validar_integridade_divisoes_para_envio(df_div, df_div[df_div["Lançar?"] == True])
    assert ok_all is True
    assert errs_all == []

    # Desmarca a fatia da aba Sócios -> DEVE BLOQUEAR!
    df_div.loc[0, "Lançar?"] = False
    df_aut = df_div[df_div["Lançar?"] == True]
    ok_parc, errs_parc = persistencia.validar_integridade_divisoes_para_envio(df_div, df_aut)
    assert ok_parc is False
    assert any(div_id in e and "Sócios" in e for e in errs_parc)


def test_painel_subdivisao_nao_quebra_com_lancamento_de_valor_pequeno():
    from streamlit.testing.v1 import AppTest

    def _run_painel_pequeno():
        import pandas as pd
        import streamlit as st
        import interface

        st.session_state["df_master"] = pd.DataFrame([
            {
                "Lançar?": True,
                "Data": "14/12/2026",
                "Descrição Banco (MEMO)": "TARIFA BANCARIA PIX",
                "Nome no Sistema": "Tarifa Bancária",
                "Valor (R$)": 0.90,
                "Categoria": "Tarifas bancárias",
                "Grupo": "Pronto",
                "Detalhe": "",
                "FITID": "N109AA",
            }
        ])
        interface.renderizar_painel_subdivisao_lancamento(
            lista_categorias=["Tarifas bancárias", "Gastos gerais", "Retirada Raphael"],
            banco_chave_atual="bradesco",
            nome_arquivo_ofx="Bradesco_test.OFX",
        )

    at = AppTest.from_function(_run_painel_pequeno)
    at.run(timeout=20)
    assert not at.exception
