import os
import json
from datetime import date

import config
import persistencia
import relatorios
import gemini_service


DRE_HTML_SINTETICO = """
<table>
<thead>
<tr><th>DRE</th><th>10/2026</th><th>%</th><th>11/2026</th><th>%</th></tr>
</thead>
<tbody>
<tr><td>(+) Faturamento Bruto</td><td>50.000,00</td><td>100%</td><td>60.000,00</td><td>100%</td></tr>
<tr><td>Locações</td><td>40.000,00</td><td>80%</td><td>45.000,00</td><td>75%</td></tr>
<tr><td>Vendas</td><td>10.000,00</td><td>20%</td><td>15.000,00</td><td>25%</td></tr>
<tr><td>(-) Despesas</td><td>30.000,00</td><td>60%</td><td>35.000,00</td><td>58%</td></tr>
<tr class="warning"><td>Produção</td><td>20.000,00</td><td>40%</td><td>22.000,00</td><td>37%</td></tr>
<tr><td>Tecido para confecção de vestido</td><td>15.000,00</td><td>30%</td><td>17.000,00</td><td>28%</td></tr>
<tr><td>Aviamentos</td><td>5.000,00</td><td>10%</td><td>5.000,00</td><td>8%</td></tr>
<tr class="warning"><td>Sócios</td><td>10.000,00</td><td>20%</td><td>13.000,00</td><td>22%</td></tr>
<tr><td>Retirada Amanda</td><td>5.000,00</td><td>10%</td><td>7.000,00</td><td>12%</td></tr>
<tr><td>Retirada Raphael</td><td>5.000,00</td><td>10%</td><td>6.000,00</td><td>10%</td></tr>
<tr><td>(=) Resultado Operacional</td><td>20.000,00</td><td>40%</td><td>25.000,00</td><td>42%</td></tr>
</tbody>
</table>
"""


def test_parse_dre_sintetico_e_consistencia_matematica():
    dados = relatorios.parse_dre_html_weblocacao(DRE_HTML_SINTETICO)
    assert dados["competencias"] == ["10/2026", "11/2026"]
    assert dados["fat"] == [50000.0, 60000.0]
    assert dados["loc"] == [40000.0, 45000.0]
    assert dados["ven"] == [10000.0, 15000.0]
    assert dados["desp"] == [30000.0, 35000.0]
    assert dados["res"] == [20000.0, 25000.0]

    for i in range(len(dados["competencias"])):
        assert abs((dados["loc"][i] + dados["ven"][i]) - dados["fat"][i]) < 0.01
        assert abs((dados["fat"][i] - dados["desp"][i]) - dados["res"][i]) < 0.01
        soma_grupos = sum(g[1][i] for g in dados["g"])
        assert abs(soma_grupos - dados["desp"][i]) < 0.01


def test_dre_e_caixa_reais_em_disco_sao_consistentes():
    if not os.path.exists(config.ARQUIVO_ULTIMO_DRE):
        return

    with open(config.ARQUIVO_ULTIMO_DRE, "r", encoding="utf-8", errors="ignore") as f:
        html_real = f.read()

    arquivos_cx = {}
    if os.path.exists(config.ARQUIVO_META_DRE):
        with open(config.ARQUIVO_META_DRE, "r", encoding="utf-8") as fm:
            meta = json.load(fm)
            arquivos_cx = meta.get("arquivos_caixa", {})

    dados = relatorios.parse_dre_html_weblocacao(html_real, arquivos_caixa_dict=arquivos_cx)
    assert len(dados["competencias"]) >= 1
    assert sum(dados["fat"]) > 0

    for i in range(len(dados["competencias"])):
        assert abs((dados["loc"][i] + dados["ven"][i]) - dados["fat"][i]) < 1.0
        assert abs((dados["fat"][i] - dados["desp"][i]) - dados["res"][i]) < 1.0

    if dados["cx"]["tem_caixa"]:
        for i in range(len(dados["competencias"])):
            cx_tot = dados["cx"]["tot"][i]
            cx_imed = dados["cx"]["imediato"][i]
            cx_cred = dados["cx"]["credito"][i]
            cx_vouch = dados["cx"].get("voucher", [0.0] * len(dados["competencias"]))[i]
            assert abs((cx_imed + cx_cred + cx_vouch) - cx_tot) < 0.05


def test_geracao_html_claro_escuro_e_escape_xss_parecer():
    dados = relatorios.parse_dre_html_weblocacao(DRE_HTML_SINTETICO)
    parecer = "### Resumo\n- **Lucro:** R$ 45.000,00 <script>alert(1)</script>"

    html_claro = relatorios.gerar_html_relatorio_claude(dados, parecer_gemini_md=parecer, tema_inicial="claro")
    html_escuro = relatorios.gerar_html_relatorio_claude(dados, parecer_gemini_md=parecer, tema_inicial="escuro")

    assert '<body class="dark">' not in html_claro
    assert '<body class="dark">' in html_escuro
    assert "<script>alert(1)</script>" not in html_claro
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_claro


def test_todos_tipos_pagamento_possuem_centro_de_custo():
    for tipo in config.TIPOS_PAGAMENTO_PADRAO:
        if tipo == "Ignorar / Não Lançar":
            continue
        cc = config.obter_centro_custo_categoria(tipo)
        assert cc in {
            "Administrativo", "Infraestrutura", "Logística",
            "Marketing", "Produção", "RH", "Sócios"
        }, f"Centro de custo inválido para '{tipo}': {cc}"


def test_memoria_historica_sem_datas_futuras_e_contexto_socios():
    mem = persistencia.carregar_memoria_historica_ia()
    hoje_iso = date.today().strftime("%Y-%m-%d")
    for ch, item in mem.get("transacoes", {}).items():
        if isinstance(item, dict) and item.get("data_iso"):
            assert item["data_iso"] <= hoje_iso, f"Lançamento futuro indevido na memória IA: {ch}"

    dados_dre = relatorios.parse_dre_html_weblocacao(DRE_HTML_SINTETICO)
    ctx = gemini_service.montar_contexto_completo_atelier(dados_dre)
    assert "Diretor Executivo Raphinha das Finanças" in ctx
    assert "Raphael Caiado" in ctx
    assert "Amanda Magalhães" in ctx
    assert "Breno Meira" in ctx
    assert "R$ [Valor]" in ctx  # Regra expressa proibindo o uso desse placeholder


def test_avatar_raphinha_e_lancamento_manual_isolado(tmp_path, monkeypatch):
    assert os.path.exists(gemini_service.CAMINHO_AVATAR_RAPHINHA)
    arq_mem_temp = tmp_path / "mem_raphinha_test.json"
    monkeypatch.setattr(persistencia, "ARQUIVO_MEMORIA_IA", str(arq_mem_temp))

    reg = persistencia.registrar_lancamento_manual_raphinha(
        data_br="01/12/26",
        nome_sistema="Retirada pessoal Raphael (em dinheiro)",
        valor=100.00,
        categoria="Retirada Raphael",
        origem="Dinheiro / Lançamento via Raphinha",
        observacao="Entrada em dinheiro fora do extrato"
    )
    assert reg["data"] == "01/12/2026"
    assert reg["competencia"] == "12/2026"
    assert reg["valor"] == 100.00
    assert reg["categoria"] == "Retirada Raphael"
    assert reg["centro_custo"] == "Sócios"

    mem_lida = persistencia.carregar_memoria_historica_ia()
    assert reg["chave"] in mem_lida["transacoes"]
