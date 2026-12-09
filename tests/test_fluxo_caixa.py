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
    assert len(at.tabs) >= 3
    titulos_tabs = [t.label for t in at.tabs]
    assert "Projeção & Lançamentos" in titulos_tabs
    assert "Sugestões Recorrentes (12 meses)" in titulos_tabs
    assert "Novo Boleto / Lançamento Futuro" in titulos_tabs


def test_gerar_blocos_datas_charge_respeita_limite_185_dias():
    # 12 meses (09/12/2025 até 09/12/2026 = 366 dias) -> exatamente 2 blocos contíguos, sem sobreposição
    blocos_12m = fc.gerar_blocos_datas_charge(date(2025, 12, 9), date(2026, 12, 9))
    assert len(blocos_12m) == 2
    assert blocos_12m[0][0] == date(2025, 12, 9)
    assert blocos_12m[-1][1] == date(2026, 12, 9)
    for dt_i, dt_f, _, _ in blocos_12m:
        assert (dt_f - dt_i).days + 1 <= 185
    # Contiguidade exata (bloco 2 começa no dia seguinte ao fim do bloco 1)
    assert (blocos_12m[1][0] - blocos_12m[0][1]).days == 1

    # Período curto (<= 185 dias) -> 1 único bloco
    blocos_curto = fc.gerar_blocos_datas_charge(date(2026, 7, 1), date(2026, 12, 9))
    assert len(blocos_curto) == 1
    assert (blocos_curto[0][1] - blocos_curto[0][0]).days + 1 <= 185
