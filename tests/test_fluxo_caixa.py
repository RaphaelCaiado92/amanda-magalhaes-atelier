import ast
import os
from datetime import date

import pandas as pd

import fluxo_caixa_service as fc


def test_fluxo_caixa_service_nao_importa_streamlit():
    caminho = os.path.abspath(fc.__file__)
    with open(caminho, "r", encoding="utf-8") as f:
        arvore = ast.parse(f.read(), filename=caminho)
    imports = set()
    for node in ast.walk(arvore):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    assert "streamlit" not in imports


def test_parsing_planilha_charge_preserva_tipo_sem_colapsar_para_gastos_gerais(tmp_path):
    caminho_xlsx = tmp_path / "ContasAPagar_12m.xlsx"
    df_fake = pd.DataFrame([
        {
            "DataVencimento": "05/11/2026",
            "DataPagamento": "05/11/2026",
            "NomePagamento": "Salário Equipe",
            "TipoPagamento": "RH - Folha de pagamento",
            "Valor": 4200.50,
            "Parcela": "1/1",
            "Loja": "Atelier",
            "Status": "Pago",
        },
        {
            "DataVencimento": "10/11/2026",
            "DataPagamento": "10/11/2026",
            "NomePagamento": "Apólice Anual",
            "TipoPagamento": "Administrativo - Seguro Incêndio Exclusivo",
            "Valor": 890.00,
            "Parcela": "1/1",
            "Loja": "Atelier",
            "Status": "Pago",
        },
        {
            "DataVencimento": "15/11/2026",
            "DataPagamento": "15/11/2026",
            "NomePagamento": "Parcela Banco",
            "TipoPagamento": "Administrativo - Empréstimo",
            "Valor": 1500.00,
            "Parcela": "3/12",
            "Loja": "Atelier",
            "Status": "Pago",
        },
    ])
    df_fake.to_excel(caminho_xlsx, index=False)

    tipos_ref = ["Ignorar / Não Lançar", "Folha de pagamento", "Empréstimo", "Gastos gerais"]
    regs = fc.ler_planilha_contas_a_pagar(str(caminho_xlsx), tipos_conhecidos=tipos_ref)
    assert len(regs) == 3

    # "RH - Folha de pagamento" casa pelo sufixo com "Folha de pagamento"
    assert regs[0]["tipo"] == "Folha de pagamento"
    assert regs[0]["valor_cents"] == 420050

    # Tipo inédito NÃO colapsa para "Gastos gerais" — preserva o texto original limpo!
    assert regs[1]["tipo"] == "Administrativo - Seguro Incêndio Exclusivo"
    assert regs[1]["tipo"] != "Gastos gerais"

    # "Administrativo - Empréstimo" casa pelo sufixo com "Empréstimo"
    assert regs[2]["tipo"] == "Empréstimo"


def test_analise_12m_soma_mensal_multiplos_lancamentos_e_preserva_decisoes_manuais(tmp_path, monkeypatch):
    monkeypatch.setattr(fc, "ARQUIVO_FLUXO_CAIXA", str(tmp_path / "fluxo_caixa_atelier.json"))

    # Folha de pagamento com 2 lançamentos por mês durante 4 meses (soma mensal: 3000, 3200, 3400, 3600 -> mediana 3300)
    # Aluguel presente em 4 meses (dia 10 sempre -> moda = 10)
    # Compra pontual presente em apenas 2 meses (abaixo de min_meses=3 -> não sugerida)
    registros = [
        {"data_iso": "2026-08-05", "data_br": "05/08/2026", "competencia": "08/2026", "dia": 5, "tipo": "Folha de pagamento", "valor_cents": 150000},
        {"data_iso": "2026-08-20", "data_br": "20/08/2026", "competencia": "08/2026", "dia": 20, "tipo": "Folha de pagamento", "valor_cents": 150000},
        {"data_iso": "2026-09-05", "data_br": "05/09/2026", "competencia": "09/2026", "dia": 5, "tipo": "Folha de pagamento", "valor_cents": 160000},
        {"data_iso": "2026-09-20", "data_br": "20/09/2026", "competencia": "09/2026", "dia": 20, "tipo": "Folha de pagamento", "valor_cents": 160000},
        {"data_iso": "2026-10-05", "data_br": "05/10/2026", "competencia": "10/2026", "dia": 5, "tipo": "Folha de pagamento", "valor_cents": 170000},
        {"data_iso": "2026-10-20", "data_br": "20/10/2026", "competencia": "10/2026", "dia": 20, "tipo": "Folha de pagamento", "valor_cents": 170000},
        {"data_iso": "2026-11-05", "data_br": "05/11/2026", "competencia": "11/2026", "dia": 5, "tipo": "Folha de pagamento", "valor_cents": 180000},
        {"data_iso": "2026-11-20", "data_br": "20/11/2026", "competencia": "11/2026", "dia": 20, "tipo": "Folha de pagamento", "valor_cents": 180000},
        {"data_iso": "2026-08-10", "data_br": "10/08/2026", "competencia": "08/2026", "dia": 10, "tipo": "Aluguel", "valor_cents": 450000},
        {"data_iso": "2026-09-10", "data_br": "10/09/2026", "competencia": "09/2026", "dia": 10, "tipo": "Aluguel", "valor_cents": 450000},
        {"data_iso": "2026-10-10", "data_br": "10/10/2026", "competencia": "10/2026", "dia": 10, "tipo": "Aluguel", "valor_cents": 450000},
        {"data_iso": "2026-11-10", "data_br": "10/11/2026", "competencia": "11/2026", "dia": 10, "tipo": "Aluguel", "valor_cents": 450000},
        {"data_iso": "2026-10-12", "data_br": "12/10/2026", "competencia": "10/2026", "dia": 12, "tipo": "Compra Pontual", "valor_cents": 20000},
        {"data_iso": "2026-11-12", "data_br": "12/11/2026", "competencia": "11/2026", "dia": 12, "tipo": "Compra Pontual", "valor_cents": 20000},
    ]

    sugestoes = fc.atualizar_sugestoes_de_registros(registros, min_meses=3)
    tipos_sug = {s["tipo"]: s for s in sugestoes}
    assert "Folha de pagamento" in tipos_sug
    assert "Aluguel" in tipos_sug
    assert "Compra Pontual" not in tipos_sug

    folha = tipos_sug["Folha de pagamento"]
    assert folha["frequencia_meses"] == 4
    assert folha["valor_sugerido_cents"] == 330000  # Mediana dos totais mensais (3000, 3200, 3400, 3600)
    assert folha["valor_min_cents"] == 300000
    assert folha["valor_max_cents"] == 360000
    assert folha["media_lancamentos_mes"] == 2.0
    assert folha["status_revisao"] == "PENDENTE"

    aluguel = tipos_sug["Aluguel"]
    assert aluguel["dia_sugerido"] == 10

    # Usuário ignora Aluguel e aprova Folha ajustando dia=7 e valor=R$ 3.500,00
    fc.atualizar_status_recorrencia(aluguel["id"], "IGNORADA")
    fc.atualizar_status_recorrencia(folha["id"], "APROVADA", dia_override=7, valor_override=3500.00)

    # Nova varredura NÃO pode reativar Aluguel nem sobrescrever dia/valor editados da Folha!
    registros_novos = registros + [
        {"data_iso": "2026-12-10", "data_br": "10/12/2026", "competencia": "12/2026", "dia": 10, "tipo": "Aluguel", "valor_cents": 480000},
        {"data_iso": "2026-12-05", "data_br": "05/12/2026", "competencia": "12/2026", "dia": 5, "tipo": "Folha de pagamento", "valor_cents": 400000},
    ]
    apos_revarredura = {s["tipo"]: s for s in fc.atualizar_sugestoes_de_registros(registros_novos, min_meses=3)}
    assert apos_revarredura["Aluguel"]["status_revisao"] == "IGNORADA"
    assert apos_revarredura["Aluguel"]["frequencia_meses"] == 5  # Métrica informativa atualizada
    assert apos_revarredura["Folha de pagamento"]["status_revisao"] == "APROVADA"
    assert apos_revarredura["Folha de pagamento"]["dia_sugerido"] == 7  # Ajuste manual preservado
    assert apos_revarredura["Folha de pagamento"]["valor_sugerido_cents"] == 350000  # Ajuste manual preservado
    assert apos_revarredura["Folha de pagamento"]["valor_max_cents"] == 400000  # Métrica atualizada


def test_boletos_futuros_parcelados_dia_31_fevereiro_sem_tocar_memoria_historica(tmp_path, monkeypatch):
    arq_fc = tmp_path / "fluxo_caixa_atelier.json"
    arq_mem = tmp_path / "memoria_historica_atelier.json"
    monkeypatch.setattr(fc, "ARQUIVO_FLUXO_CAIXA", str(arq_fc))

    # Cria um boleto parcelado em 3x começando em 31/01/2027 (ano não bissexto -> fevereiro deve ajustar para 28/02/2027!)
    res = fc.criar_lancamento_futuro(
        data_vencimento=date(2027, 1, 31),
        descricao="Boleto Tecidos Finos",
        tipo="Tecido para confecção de vestido",
        valor=1250.75,
        qtd_parcelas=3,
        codigo_barras="23790.12345 67890.123456",
        observacoes="NF 1020",
    )
    criados = res["lancamentos_criados"]
    assert len(criados) == 3
    assert [c["data_vencimento_br"] for c in criados] == ["31/01/2027", "28/02/2027", "31/03/2027"]
    assert [c["parcela"] for c in criados] == ["1/3", "2/3", "3/3"]
    assert all(c["origem"] == "MANUAL_BOLETO" and c["status"] == "CONFIRMADO" for c in criados)

    # Garante persistência no JSON próprio e que memoria_historica_atelier.json NÃO foi criado/tocado
    assert arq_fc.exists()
    assert not arq_mem.exists()
    lidos = fc.listar_lancamentos(data_inicio=date(2027, 1, 1), data_fim=date(2027, 12, 31))
    assert len(lidos) == 3


def test_idempotencia_projecao_e_deteccao_colisao_manual_vs_recorrente(tmp_path, monkeypatch):
    monkeypatch.setattr(fc, "ARQUIVO_FLUXO_CAIXA", str(tmp_path / "fluxo_caixa_atelier.json"))

    registros = [
        {"data_iso": "2026-09-31", "data_br": "30/09/2026", "competencia": "09/2026", "dia": 31, "tipo": "Aluguel", "valor_cents": 400000},
        {"data_iso": "2026-10-31", "data_br": "31/10/2026", "competencia": "10/2026", "dia": 31, "tipo": "Aluguel", "valor_cents": 400000},
        {"data_iso": "2026-11-30", "data_br": "30/11/2026", "competencia": "11/2026", "dia": 31, "tipo": "Aluguel", "valor_cents": 400000},
    ]
    sugs = fc.atualizar_sugestoes_de_registros(registros, min_meses=3)
    rec_id = sugs[0]["id"]

    # 1ª projeção para 3 meses a partir de Jan/2027 (dia 31 -> 31/01, 28/02, 31/03)
    p1 = fc.projetar_recorrencia(rec_id, meses_futuros=3, dia_override=31, valor_override=4100.00, data_referencia=date(2027, 1, 5))
    assert len(p1["criados"]) == 3
    assert [c["data_vencimento_br"] for c in p1["criados"]] == ["31/01/2027", "28/02/2027", "31/03/2027"]

    # 2ª projeção idêntica -> idempotente (0 novos criados, 3 ignorados)
    p2 = fc.projetar_recorrencia(rec_id, meses_futuros=3, data_referencia=date(2027, 1, 5))
    assert len(p2["criados"]) == 0
    assert len(p2["ignorados_existentes"]) == 3

    # Cadastra boleto manual de Aluguel em 02/2027 -> DEVE detectar colisão com o PREVISTO recorrente de 02/2027!
    res_bol = fc.criar_lancamento_futuro(
        data_vencimento=date(2027, 2, 10),
        descricao="Boleto Aluguel Fevereiro",
        tipo="Aluguel",
        valor=4150.00,
    )
    assert len(res_bol["colisoes_previsto"]) == 1
    id_prev_colisao = res_bol["colisoes_previsto"][0]["id"]

    # Substitui (cancela) a previsão duplicada e valida o resumo consolidado + baixa como pago
    fc.excluir_ou_cancelar_lancamento(id_prev_colisao, excluir_definitivamente=False)
    fc.marcar_como_pago(res_bol["lancamentos_criados"][0]["id"], data_pagamento_br="10/02/2027")
    resumo = fc.resumir_fluxo_por_periodo(data_inicio=date(2027, 1, 1), data_fim=date(2027, 3, 31), data_hoje=date(2027, 1, 5))
    assert resumo["previsto_cents"] == 820000  # Jan + Mar
    assert resumo["pago_cents"] == 415000      # Fev pago
    assert resumo["confirmado_cents"] == 0


def test_app_weblocacao_inicializa_e_renderiza_aba_fluxo_de_caixa_sem_excecoes(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(fc, "ARQUIVO_FLUXO_CAIXA", str(tmp_path / "fluxo_caixa_atelier.json"))
    caminho_entry = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app_weblocacao.py"))
    at = AppTest.from_file(caminho_entry, default_timeout=20)
    at.session_state["auth_email_logado"] = "raphaelfcaiado@gmail.com"
    at.session_state["modulo_navegacao"] = "05 · Fluxo de Caixa"
    at.run()

    assert not at.exception
    assert len(at.tabs) >= 4
    titulos_tabs = [t.label for t in at.tabs]
    assert "Visão Executiva (Fluxo de Caixa)" in titulos_tabs
    assert "Fluxo Diário (Extrato & Lançamentos)" in titulos_tabs
    assert "Novo Lançamento (Entrada / Saída)" in titulos_tabs
    assert "Sugestões Recorrentes (12 meses)" in titulos_tabs


def test_gerar_blocos_datas_charge_respeita_limite_185_dias():
    # 12 meses (09/12/2025 até 09/12/2026 = 366 dias) -> blocos contíguos, sem sobreposição, estritamente <= 180 dias
    blocos_12m = fc.gerar_blocos_datas_charge(date(2025, 12, 9), date(2026, 12, 9))
    assert len(blocos_12m) >= 3
    assert blocos_12m[0][0] == date(2025, 12, 9)
    assert blocos_12m[-1][1] == date(2026, 12, 9)
    for dt_i, dt_f, _, _ in blocos_12m:
        assert (dt_f - dt_i).days + 1 <= 180
    for i in range(1, len(blocos_12m)):
        assert (blocos_12m[i][0] - blocos_12m[i - 1][1]).days == 1

    # Mesmo que alguém peça max_dias=365, a trava interna força <= 180 dias
    blocos_travado = fc.gerar_blocos_datas_charge(date(2025, 12, 9), date(2026, 12, 9), max_dias=365)
    assert all((dt_f - dt_i).days + 1 <= 180 for dt_i, dt_f, _, _ in blocos_travado)

    # Período curto (<= 180 dias) -> 1 único bloco
    blocos_curto = fc.gerar_blocos_datas_charge(date(2026, 7, 1), date(2026, 12, 9))
    assert len(blocos_curto) == 1
    assert (blocos_curto[0][1] - blocos_curto[0][0]).days + 1 <= 180


def test_normalizacao_descricao_separa_alugueis_distintos_e_classifica_fixa_variavel():
    registros = [
        # Aluguel 1 (valor fixo) com variações de mês/ano na descrição
        {"data_iso": "2026-03-08", "data_br": "08/03/2026", "competencia": "03/2026", "dia": 8, "nome": "Aluguel sala antiga 03/2026", "centro_custo": "Administrativo", "tipo": "Aluguel", "loja": "Atelier", "valor_cents": 246372},
        {"data_iso": "2026-04-08", "data_br": "08/04/2026", "competencia": "04/2026", "dia": 8, "nome": "Aluguel sala antiga abr", "centro_custo": "Administrativo", "tipo": "Aluguel", "loja": "Atelier", "valor_cents": 246372},
        {"data_iso": "2026-05-08", "data_br": "08/05/2026", "competencia": "05/2026", "dia": 8, "nome": "Aluguel sala antiga ref 05", "centro_custo": "Administrativo", "tipo": "Aluguel", "loja": "Atelier", "valor_cents": 246372},
        # Aluguel 2 na MESMA categoria "Aluguel", mas descrição diferente -> deve ficar separado!
        {"data_iso": "2026-03-05", "data_br": "05/03/2026", "competencia": "03/2026", "dia": 5, "nome": "Condomínio sala vitória", "centro_custo": "Administrativo", "tipo": "Aluguel", "loja": "Atelier", "valor_cents": 221764},
        {"data_iso": "2026-04-05", "data_br": "05/04/2026", "competencia": "04/2026", "dia": 5, "nome": "Condomínio sala vitória", "centro_custo": "Administrativo", "tipo": "Aluguel", "loja": "Atelier", "valor_cents": 221764},
        {"data_iso": "2026-05-05", "data_br": "05/05/2026", "competencia": "05/2026", "dia": 5, "nome": "Condomínio sala vitória", "centro_custo": "Administrativo", "tipo": "Aluguel", "loja": "Atelier", "valor_cents": 221764},
        # Energia elétrica (variável)
        {"data_iso": "2026-03-11", "data_br": "11/03/2026", "competencia": "03/2026", "dia": 11, "nome": "Edp fábrica", "centro_custo": "Administrativo", "tipo": "Luz", "loja": "Atelier", "valor_cents": 48000},
        {"data_iso": "2026-04-11", "data_br": "11/04/2026", "competencia": "04/2026", "dia": 11, "nome": "Edp fábrica", "centro_custo": "Administrativo", "tipo": "Luz", "loja": "Atelier", "valor_cents": 61853},
        {"data_iso": "2026-05-11", "data_br": "11/05/2026", "competencia": "05/2026", "dia": 11, "nome": "Edp fábrica", "centro_custo": "Administrativo", "tipo": "Luz", "loja": "Atelier", "valor_cents": 79000},
    ]

    sugs, diag = fc.analisar_recorrencias_12m_com_diagnostico(registros, min_meses=3)
    assert len(sugs) == 3
    assert diag["total_sugestoes"] == 3

    por_norm = {s["descricao_normalizada"]: s for s in sugs}
    assert "aluguel sala antiga" in por_norm
    assert "condominio sala vitoria" in por_norm
    assert "edp fabrica" in por_norm

    assert por_norm["aluguel sala antiga"]["natureza"] == "Fixa"
    assert por_norm["condominio sala vitoria"]["natureza"] == "Fixa"
    assert por_norm["edp fabrica"]["natureza"] == "Variável"
    assert por_norm["edp fabrica"]["eh_estrutural"] is True
    assert por_norm["edp fabrica"]["valor_sugerido_cents"] == 61853


def test_reanalise_cache_real_em_disco_detecta_contas_estruturais():
    if not os.path.exists(fc.ARQUIVO_CACHE_CONTAS_12M):
        return
    regs = fc.ler_planilha_contas_a_pagar(fc.ARQUIVO_CACHE_CONTAS_12M)
    assert len(regs) > 0
    sugs, diag = fc.analisar_recorrencias_12m_com_diagnostico(regs, min_meses=3)
    assert len(sugs) >= 5
    assert diag["registros_validos"] == len(regs)
    estruturais = [s for s in sugs if s["eh_estrutural"]]
    assert len(estruturais) >= 3



def test_fluxo_diario_saldo_progressivo_e_furo_de_caixa():
    lancs = [
        # No mesmo dia 10/12, SAÍDA cadastrada antes da ENTRADA — motor deve ordenar ENTRADA antes da SAÍDA!
        {"id": "1", "data_vencimento_iso": "2026-12-10", "tipo_movimentacao": "SAIDA", "valor_cents": 150000, "descricao": "Aluguel", "tipo": "Aluguel", "status": "CONFIRMADO"},
        {"id": "2", "data_vencimento_iso": "2026-12-10", "tipo_movimentacao": "ENTRADA", "valor_cents": 100000, "descricao": "Sinal Locação", "tipo": "Locação de Vestidos", "status": "REALIZADO"},
        # Dia 15/12: saída gera saldo negativo (-R$ 800,00)
        {"id": "3", "data_vencimento_iso": "2026-12-15", "tipo_movimentacao": "SAIDA", "valor_cents": 130000, "descricao": "Folha", "tipo": "Folha de pagamento", "status": "PREVISTO"},
        # Dia 20/12: entrada recupera o saldo (+R$ 2.000,00 -> +R$ 1.200,00)
        {"id": "4", "data_vencimento_iso": "2026-12-20", "tipo_movimentacao": "ENTRADA", "valor_cents": 200000, "descricao": "Cartão Crédito", "tipo": "Recebimento Cartão de Crédito", "status": "PREVISTO"},
        # Cancelado deve ser ignorado
        {"id": "5", "data_vencimento_iso": "2026-12-12", "tipo_movimentacao": "SAIDA", "valor_cents": 999900, "descricao": "Cancelado", "tipo": "Outros", "status": "CANCELADO"},
    ]

    res = fc.calcular_fluxo_caixa_diario(lancs, saldo_inicial=1000.00, data_inicio="01/12/2026", data_fim="31/12/2026")
    linhas = res["linhas"]
    ind = res["indicadores"]

    assert len(linhas) == 4
    # No dia 10/12, ENTRADA vem primeiro (+1000 -> 2000), depois SAÍDA (-1500 -> 500)
    assert linhas[0]["tipo_movimentacao"] == "ENTRADA"
    assert linhas[0]["saldo_acumulado_cents"] == 200000
    assert linhas[1]["tipo_movimentacao"] == "SAIDA"
    assert linhas[1]["saldo_acumulado_cents"] == 50000
    # Dia 15/12 vira negativo (-800,00)
    assert linhas[2]["saldo_acumulado_cents"] == -80000
    # Dia 20/12 fecha em +1200,00
    assert linhas[3]["saldo_acumulado_cents"] == 120000

    assert ind["saldo_inicial_cents"] == 100000
    assert ind["total_entradas_cents"] == 300000
    assert ind["entradas_realizadas_cents"] == 100000
    assert ind["entradas_previstas_cents"] == 200000
    assert ind["total_saidas_cents"] == 280000
    assert ind["resultado_periodo_cents"] == 20000
    assert ind["saldo_final_cents"] == 120000
    assert ind["tem_furo_caixa"] is True
    assert ind["menor_saldo_cents"] == -80000
    assert ind["data_menor_saldo_br"] == "15/12/2026"


def test_consolidado_mensal_transporte_saldo_e_matriz_centro_custo():
    lancs = [
        {"id": "m1", "data_vencimento_iso": "2026-12-05", "tipo_movimentacao": "ENTRADA", "valor_cents": 500000, "descricao": "Locações Dez", "tipo": "Locação de Vestidos", "centro_custo": "Receitas", "status": "REALIZADO"},
        {"id": "m2", "data_vencimento_iso": "2026-12-10", "tipo_movimentacao": "SAIDA", "valor_cents": 300000, "descricao": "Aluguel Dez", "tipo": "Aluguel", "centro_custo": "Administrativo", "status": "PAGO"},
        {"id": "m3", "data_vencimento_iso": "2027-01-05", "tipo_movimentacao": "ENTRADA", "valor_cents": 200000, "descricao": "Locações Jan", "tipo": "Locação de Vestidos", "centro_custo": "Receitas", "status": "PREVISTO"},
        {"id": "m4", "data_vencimento_iso": "2027-01-10", "tipo_movimentacao": "SAIDA", "valor_cents": 450000, "descricao": "Folha Jan", "tipo": "Folha de pagamento", "centro_custo": "RH", "status": "PREVISTO"},
    ]

    cons = fc.calcular_consolidado_mensal(lancs, saldo_inicial=1000.00, data_inicio="01/12/2026", data_fim="31/01/2027")
    meses = cons["meses"]
    assert len(meses) == 2

    # Dezembro: 1000 + 5000 - 3000 = 3000
    assert meses[0]["competencia"] == "12/2026"
    assert meses[0]["saldo_inicial_cents"] == 100000
    assert meses[0]["fluxo_liquido_cents"] == 200000
    assert meses[0]["saldo_final_cents"] == 300000

    # Janeiro herda EXATAMENTE o Saldo Final de Dezembro (3000 + 2000 - 4500 = 500)
    assert meses[1]["competencia"] == "01/2027"
    assert meses[1]["saldo_inicial_cents"] == meses[0]["saldo_final_cents"]
    assert meses[1]["fluxo_liquido_cents"] == -250000
    assert meses[1]["saldo_final_cents"] == 50000

    # Matriz por Centro de Custo populada
    ccs = {(r["tipo_movimentacao"], r["centro_custo"]) for r in cons["matriz_centro_custo"]}
    assert ("ENTRADA", "Receitas") in ccs
    assert ("SAIDA", "Administrativo") in ccs
    assert ("SAIDA", "RH") in ccs


def test_retrocompatibilidade_json_antigo_sem_tipo_movimentacao(tmp_path, monkeypatch):
    import json

    arq_old = tmp_path / "fluxo_antigo.json"
    arq_old.write_text(
        json.dumps({
            "ultima_varredura": {"total_analisado": 10},
            "recorrencias": [],
            "lancamentos": [
                {
                    "id": "LANC_OLD_1",
                    "origem": "MANUAL_BOLETO",
                    "status": "CONFIRMADO",
                    "data_vencimento_iso": "2026-12-18",
                    "data_vencimento_br": "18/12/2026",
                    "competencia": "12/2026",
                    "descricao": "Boleto Antigo Sem TipoMov",
                    "tipo": "Aluguel",
                    "valor_cents": 250000,
                }
            ],
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(fc, "ARQUIVO_FLUXO_CAIXA", str(arq_old))

    dados = fc.carregar_dados_fluxo_caixa()
    assert len(dados["lancamentos"]) == 1
    assert dados["lancamentos"][0]["tipo_movimentacao"] == "SAIDA"
    assert dados["lancamentos"][0]["direcao"] == "SAIDA"

    # Salvar saldo inicial e calcular fluxo sobre o lançamento legado
    fc.salvar_saldo_inicial(5000.00, data_base="01/12/2026")
    si = fc.obter_saldo_inicial()
    assert si["valor_cents"] == 500000
    diario = fc.calcular_fluxo_caixa_diario(dados["lancamentos"], saldo_inicial=si)
    assert diario["indicadores"]["saldo_final_cents"] == 250000


def test_geracao_excel_executivo_com_duas_abas_formatadas():
    import io
    from openpyxl import load_workbook

    lancs = [
        {"id": "x1", "data_vencimento_iso": "2026-12-05", "tipo_movimentacao": "ENTRADA", "valor_cents": 800000, "descricao": "Vendas", "tipo": "Venda de Vestidos", "centro_custo": "Receitas", "status": "REALIZADO", "observacoes": "Contratos semana 1"},
        {"id": "x2", "data_vencimento_iso": "2026-12-10", "tipo_movimentacao": "SAIDA", "valor_cents": 320000, "descricao": "Aluguel", "tipo": "Aluguel", "centro_custo": "Administrativo", "status": "CONFIRMADO", "observacoes": "Reajuste anual"},
    ]
    xlsx_bytes = fc.gerar_excel_fluxo_caixa(lancs, saldo_inicial=2000.00, data_inicio="01/12/2026", data_fim="31/12/2026")
    assert isinstance(xlsx_bytes, bytes) and len(xlsx_bytes) > 1000

    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Resumo Mensal", "Fluxo Diário"]
    assert wb["Resumo Mensal"].freeze_panes == "A5"
    assert wb["Fluxo Diário"].freeze_panes == "A5"
    assert wb["Resumo Mensal"]["A5"].value == "12/2026"
    assert wb["Fluxo Diário"]["B5"].value == "ENTRADA"
    assert wb["Fluxo Diário"]["I5"].value == 10000.00
    assert wb["Fluxo Diário"]["I6"].value == 6800.00


def test_ui_saldo_inicial_e_entrada_atualizam_kpis_e_fluxo(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from datetime import date

    arq_json = tmp_path / "fluxo_ui_test.json"
    monkeypatch.setattr(fc, "ARQUIVO_FLUXO_CAIXA", str(arq_json))

    hoje = date.today()
    dia_iso = hoje.strftime("%Y-%m-%d")

    fc.salvar_saldo_inicial(10000.00, data_base=hoje.strftime("%d/%m/%Y"))
    fc.criar_lancamento_futuro(
        data_vencimento=dia_iso,
        descricao="Recebimento Locação Noiva",
        tipo="Locação de Vestidos",
        valor=4500.00,
        tipo_movimentacao="ENTRADA",
        status="CONFIRMADO",
        observacoes="Sinal + parcela final",
    )
    fc.criar_lancamento_futuro(
        data_vencimento=dia_iso,
        descricao="Aluguel Atelier",
        tipo="Aluguel",
        valor=2000.00,
        tipo_movimentacao="SAIDA",
        status="CONFIRMADO",
    )

    def _run_fluxo_ui():
        import interface_fluxo_caixa as ifc
        ifc.renderizar_fluxo_caixa()

    at = AppTest.from_function(_run_fluxo_ui)
    at.run(timeout=20)
    assert not at.exception

    # Confirma que os KPIs exibem Saldo Inicial, Entradas, Saídas, Resultado e Saldo Final corretos
    html_renderizado = "\n".join(m.value for m in at.markdown)
    assert "R$ 10.000,00" in html_renderizado
    assert "R$ 4.500,00" in html_renderizado
    assert "R$ 2.000,00" in html_renderizado
    assert "R$ 2.500,00" in html_renderizado
    assert "R$ 12.500,00" in html_renderizado

    # Altera o Saldo Inicial pela UI para R$ 15.000,00 e valida recálculo instantâneo
    at.number_input(key="fc_exec_saldo_inicial_in").set_value(15000.00).run(timeout=20)
    assert not at.exception
    html_atualizado = "\n".join(m.value for m in at.markdown)
    assert "R$ 15.000,00" in html_atualizado
    assert "R$ 17.500,00" in html_atualizado
    assert fc.obter_saldo_inicial()["valor_cents"] == 1500000
