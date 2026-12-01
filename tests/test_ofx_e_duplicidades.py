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
