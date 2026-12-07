import json

import pandas as pd

import ofx_processor
import weblocacao_service


def _payload_real_maynah():
    """Payload real extraído de /Charge/getajaxdata (10 colunas, col 7 = código do lançamento)."""
    return json.dumps({
        "aaData": [
            ["03/12/2026", "Rodrigo motoboy mensal", "Amanda magalhães Atelier", "1/1", "Logística - Transporte", "342,00", "1", "354120", "R$ 342,00", " "],
            ["02/12/2026", "Café em grãos", "Amanda magalhães Atelier", "1/1", "Administrativo - Recepção", "70,00", "1", "354118", "R$ 70,00", " "],
            ["02/12/2026", "Balas", "Amanda magalhães Atelier", "1/1", "Administrativo - Recepção", "22,90", "1", "354117", "R$ 22,90", " "],
            ["02/12/2026", "brinco", "Amanda magalhães Atelier", "1/1", "Administrativo - Gastos gerais", "7,00", "1", "354116", "R$ 7,00", " "],
            ["02/12/2026", "Uber", "Amanda magalhães Atelier", "1/1", "Logística - Uber para colaboradoras ", "24,10", "1", "354115", "R$ 24,10", " "],
            ["02/12/2026", "Papel higiÊnico", "Amanda magalhães Atelier", "1/1", "Administrativo - Materiais de consumo", "26,00", "1", "354114", "R$ 26,00", " "],
            ["01/12/2026", "Compra antiga", "Amanda magalhães Atelier", "1/1", "Administrativo - Gastos gerais", "50,00", "1", "354100", "R$ 50,00", " "],
        ]
    })


class _PageMock:
    def __init__(self, mapa_notes, falhar_codigos=None):
        self.mapa_notes = dict(mapa_notes)
        self.falhar_codigos = set(falhar_codigos or [])
        self.codigos_consultados = []

    def evaluate(self, _script, arg=None):
        codigos = arg[0] if isinstance(arg, list) and arg else []
        self.codigos_consultados.extend(codigos)
        saida = []
        for cod in codigos:
            if cod in self.falhar_codigos:
                saida.append({"codigo": cod, "ok": False, "notes": "", "erro": "AbortError"})
            else:
                saida.append({"codigo": cod, "ok": True, "notes": self.mapa_notes.get(cod, "")})
        return saida


def test_parse_codigo_payload_real_lista_e_dict():
    registros = weblocacao_service.extrair_registros_weblocacao(_payload_real_maynah())
    por_nome = {r["nome"]: r for r in registros}

    assert por_nome["Balas"]["codigo"] == "354117"
    assert por_nome["Balas"]["data"] == "02/12/2026"
    assert por_nome["Balas"]["valor"] == 22.90
    assert por_nome["Papel higiÊnico"]["codigo"] == "354114"
    assert por_nome["Café em grãos"]["codigo"] == "354118"

    # Ramo dict com chaves Id / ChargeId / Codigo
    r_id = weblocacao_service._extrair_um_registro_estruturado(
        {"DueDate": "02/12/2026", "Price": "22,90", "Name": "Balas", "Id": 354117}
    )
    r_cid = weblocacao_service._extrair_um_registro_estruturado(
        {"DueDate": "02/12/2026", "Price": "7,00", "Name": "brinco", "ChargeId": "354116"}
    )
    r_cod = weblocacao_service._extrair_um_registro_estruturado(
        {"DueDate": "02/12/2026", "Price": "24,10", "Name": "Uber", "Codigo": "354115"}
    )
    assert r_id["codigo"] == "354117"
    assert r_cid["codigo"] == "354116"
    assert r_cod["codigo"] == "354115"


def test_enriquecimento_e_duplicidade_maynah_5_de_5_e_3_de_5(monkeypatch):
    monkeypatch.setattr(
        ofx_processor,
        "carregar_historico",
        lambda: {"fitids": [], "chaves_data_valor": [], "registros_lancados": [], "divisoes_lancadas": []},
    )
    monkeypatch.setattr(ofx_processor, "carregar_rascunho_fitid", dict)
    monkeypatch.setattr(ofx_processor, "carregar_regras_customizadas", dict)

    df_ofx = pd.DataFrame([
        {
            "Lançar?": True,
            "Data": "02/12/2026",
            "Descrição Banco (MEMO)": "PIX ENVIADO DES: MAYNAH EVELYN DA ROCH 02/12",
            "Nome no Sistema": "",
            "Valor (R$)": 150.00,
            "Categoria": "",
            "Grupo": "",
            "Detalhe": "",
            "FITID": "N20261202MAYNAH",
        }
    ])

    # Cenário A: todas as 5 fatias com tag [DIV#AC05EC|TOT:150.00|Pi/5] -> Duplicidade (Dividido em 5 partes)
    registros_5 = weblocacao_service.extrair_registros_weblocacao(_payload_real_maynah())
    page_5 = _PageMock({
        "354114": "[DIV#AC05EC|TOT:150.00|P1/5]",
        "354115": "[DIV#AC05EC|TOT:150.00|P2/5]",
        "354116": "[DIV#AC05EC|TOT:150.00|P3/5]",
        "354117": "[DIV#AC05EC|TOT:150.00|P4/5]",
        "354118": "[DIV#AC05EC|TOT:150.00|P5/5]",
    })
    resumo_5 = weblocacao_service._enriquecer_observacoes_por_codigo(page_5, registros_5, datas_alvo=["02/12/2026"])
    assert resumo_5 == {"consultados": 5, "com_obs": 5, "falhas": 0}

    df_res_5 = ofx_processor.categorizar_transacoes(df_ofx.copy(), chaves_sistema_remoto=registros_5)
    assert df_res_5.iloc[0]["Grupo"] == "Duplicidade"
    assert bool(df_res_5.iloc[0]["Lançar?"]) is False
    assert "Dividido em 5 partes" in df_res_5.iloc[0]["Detalhe"]

    # Cenário B: apenas 3/5 fatias com tag -> Revisão (divisão incompleta)
    registros_3 = weblocacao_service.extrair_registros_weblocacao(_payload_real_maynah())
    page_3 = _PageMock({
        "354114": "[DIV#AC05EC|TOT:150.00|P1/5]",
        "354115": "[DIV#AC05EC|TOT:150.00|P2/5]",
        "354117": "[DIV#AC05EC|TOT:150.00|P4/5]",
    })
    resumo_3 = weblocacao_service._enriquecer_observacoes_por_codigo(page_3, registros_3, datas_alvo=["02/12/2026"])
    assert resumo_3 == {"consultados": 5, "com_obs": 3, "falhas": 0}

    df_res_3 = ofx_processor.categorizar_transacoes(df_ofx.copy(), chaves_sistema_remoto=registros_3)
    assert df_res_3.iloc[0]["Grupo"] == "Revisão"
    assert bool(df_res_3.iloc[0]["Lançar?"]) is False
    assert "3/5" in df_res_3.iloc[0]["Detalhe"]


def test_enriquecimento_falha_isolada_e_filtro_datas_alvo():
    registros = weblocacao_service.extrair_registros_weblocacao(_payload_real_maynah())
    page = _PageMock(
        mapa_notes={
            "354114": "  [DIV#AC05EC|TOT:150.00|P1/5]  ",
            "354117": "[DIV#AC05EC|TOT:150.00|P4/5]",
            "354120": "NAO DEVE SER CONSULTADO (03/12)",
            "354100": "NAO DEVE SER CONSULTADO (01/12)",
        },
        falhar_codigos={"354116"},
    )

    resumo = weblocacao_service._enriquecer_observacoes_por_codigo(page, registros, datas_alvo=["02/12/2026"])

    # Apenas os 5 códigos de 02/12/2026 foram consultados; 01/12 e 03/12 foram ignorados
    assert set(page.codigos_consultados) == {"354114", "354115", "354116", "354117", "354118"}
    assert "354120" not in page.codigos_consultados
    assert "354100" not in page.codigos_consultados

    # Falha em 354116 não impediu leitura dos demais
    assert resumo == {"consultados": 5, "com_obs": 2, "falhas": 1}
    por_cod = {r["codigo"]: r for r in registros}
    assert por_cod["354114"]["observacoes"] == "[DIV#AC05EC|TOT:150.00|P1/5]"
    assert por_cod["354117"]["observacoes"] == "[DIV#AC05EC|TOT:150.00|P4/5]"
    assert por_cod["354116"]["observacoes"] == ""
    assert por_cod["354120"]["observacoes"] == ""
    assert por_cod["354100"]["observacoes"] == ""


def test_diagnostico_fallback_excel_botao_ausente():
    class _LocatorOculto:
        @property
        def first(self):
            return self

        def is_visible(self):
            return False

    class _PageSemExcel:
        def locator(self, _sel):
            return _LocatorOculto()

    diag = {}
    res = weblocacao_service._extrair_registros_excel_charge(_PageSemExcel(), diagnostico=diag)
    assert res == []
    assert "botão Excel não encontrado" in diag.get("motivo_excel", "")
