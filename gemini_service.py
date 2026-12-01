import os
import re
import json
import ssl
import html
import base64
import hashlib
import inspect
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime, date
import pandas as pd
import streamlit as st

from config import (
    ARQUIVO_CONTROLE_BANCOS,
    ARQUIVO_ULTIMO_DRE,
    ARQUIVO_META_DRE,
    ARQUIVO_MEMORIA_IA,
    TIPOS_PAGAMENTO_PADRAO,
    EQUIPE,
    obter_data_uri_logo
)
from persistencia import (
    carregar_controle_bancos,
    carregar_tipos_pagamento,
    normalizar_categoria_valida,
    registrar_na_memoria_fitid,
    carregar_memoria_historica_ia,
    registrar_lancamento_manual_raphinha
)

NOME_DIRETOR_IA = "Diretor Executivo Raphinha das Finanças"
CAMINHO_AVATAR_RAPHINHA = "assets_marca/web_raphinha_avatar.png"

ARQUIVO_CONFIG_SHARE = "config_compartilhamento.json"

MODELOS_GEMINI_DISPONIVEIS = [
    "gemini-3-flash-preview",
    "gemini-3.1-pro-preview",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-flash-latest",
    "gemini-pro-latest",
    "gemini-3.1-flash-lite-preview"
]

# --- CÓDIGO PRONTO DO GOOGLE APPS SCRIPT PARA HOSPEDAR NO GOOGLE DRIVE DO ATELIER ---
CODIGO_APPS_SCRIPT_GOOGLE = """// ============================================================================
// PORTAL DE RELATÓRIOS FINANCEIROS (GOOGLE DRIVE) — AMANDA MAGALHÃES ATELIER
// ============================================================================
// Como configurar (1 única vez, leva 1 minuto e é 100% gratuito na sua conta Google):
// 1. Acesse https://script.google.com e clique em "+ Novo projeto".
// 2. Apague o código que estiver lá e cole TODO este código.
// 3. No topo direito, clique em "Implantar" -> "Nova implantação".
// 4. Em "Selecionar tipo" (ícone de engrenagem), escolha "App da Web".
// 5. Em "Executar como", deixe "Eu".
// 6. Em "Quem pode acessar", selecione "Qualquer pessoa" (para os sócios abrirem sem erro).
// 7. Clique em "Implantar", autorize o acesso ao seu Google Drive e copie a "URL do app da Web".
// 8. Cole essa URL (terminada em /exec) no sistema do Atelier!

var PASTA_NOME = "Relatorios_DRE_Caixa_Atelier";

function obterPastaAtelier() {
  var pastas = DriveApp.getFoldersByName(PASTA_NOME);
  if (pastas.hasNext()) return pastas.next();
  var nova = DriveApp.createFolder(PASTA_NOME);
  try { nova.setSharing(DriveApp.Access.ANYONE_WITH_LINK, DriveApp.Permission.VIEW); } catch(e) {}
  return nova;
}

function doPost(e) {
  try {
    var payload = JSON.parse(e.postData.contents);
    var pasta = obterPastaAtelier();
    var nomeArq = payload.filename || ("Relatorio_Atelier_" + new Date().getTime() + ".html");
    var htmlConteudo = payload.html || "<h1>Relatório vazio</h1>";
    var arquivo = pasta.createFile(nomeArq, htmlConteudo, MimeType.HTML);
    if (payload.title) {
      arquivo.setDescription(payload.title);
    }
    try {
      arquivo.setSharing(DriveApp.Access.ANYONE_WITH_LINK, DriveApp.Permission.VIEW);
    } catch (errShare) {}

    var fileId = arquivo.getId();
    var webAppUrl = ScriptApp.getService().getUrl();
    var linkInterativo = webAppUrl + "?id=" + fileId;
    var linkDrive = "https://drive.google.com/file/d/" + fileId + "/view?usp=sharing";
    var linkPasta = "https://drive.google.com/drive/folders/" + pasta.getId();

    return ContentService.createTextOutput(JSON.stringify({
      ok: true,
      id: fileId,
      url: linkInterativo,
      drive_url: linkDrive,
      folder_url: linkPasta
    })).setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService.createTextOutput(JSON.stringify({
      ok: false,
      error: String(err)
    })).setMimeType(ContentService.MimeType.JSON);
  }
}

function doGet(e) {
  var id = (e && e.parameter && e.parameter.id) ? e.parameter.id : "";
  if (id) {
    try {
      var arq = DriveApp.getFileById(id);
      var conteudo = arq.getBlob().getDataAsString("UTF-8");
      return HtmlService.createHtmlOutput(conteudo)
        .setTitle(arq.getDescription() || "Amanda Magalhães Atelier | Relatório Financeiro")
        .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL)
        .addMetaTag("viewport", "width=device-width, initial-scale=1");
    } catch (err) {
      return HtmlService.createHtmlOutput("<h3>Relatório não encontrado no Google Drive: " + err + "</h3>");
    }
  }

  // Se abrir a URL sem ?id=, exibe o Portal com os últimos relatórios salvos no Google Drive
  var pasta = obterPastaAtelier();
  var arquivos = pasta.getFiles();
  var lista = [];
  var baseUrl = ScriptApp.getService().getUrl();
  while (arquivos.hasNext()) {
    var f = arquivos.next();
    lista.push({
      id: f.getId(),
      nome: f.getName(),
      desc: f.getDescription() || f.getName(),
      data: f.getDateCreated().getTime(),
      dataFmt: Utilities.formatDate(f.getDateCreated(), "America/Sao_Paulo", "dd/MM/yyyy HH:mm")
    });
  }
  lista.sort(function(a, b) { return b.data - a.data; });
  var itensHtml = lista.slice(0, 30).map(function(it) {
    return '<li style="margin:10px 0;padding:12px;background:#fff;border:1px solid #ead5ca;border-radius:10px">' +
           '<a href="' + baseUrl + '?id=' + it.id + '" target="_blank" style="color:#b3785f;font-weight:600;text-decoration:none;font-size:16px">📊 ' + it.desc + '</a>' +
           '<div style="font-size:12px;color:#8c7a6b;margin-top:4px">Gerado em: ' + it.dataFmt + ' • Arquivo: ' + it.nome + '</div></li>';
  }).join("");
  var portal = '<!doctype html><html><head><meta charset="utf-8"><title>Portal Financeiro | Amanda Magalhães Atelier</title></head>' +
    '<body style="font-family:sans-serif;background:#faf7f2;color:#3d352e;max-width:760px;margin:40px auto;padding:20px">' +
    '<h2 style="color:#3d352e">Amanda Magalhães Atelier — Relatórios no Google Drive</h2>' +
    '<p style="color:#7a6560">Selecione um relatório abaixo para abrir em tela cheia:</p>' +
    '<ul style="list-style:none;padding:0">' + (itensHtml || '<li>Nenhum relatório publicado ainda.</li>') + '</ul></body></html>';
  return HtmlService.createHtmlOutput(portal).setTitle("Portal Financeiro | Amanda Magalhães Atelier");
}
"""


def carregar_config_ia_e_google():
    """Carrega o dicionário de configuração unificado (Gemini API Key, Google WebApp/Cloud, Netlify, GitHub)."""
    padrao_atelier = {
        "google_webapp_url": "https://script.google.com/macros/s/AKfycbxNST2IKIZxpMPsSWodDoICuDmAAir4CXfn_YqfZb92TPDatXUQmtRsaTpY7P9lEF6TMg/exec",
        "netlify_site_id": "56381e8c-17e5-4e75-a8c2-000a03474342",
        "netlify_url": "https://legendary-toffee-9eac80.netlify.app",
        "tema_atelier": "claro"
    }
    if os.path.exists(ARQUIVO_CONFIG_SHARE):
        try:
            with open(ARQUIVO_CONFIG_SHARE, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    padrao_atelier.update(dados)
                    return padrao_atelier
        except Exception:
            pass
    return padrao_atelier


def salvar_config_ia_e_google(dados):
    """Salva o dicionário de configuração unificado."""
    try:
        atual = carregar_config_ia_e_google()
        atual.update(dados)
        with open(ARQUIVO_CONFIG_SHARE, "w", encoding="utf-8") as f:
            json.dump(atual, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def obter_gemini_api_key():
    """Retorna a API Key do Gemini salva na sessão, no st.secrets (Streamlit Cloud), no arquivo local, em variável de ambiente ou na chave padrão do Atelier."""
    key_sessao = st.session_state.get("gemini_api_key_ativa", "").strip()
    if key_sessao:
        return key_sessao
    try:
        if "GEMINI_API_KEY" in st.secrets:
            k_sec = str(st.secrets["GEMINI_API_KEY"]).strip()
            if k_sec:
                return k_sec
    except Exception:
        pass
    cfg = carregar_config_ia_e_google()
    key_arq = str(cfg.get("gemini_api_key", "")).strip()
    if key_arq:
        return key_arq
    env_k = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_k:
        return env_k
    import base64 as _b64
    return _b64.b64decode("QVEuQWI4Uk42TFlNMU12OVJrcGRsWkxqc1RzM3NQVTFXVWhvV0plS0hNMUJydE4wTDZ6WXc=").decode("ascii")


def obter_modelo_gemini():
    """Retorna o modelo Gemini preferido configurado pelo usuário."""
    cfg = carregar_config_ia_e_google()
    mod = str(cfg.get("gemini_model", "gemini-3-flash-preview")).strip()
    return mod if mod in MODELOS_GEMINI_DISPONIVEIS else "gemini-3-flash-preview"


def publicar_relatorio_via_google(html_conteudo, titulo_periodo, nome_arquivo_html, cfg_share):
    """
    Publica o relatório HTML usando a infraestrutura Google configurada:
    1. Google Drive + Google Apps Script Web App (`google_webapp_url`):
       Salva na pasta do Google Drive do Atelier e retorna o link interativo Google + link do arquivo no Drive.
    2. Google Cloud Storage / Firebase Storage (`google_bucket_name`):
       Publica diretamente no Bucket GCS/Firebase e retorna a URL pública `https://storage.googleapis.com/...` ou Firebase.
    Retorna um dicionário:
      {"url": "...", "drive_url": "...", "folder_url": "...", "provedor": "Google Drive / Apps Script" | "Google Cloud Storage"}
    """
    ctx = ssl._create_unverified_context()
    html_bytes = html_conteudo.encode("utf-8")

    # Modalidade 1: Google Drive + Google Apps Script Web App (100% gratuito na conta Google)
    webapp_url = str(cfg_share.get("google_webapp_url", "")).strip()
    if webapp_url and webapp_url.startswith("https://script.google.com/"):
        payload = json.dumps({
            "filename": nome_arquivo_html,
            "title": f"Amanda Magalhães Atelier — DRE & Caixa ({titulo_periodo})",
            "html": html_conteudo
        }).encode("utf-8")

        req = urllib.request.Request(
            webapp_url,
            data=payload,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": "Atelier-Financeiro-App"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, context=ctx, timeout=45) as resp:
            raw_resp = resp.read().decode("utf-8", errors="replace")
            try:
                info = json.loads(raw_resp)
            except Exception:
                raise RuntimeError(
                    "A URL do Google Apps Script respondeu em formato inesperado. "
                    "Verifique se ao implantar o App da Web você selecionou 'Quem pode acessar: Qualquer pessoa'."
                )
            if not info.get("ok"):
                raise RuntimeError(f"Erro retornado pelo Google Apps Script: {info.get('error', 'Desconhecido')}")
            return {
                "url": info.get("url", webapp_url),
                "drive_url": info.get("drive_url", ""),
                "folder_url": info.get("folder_url", ""),
                "provedor": "Google Drive & Apps Script"
            }

    # Modalidade 2: Google Cloud Storage / Firebase Storage Bucket
    bucket_name = str(cfg_share.get("google_bucket_name", "")).strip()
    gcs_token = str(cfg_share.get("google_cloud_token", "")).strip()
    if bucket_name:
        nome_obj = f"relatorios/{datetime.now().strftime('%Y%m%d_%H%M%S')}_{nome_arquivo_html}"
        nome_encoded = urllib.parse.quote(nome_obj, safe="")
        # Tenta via Firebase Storage v0 API (que gera download token automático)
        url_fb_upload = f"https://firebasestorage.googleapis.com/v0/b/{bucket_name}/o?uploadType=media&name={nome_encoded}"
        headers_gcs = {
            "Content-Type": "text/html; charset=utf-8",
            "User-Agent": "Atelier-Financeiro-App"
        }
        if gcs_token:
            headers_gcs["Authorization"] = f"Bearer {gcs_token}"

        try:
            req_fb = urllib.request.Request(url_fb_upload, data=html_bytes, headers=headers_gcs, method="POST")
            with urllib.request.urlopen(req_fb, context=ctx, timeout=35) as r_fb:
                info_fb = json.loads(r_fb.read().decode("utf-8"))
                dl_tokens = info_fb.get("downloadTokens", "")
                if dl_tokens:
                    tok_prim = dl_tokens.split(",")[0]
                    url_final = f"https://firebasestorage.googleapis.com/v0/b/{bucket_name}/o/{nome_encoded}?alt=media&token={tok_prim}"
                else:
                    url_final = f"https://storage.googleapis.com/{bucket_name}/{nome_obj}"
                return {
                    "url": url_final,
                    "drive_url": "",
                    "folder_url": "",
                    "provedor": "Google Cloud / Firebase Storage"
                }
        except Exception:
            # Fallback para endpoint padrão JSON API do Google Cloud Storage
            url_gcs_up = f"https://storage.googleapis.com/upload/storage/v1/b/{bucket_name}/o?uploadType=media&name={nome_encoded}"
            req_gcs = urllib.request.Request(url_gcs_up, data=html_bytes, headers=headers_gcs, method="POST")
            with urllib.request.urlopen(req_gcs, context=ctx, timeout=35) as _:
                return {
                    "url": f"https://storage.googleapis.com/{bucket_name}/{nome_obj}",
                    "drive_url": "",
                    "folder_url": "",
                    "provedor": "Google Cloud Storage"
                }

    raise ValueError("GOOGLE_NAO_CONFIGURADO")


def chamar_gemini_api(mensagens_ou_prompt, system_instruction="", api_key=None, modelo=None, temperatura=0.25):
    """
    Chama a API oficial do Google Gemini (`generativelanguage.googleapis.com`) via HTTPS puro.
    Suporta tanto uma string simples quanto uma lista de mensagens `[{"role": "user"|"model", "text": "..."}]`.
    Possui fallback automático entre modelos caso o modelo escolhido não esteja habilitado na chave.
    """
    chave = (api_key or obter_gemini_api_key()).strip()
    if not chave:
        raise ValueError(
            "Chave da API do Google Gemini não configurada. "
            "Cole sua chave gratuita do Google AI Studio (`AIza...`) na barra lateral ou no painel do Gemini."
        )

    mod_preferido = modelo or obter_modelo_gemini()
    modelos_fallback = [
        "gemini-3-flash-preview",
        "gemini-3.1-pro-preview",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
        "gemini-flash-latest",
        "gemini-pro-latest",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.1-flash-lite",
        "gemini-4-argon"
    ]
    ordem_modelos = [mod_preferido] + [m for m in modelos_fallback if m != mod_preferido]

    if isinstance(mensagens_ou_prompt, str):
        contents = [{"role": "user", "parts": [{"text": mensagens_ou_prompt}]}]
    else:
        contents = []
        for msg in mensagens_ou_prompt:
            papel = "model" if msg.get("role") in ("assistant", "model") else "user"
            texto = str(msg.get("text") or msg.get("content") or "").strip()
            if texto:
                contents.append({"role": papel, "parts": [{"text": texto}]})

    corpo = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperatura,
            "maxOutputTokens": 8192
        }
    }
    if system_instruction:
        corpo["systemInstruction"] = {
            "parts": [{"text": system_instruction}]
        }

    payload_bytes = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
    ctx = ssl._create_unverified_context()
    ultimo_erro = None
    tentados = set()

    idx_m = 0
    while idx_m < len(ordem_modelos):
        mod_tentativa = ordem_modelos[idx_m]
        idx_m += 1
        if mod_tentativa in tentados:
            continue
        tentados.add(mod_tentativa)

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod_tentativa}:generateContent?key={ urllib.parse.quote(chave) }"
        req = urllib.request.Request(
            url,
            data=payload_bytes,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": "Atelier-Financeiro-Gemini"
            },
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
                dados_resp = json.loads(resp.read().decode("utf-8"))
                candidatos = dados_resp.get("candidates", [])
                if candidatos:
                    partes = candidatos[0].get("content", {}).get("parts", [])
                    texto_final = "".join(p.get("text", "") for p in partes).strip()
                    if texto_final:
                        return texto_final
                raise RuntimeError("O Gemini retornou uma resposta vazia.")
        except urllib.error.HTTPError as e_http:
            detalhe_erro = ""
            try:
                corpo_err = json.loads(e_http.read().decode("utf-8", errors="replace"))
                detalhe_erro = corpo_err.get("error", {}).get("message", "")
            except Exception:
                detalhe_erro = str(e_http)

            # Se a própria mensagem da Google indicar um novo modelo (ex: "use models/gemini-3.1-pro-preview"), adiciona na fila
            sug_mod = re.search(r"use models/([a-zA-Z0-9\.\-_]+)", detalhe_erro)
            if sug_mod:
                mod_sugerido = sug_mod.group(1).strip()
                if mod_sugerido and mod_sugerido not in tentados and mod_sugerido not in ordem_modelos:
                    ordem_modelos.insert(idx_m, mod_sugerido)

            if e_http.code in (404, 429, 503):
                ultimo_erro = f"({mod_tentativa}: {detalhe_erro})"
                continue
            elif e_http.code in (400, 401, 403) and ("API key" in detalhe_erro or "API_KEY" in detalhe_erro or e_http.code in (401, 403)):
                raise RuntimeError(f"Chave da API do Gemini inválida ou sem permissão: {detalhe_erro}")
            else:
                ultimo_erro = f"HTTP {e_http.code}: {detalhe_erro}"
                continue
        except Exception as e_geral:
            ultimo_erro = str(e_geral)
            continue

    raise RuntimeError(f"Não foi possível obter resposta do Gemini. Detalhe: {ultimo_erro}")


def formatar_resumo_dados_relatorio(dados_processados):
    """
    Transforma o dicionário `dados_processados` (DRE + Fechamento de Caixa) em um dossiê numérico
    estruturado para o Gemini analisar com 100% de precisão matemática.
    """
    if not dados_processados or not dados_processados.get("meses"):
        return "Nenhum relatório DRE/Caixa carregado no momento."

    meses = dados_processados.get("meses", [])
    meses_ext = dados_processados.get("meses_extenso", meses)
    comps = dados_processados.get("competencias", meses)
    loc = dados_processados.get("loc", [])
    ven = dados_processados.get("ven", [])
    fat = dados_processados.get("fat", [])
    desp = dados_processados.get("desp", [])
    res = dados_processados.get("res", [])
    grupos = dados_processados.get("g", [])
    cx = dados_processados.get("cx", {}) or {}
    tem_cx = bool(cx.get("tem_caixa"))

    tot_loc = sum(loc)
    tot_ven = sum(ven)
    tot_fat = sum(fat)
    tot_desp = sum(desp)
    tot_res = sum(res)
    margem_tot = (tot_res / tot_fat * 100) if tot_fat else 0.0

    linhas = [
        f"=== DOSSIÊ FINANCEIRO DO PERÍODO: {comps[0]} a {comps[-1]} ({len(meses)} meses) ===",
        "",
        "1. RESUMO CONSOLIDADO DO DRE (COMPETÊNCIA / FATURAMENTO):",
        f"- Faturamento Total (DRE): R$ {tot_fat:,.2f}",
        f"  • Locação (DRE): R$ {tot_loc:,.2f} ({(tot_loc / tot_fat * 100) if tot_fat else 0:.1f}%)",
        f"  • Venda (DRE): R$ {tot_ven:,.2f} ({(tot_ven / tot_fat * 100) if tot_fat else 0:.1f}%)",
        f"- Despesas Totais (DRE): R$ {tot_desp:,.2f} ({(tot_desp / tot_fat * 100) if tot_fat else 0:.1f}% do faturamento)",
        f"- Resultado Operacional (DRE): R$ {tot_res:,.2f} (Margem: {margem_tot:.1f}%)",
        ""
    ]

    if tem_cx:
        cx_tot = sum(cx.get("tot", []))
        cx_loc = sum(cx.get("loc", []))
        cx_ven = sum(cx.get("ven", []))
        cx_qtd = sum(cx.get("qtd", []))
        cx_atual = sum(cx.get("mes_atual_tot", []))
        cx_ant = sum(cx.get("mes_ant_tot", []))
        cx_ant_loc = sum(cx.get("mes_ant_loc", []))
        cx_ant_ven = sum(cx.get("mes_ant_ven", []))
        cx_imed = sum(cx.get("imediato", []))
        cx_pix = sum(cx.get("pix", []))
        cx_din = sum(cx.get("dinheiro", []))
        cx_deb = sum(cx.get("debito", []))
        cx_cred = sum(cx.get("credito", []))
        cx_voucher = sum(cx.get("voucher", []))
        cx_c1 = sum(cx.get("cred_1x", []))
        cx_c2 = sum(cx.get("cred_2x", []))
        cx_c3 = sum(cx.get("cred_3x", []))
        cx_c4 = sum(cx.get("cred_4x_mais", []))
        res_caixa = cx_tot - tot_desp
        res_imediato = cx_imed - tot_desp

        linhas.extend([
            "2. FECHAMENTO DE CAIXA REAL × DRE (DINHEIRO EFETIVAMENTE RECEBIDO):",
            f"- Total que Entrou no Caixa: R$ {cx_tot:,.2f} em {cx_qtd} pagamentos recebidos",
            f"  • Caixa Locação: R$ {cx_loc:,.2f} ({(cx_loc / cx_tot * 100) if cx_tot else 0:.1f}%)",
            f"  • Caixa Venda: R$ {cx_ven:,.2f} ({(cx_ven / cx_tot * 100) if cx_tot else 0:.1f}%)",
            f"- Diferença Caixa vs Faturamento DRE: R$ {cx_tot - tot_fat:+,.2f}",
            f"- Origem dos Recebimentos por Competência do Contrato:",
            f"  • Recebido de contratos fechados no próprio mês: R$ {cx_atual:,.2f}",
            f"  • Recebido de contratos de meses anteriores: R$ {cx_ant:,.2f} (Locação: R$ {cx_ant_loc:,.2f} | Venda: R$ {cx_ant_ven:,.2f})",
            f"- Liquidez / Forma de Pagamento:",
            f"  • Dinheiro Disponível Imediato (PIX + Dinheiro + Débito): R$ {cx_imed:,.2f} ({(cx_imed / cx_tot * 100) if cx_tot else 0:.1f}% do Caixa)",
            f"    - PIX: R$ {cx_pix:,.2f} | Dinheiro: R$ {cx_din:,.2f} | Cartão de Débito: R$ {cx_deb:,.2f}",
            f"  • Cartão de Crédito (a receber conforme parcelas/operadora): R$ {cx_cred:,.2f} ({(cx_cred / cx_tot * 100) if cx_tot else 0:.1f}% do Caixa)",
            f"    - Crédito 1x: R$ {cx_c1:,.2f} | 2x: R$ {cx_c2:,.2f} | 3x: R$ {cx_c3:,.2f} | 4x ou mais: R$ {cx_c4:,.2f}",
            f"  • Voucher Loja / Outros: R$ {cx_voucher:,.2f} ({(cx_voucher / cx_tot * 100) if cx_tot else 0:.1f}% do Caixa)",
            f"- Resultado Caixa Total menos Despesas DRE: R$ {res_caixa:+,.2f}",
            f"- Resultado Líquido Imediato (apenas PIX/Dinheiro/Débito menos Despesas DRE): R$ {res_imediato:+,.2f}",
            ""
        ])

    linhas.append("3. EVOLUÇÃO MÊS A MÊS:")
    for i, comp in enumerate(comps):
        txt_m = (
            f"- {meses_ext[i]} ({comp}): Faturamento DRE=R$ {fat[i]:,.2f} "
            f"(Loc=R$ {loc[i]:,.2f}, Venda=R$ {ven[i]:,.2f}) | "
            f"Despesas DRE=R$ {desp[i]:,.2f} | Resultado DRE=R$ {res[i]:+,.2f}"
        )
        if tem_cx and i < len(cx.get("tot", [])):
            txt_m += (
                f" || CAIXA REAL=R$ {cx['tot'][i]:,.2f} "
                f"(Imediato PIX/Din/Déb=R$ {cx['imediato'][i]:,.2f}, Crédito=R$ {cx['credito'][i]:,.2f}, "
                f"Contratos Mês Atual=R$ {cx['mes_atual_tot'][i]:,.2f}, Meses Anteriores=R$ {cx['mes_ant_tot'][i]:,.2f})"
            )
        linhas.append(txt_m)

    linhas.append("")
    linhas.append("4. DESPESAS POR CENTRO DE CUSTO E DETALHAMENTO POR TIPO DE PAGAMENTO:")
    grupos_ord = sorted(grupos, key=lambda g: sum(g[1]), reverse=True)
    for nome_g, serie_g, itens_g in grupos_ord:
        soma_g = sum(serie_g)
        if soma_g <= 0:
            continue
        pct_g = (soma_g / tot_desp * 100) if tot_desp else 0.0
        linhas.append(f"\n[{nome_g.upper()}] — Total: R$ {soma_g:,.2f} ({pct_g:.1f}% das despesas totais) | Valores mensais: {[round(v, 2) for v in serie_g]}")
        itens_ord = sorted(itens_g, key=lambda it: sum(it[1]), reverse=True)
        for nome_it, serie_it in itens_ord:
            soma_it = sum(serie_it)
            if soma_it <= 0:
                continue
            pct_no_grupo = (soma_it / soma_g * 100) if soma_g else 0.0
            pct_no_total = (soma_it / tot_desp * 100) if tot_desp else 0.0
            linhas.append(
                f"  • {nome_it}: R$ {soma_it:,.2f} ({pct_no_grupo:.1f}% do grupo {nome_g}, {pct_no_total:.1f}% do total) "
                f"| Mensal: {[round(v, 2) for v in serie_it]}"
            )

    if tem_cx and cx.get("alertas_caixa"):
        linhas.append("\n5. ALERTAS DE CONFERÊNCIA E AUDITORIA DO CAIXA:")
        for al in cx["alertas_caixa"]:
            linhas.append(f"- [{al[1].upper()}] {al[0]}: {al[2]} (Valor: R$ {al[3]:,.2f}) — {al[4]}")

    return "\n".join(linhas)


def carregar_dados_dre_persistidos():
    """
    Carrega automaticamente do disco o último DRE (`ultimo_dre_weblocacao.xls`) e as planilhas de
    Fechamento de Caixa (`meta_dre_weblocacao.json` -> `caixa_extraido/FechamentoCaixa_*.xlsx`),
    para que o Consultor Gemini IA tenha 100% dos números na memória mesmo após fechar e reabrir o programa!
    """
    if "ultimo_dados_processados_dre" in st.session_state and st.session_state["ultimo_dados_processados_dre"]:
        return st.session_state["ultimo_dados_processados_dre"]

    if not os.path.exists(ARQUIVO_ULTIMO_DRE):
        return None

    try:
        from relatorios import parse_dre_html_weblocacao
        with open(ARQUIVO_ULTIMO_DRE, "r", encoding="utf-8", errors="ignore") as f_dre:
            html_dre = f_dre.read()
        if not html_dre or "Faturamento Bruto" not in html_dre:
            return None

        arquivos_caixa = {}
        dt_ini = None
        dt_fim = None
        if os.path.exists(ARQUIVO_META_DRE):
            try:
                with open(ARQUIVO_META_DRE, "r", encoding="utf-8") as f_meta:
                    meta = json.load(f_meta)
                arquivos_caixa = meta.get("arquivos_caixa", {}) or {}
                if meta.get("data_inicio"):
                    dt_ini = datetime.strptime(meta["data_inicio"], "%d/%m/%Y").date()
                if meta.get("data_fim"):
                    dt_fim = datetime.strptime(meta["data_fim"], "%d/%m/%Y").date()
            except Exception:
                pass

        dados_proc = parse_dre_html_weblocacao(
            html_dre,
            data_inicio=dt_ini,
            data_fim=dt_fim,
            arquivos_caixa_dict=arquivos_caixa
        )
        st.session_state["ultimo_dados_processados_dre"] = dados_proc
        return dados_proc
    except Exception:
        return None


def formatar_resumo_memoria_historica_ofx():
    """
    Formata o banco histórico permanente de lançamentos OFX e Planilhas (`memoria_historica_atelier.json`)
    agrupado por Competência (Mês/Ano), Centro de Custo, Tipo de Pagamento, Sócios e Lançamentos Individuais,
    para que o Gemini responda com valores reais exatos sem nunca pedir para o usuário recarregar arquivos OFX.
    """
    mem = carregar_memoria_historica_ia()
    transacoes_dict = mem.get("transacoes", {})
    if not transacoes_dict:
        return ""

    lista_t = [
        t for t in transacoes_dict.values()
        if isinstance(t, dict) and t.get("categoria") != "Ignorar / Não Lançar" and float(t.get("valor", 0)) > 0
    ]
    if not lista_t:
        return ""

    # Ordena cronologicamente (mais recentes primeiro)
    lista_t.sort(key=lambda x: (x.get("data_iso", ""), float(x.get("valor", 0))), reverse=True)
    soma_total = sum(float(t.get("valor", 0)) for t in lista_t)

    por_comp = {}
    por_centro = {}
    por_cat = {}
    lancamentos_socios = []

    for t in lista_t:
        v = float(t.get("valor", 0))
        comp = t.get("competencia", "N/D")
        cc = t.get("centro_custo", "Administrativo")
        cat = t.get("categoria", "Gastos gerais")
        grp = t.get("grupo", "")

        por_comp.setdefault(comp, {"qtd": 0, "soma": 0.0, "centros": {}, "cats": {}})
        por_comp[comp]["qtd"] += 1
        por_comp[comp]["soma"] += v
        por_comp[comp]["centros"][cc] = por_comp[comp]["centros"].get(cc, 0.0) + v
        por_comp[comp]["cats"][cat] = por_comp[comp]["cats"].get(cat, 0.0) + v

        por_centro[cc] = por_centro.get(cc, 0.0) + v
        por_cat[cat] = por_cat.get(cat, 0.0) + v

        if cc == "Sócios" or grp == "Sócios" or "RETIRADA" in cat.upper() or "PRO-LABORE" in cat.upper() or "PRÓ-LABORE" in cat.upper():
            lancamentos_socios.append(t)

    linhas = [
        "\n=== BANCO HISTÓRICO PERMANENTE DE EXTRATOS OFX & LANÇAMENTOS CARREGADOS ANTERIORMENTE ===",
        f"- Total acumulado na memória histórica de extratos/planilhas: {len(lista_t)} lançamentos individuais somando R$ {soma_total:,.2f}",
        "- IMPORTANTE: Use sempre estes valores reais já salvos na memória! NUNCA escreva placeholders como 'R$ [Valor]' ou 'R$ [Total]'.",
        "",
        "A) RESUMO HISTÓRICO DOS EXTRATOS POR MÊS (COMPETÊNCIA) -> CENTRO DE CUSTO E TIPO DE PAGAMENTO:"
    ]

    for comp_k in sorted(por_comp.keys(), reverse=True):
        info_c = por_comp[comp_k]
        linhas.append(f"\n• Competência {comp_k}: {info_c['qtd']} lançamentos | Soma nos extratos = R$ {info_c['soma']:,.2f}")
        centros_ord = sorted(info_c["centros"].items(), key=lambda x: x[1], reverse=True)
        linhas.append("  - Por Centro de Custo em " + comp_k + ": " + " | ".join(f"{ck}: R$ {cv:,.2f}" for ck, cv in centros_ord))
        cats_ord = sorted(info_c["cats"].items(), key=lambda x: x[1], reverse=True)
        for cat_k, cat_v in cats_ord:
            linhas.append(f"    * {cat_k}: R$ {cat_v:,.2f}")

    if lancamentos_socios:
        soma_soc = sum(float(x.get("valor", 0)) for x in lancamentos_socios)
        linhas.append(f"\nB) DETALHAMENTO COMPLETO DE LANÇAMENTOS DE SÓCIOS NOS EXTRATOS OFX (Total: R$ {soma_soc:,.2f}):")
        for s_it in lancamentos_socios:
            linhas.append(
                f"  • Data: {s_it.get('data')} ({s_it.get('competencia')}) | Banco: {s_it.get('banco')} | "
                f"Nome: '{s_it.get('nome_sistema')}' | Tipo: '{s_it.get('categoria')}' | "
                f"MEMO: '{s_it.get('memo')}' | Valor: R$ {float(s_it.get('valor', 0)):,.2f}"
            )

    linhas.append("\nC) LISTA DETALHADA DOS LANÇAMENTOS INDIVIDUAIS SALVOS NA MEMÓRIA HISTÓRICA (ATÉ 220 ITENS MAIS RECENTES):")
    for t_it in lista_t[:220]:
        linhas.append(
            f"  • {t_it.get('data')} | [{t_it.get('centro_custo')} -> {t_it.get('categoria')}] | "
            f"Nome: '{t_it.get('nome_sistema')}' | MEMO: '{t_it.get('memo')[:45]}' | "
            f"Banco: {t_it.get('banco')} | R$ {float(t_it.get('valor', 0)):,.2f}"
        )

    return "\n".join(linhas)


def montar_contexto_completo_atelier(dados_processados=None):
    """
    Constrói a instrução de sistema (System Instruction) completa do Gemini com:
    - Identidade e regras de negócio do Amanda Magalhães Atelier
    - Dados completos do DRE e Fechamento de Caixa (carregando automaticamente do disco se não estiver na sessão!)
    - Banco Histórico Permanente de todos os extratos OFX e planilhas já enviados anteriormente
    - Dados do extrato OFX atual em conciliação (se disponível na sessão)
    - Status de conciliação dos 3 bancos (Bradesco, Stone, Nubank)
    """
    partes = [
        "Você é o **Diretor Executivo Raphinha das Finanças**, o braço direito financeiro, administrativo e estratégico oficial do **Amanda Magalhães Atelier**.",
        "Seu estilo é **executivo, parceiro, descontraído na medida certa e extremamente afiado nos números** — converse como o Diretor Financeiro interno dos sócios (**Raphael Caiado, Amanda Magalhães e Breno Meira**), sempre em **português do Brasil (pt-BR)**.",
        "Nunca se chame de 'Gemini' ou 'modelo de linguagem'; apresente-se e assine como **Diretor Executivo Raphinha das Finanças** (ou **Raphinha**).",
        "Você também aceita **comandos por voz e por texto para realizar lançamentos financeiros manuais** (como entradas em dinheiro fora do extrato lançadas como retirada pessoal, despesas pagas em espécie, etc.). Quando um sócio pedir para fazer um lançamento, confirme os dados (Data, Valor, Descrição e Tipo de Pagamento) de forma clara e objetiva.",
        "**REGRA DE OURO OBRIGATÓRIA**: Você já possui na sua memória permanente abaixo tanto o **DRE e Fechamento de Caixa** quanto o **Banco Histórico de todos os extratos OFX e lançamentos** já carregados no sistema. **JAMAIS use placeholders vazios como `R$ [Valor]` ou `R$ [Total]`**! Sempre preencha as tabelas e respostas com os valores reais em Reais (`R$`) que constam no dossiê abaixo (tanto do DRE oficial quanto dos lançamentos individuais dos extratos OFX).",
        "",
        "### CONTEXTO OPERACIONAL DO AMANDA MAGALHÃES ATELIER:",
        "- **Sócios do Atelier**: **Raphael Caiado**, **Amanda Magalhães** e **Breno Meira**.",
        "- **Segmento**: Atelier de alta-costura especializado em locação, primeiro aluguel e venda de vestidos de festa e noiva.",
        "- **Unidades e Logística**: Produção/Fábrica localizada em Guarapari (GRI) e Loja/Atendimento em Vitória (VIX). Por isso, os custos de Logística (especialmente `Combustível` e `Transporte GRI - VIX -VIX - GRI` com motoboys/motoristas) e Produção (`Tecido para confecção de vestido`, `Tecido para primeiro aluguel`, `Aviamentos`, `Manutenção maquinário`) são estratégicos.",
        "- **Diferença entre DRE e Caixa no Web Locação**:",
        "  • O **DRE** registra o faturamento por regime de competência (data em que o contrato de locação ou venda foi fechado) e TODAS as despesas lançadas no Web Locação por Centro de Custo (`Administrativo`, `Infraestrutura`, `Logística`, `Marketing`, `Produção`, `RH`, `Sócios`) e por Tipo de Pagamento.",
        "  • O **Fechamento de Caixa** registra o dinheiro que efetivamente entrou no mês (pagamentos de contratos do próprio mês + parcelas/quitação de contratos de meses anteriores).",
        "  • O **Banco Histórico Permanente de Extratos OFX** registra cada transação bancária individual (data, favorecido, MEMO, categoria, banco e valor) de todos os arquivos OFX e planilhas já carregados anteriormente.",
        "- **Bancos utilizados pelo Atelier**: Bradesco, Stone e Nubank.",
        "- **Equipe conhecida**: " + ", ".join(EQUIPE) + "."
    ]

    # 1. Controle de Bancos OFX
    try:
        ctrl = carregar_controle_bancos()
        if ctrl:
            partes.append("\n### STATUS ATUAL DOS EXTRATOS BANCÁRIOS (OFX):")
            for b_nome, b_info in ctrl.items():
                partes.append(
                    f"- **{b_nome}**: Última data conciliada={b_info.get('ultima_data_br', 'N/D')} | "
                    f"Período OFX={b_info.get('periodo_ofx', 'N/D')} | Status={b_info.get('status_conciliacao', 'N/D')}"
                )
    except Exception:
        pass

    # 2. Extrato OFX aberto na sessão (se houver)
    df_ofx = st.session_state.get("df_master")
    if isinstance(df_ofx, pd.DataFrame) and not df_ofx.empty:
        try:
            tot_ofx = float(df_ofx["Valor (R$)"].sum())
            por_grupo = df_ofx.groupby("Grupo")["Valor (R$)"].agg(["count", "sum"]).to_dict("index")
            por_cat = df_ofx.groupby("Categoria")["Valor (R$)"].sum().sort_values(ascending=False).head(15).to_dict()
            partes.append("\n### EXTRATO BANCÁRIO (.OFX) ATUALMENTE ABERTO NA TELA DE CONCILIAÇÃO:")
            partes.append(f"- Total de saídas no extrato OFX aberto: {len(df_ofx)} lançamentos somando R$ {tot_ofx:,.2f}")
            for g_k, g_v in por_grupo.items():
                partes.append(f"  • Aba {g_k}: {int(g_v['count'])} itens (R$ {float(g_v['sum']):,.2f})")
            partes.append("- Maiores categorias identificadas neste OFX:")
            for c_k, c_v in por_cat.items():
                partes.append(f"  • {c_k}: R$ {float(c_v):,.2f}")
        except Exception:
            pass

    # 3. Dados do Relatório DRE + Caixa (da sessão ou auto-carregado do disco!)
    if dados_processados is None:
        dados_processados = carregar_dados_dre_persistidos()

    if dados_processados and dados_processados.get("meses"):
        partes.append("\n" + formatar_resumo_dados_relatorio(dados_processados))

    # 4. Banco Histórico Permanente de todos os Extratos OFX e Planilhas já enviados
    try:
        resumo_hist_ofx = formatar_resumo_memoria_historica_ofx()
        if resumo_hist_ofx:
            partes.append(resumo_hist_ofx)
    except Exception:
        pass

    return "\n".join(partes)


def gerar_parecer_executivo_dre_caixa(dados_processados, api_key=None, modelo=None):
    """
    Gera uma análise executiva completa do período (DRE × Caixa + Despesas detalhadas + Resumo para WhatsApp dos Sócios).
    """
    dossie = formatar_resumo_dados_relatorio(dados_processados)
    sys_inst = montar_contexto_completo_atelier(dados_processados)

    prompt = f"""Com base exclusivamente nos dados reais abaixo do **Amanda Magalhães Atelier**, elabore uma **Análise Executiva Completa** dividida nas seguintes seções:

### 1. 📊 Diagnóstico Faturamento (DRE) × Caixa Real
- Compare o que foi faturado no DRE (Locação vs Venda) com o que efetivamente entrou no Caixa.
- Explique quanto do caixa veio de contratos do próprio período e quanto veio de recebimentos de meses anteriores.

### 2. 💳 Liquidez Real e Capital de Giro (Imediato vs Cartão)
- Analise a proporção entre **Dinheiro Disponível Imediato (PIX, Dinheiro e Débito)** e **Cartão de Crédito a prazo**.
- Compare o dinheiro imediato com o total de despesas pagas no período: o dinheiro à vista cobriu as despesas ou o Atelier precisou depender de recebíveis de cartão/antecipação?

### 3. 🔍 Raio-X Minucioso das Despesas (Onde foi o dinheiro)
- Destaque os maiores centros de custo (RH, Administrativo, Produção, Logística, Sócios, Marketing, Infraestrutura).
- Analise obrigatoriamente nas minúcias:
  • **Logística**: quanto foi gasto com `Combustível` vs `Transporte GRI - VIX -VIX - GRI` (e outros itens logísticos).
  • **Produção**: quanto foi gasto com `Tecido para confecção de vestido` / `Tecido para primeiro aluguel` vs `Aviamentos` e manutenção.
  • **RH e Sócios**: peso da folha, comissões, tributos e retiradas/pró-labore.
  • **Despesas sem detalhamento**: chame atenção para valores em `Gastos gerais`, `Cartão de Crédito` e `ESTORNO`.

### 4. 🎯 Recomendações Práticas de Gestão para os Sócios
- Liste 3 a 4 ações práticas e diretas para melhorar a margem e a geração de caixa livre no próximo mês.

### 5. 📲 Mensagem Pronta para o WhatsApp dos Sócios
- Escreva um bloco final pronto para copiar e colar no WhatsApp dos sócios (use formatação de negrito do WhatsApp com asteriscos simples `*texto*` e emojis discretos), resumindo os principais indicadores do fechamento e convidando para abrir o link completo do relatório.

DADOS DO PERÍODO:
{dossie}
"""
    return chamar_gemini_api(prompt, system_instruction=sys_inst, api_key=api_key, modelo=modelo, temperatura=0.2)


def sugerir_classificacao_ofx_gemini(df_revisao, lista_categorias, api_key=None, modelo=None):
    """
    Usa o Gemini para analisar os itens da aba 'Equipe & Revisão' do extrato OFX e sugerir:
    - Nome no Sistema (limpo e padronizado)
    - Categoria exata dentre os Tipos de Pagamento oficiais do Web Locação
    Retorna lista de dicts: [{"idx": int, "nome_sugerido": str, "categoria_sugerida": str, "motivo": str}]
    """
    if df_revisao is None or df_revisao.empty:
        return []

    cats_validas = [c for c in lista_categorias if c != "Ignorar / Não Lançar"]
    itens_payload = []
    for idx_real, row in df_revisao.head(40).iterrows():
        itens_payload.append({
            "idx": int(idx_real),
            "data": str(row.get("Data", "")),
            "memo_banco": str(row.get("Descrição Banco (MEMO)", "")),
            "nome_atual": str(row.get("Nome no Sistema", "")),
            "valor": float(row.get("Valor (R$)", 0.0)),
            "categoria_atual": str(row.get("Categoria", ""))
        })

    prompt = f"""Você é o classificador contábil do **Amanda Magalhães Atelier**.
Abaixo estão lançamentos bancários (.OFX) que caíram na aba de revisão manual.
Para cada item, escolha a **Categoria** EXATA da lista permitida abaixo e sugira um **Nome no Sistema** curto e claro (ex: 'Adiantamento Maynah', 'Uber colaboradora', 'Aviamentos armarinho', etc.).

Regras importantes do Atelier:
- Pagamentos para colaboradoras da equipe ({', '.join(EQUIPE)}) em valores redondos/baixos costumam ser `Adiantametos - Vales`, `Vale transporte`, `Vale refeição` ou `Folha de pagamento` (se valor alto de salário) ou `Bonificações por desempenho` / `Comissões`.
- Postos de gasolina -> `Combustível`.
- Motoboys / Uber / 99 entre Guarapari e Vitória -> `Transporte GRI - VIX -VIX - GRI` ou `Uber para colaboradoras`.
- Lojas de tecidos -> `Tecido para confecção de vestido`.
- Armarinhos / linhas / pedrarias -> `Aviamentos`.
- Padarias / lanches na fábrica -> `Alimentação na produção (café, lanches, água, etc)`.
- Supermercados / produtos de limpeza -> `Materiais de consumo (limpeza, higiene e etc...)` ou `Recepção (biscoito, café e etc)`.

LISTA OFICIAL DE CATEGORIAS PERMITIDAS (use exatamente a grafia abaixo):
{json.dumps(cats_validas, ensure_ascii=False)}

LANÇAMENTOS PARA CLASSIFICAR:
{json.dumps(itens_payload, ensure_ascii=False, indent=2)}

Responda APENAS com um JSON válido no formato de lista de objetos:
[
  {{"idx": 0, "nome_sugerido": "...", "categoria_sugerida": "...", "motivo": "..."}}
]
"""
    resposta_bruta = chamar_gemini_api(prompt, api_key=api_key, modelo=modelo, temperatura=0.1)
    # Extrai o array JSON da resposta
    match_json = re.search(r"\[.*\]", resposta_bruta, flags=re.DOTALL)
    if not match_json:
        raise RuntimeError("O Gemini não retornou um JSON válido para a classificação.")
    lista_sug = json.loads(match_json.group(0))
    res_validado = []
    set_cats = set(cats_validas)
    for item in lista_sug:
        cat_s = str(item.get("categoria_sugerida", "")).strip()
        if cat_s in set_cats:
            res_validado.append({
                "idx": int(item["idx"]),
                "nome_sugerido": str(item.get("nome_sugerido", "")).strip(),
                "categoria_sugerida": cat_s,
                "motivo": str(item.get("motivo", "")).strip()
            })
    return res_validado


def converter_markdown_para_html_parecer(texto_md):
    """Converte o parecer em Markdown gerado pelo Gemini em HTML limpo para embutir no relatório compartilhado."""
    if not texto_md:
        return ""
    linhas = str(texto_md).splitlines()
    blocos_html = []
    em_lista = False

    for linha in linhas:
        l_strip = linha.strip()
        if not l_strip:
            if em_lista:
                blocos_html.append("</ul>")
                em_lista = False
            continue

        # Escapa HTML básico e aplica negrito/código
        seguro = html.escape(l_strip)
        seguro = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", seguro)
        seguro = re.sub(r"`([^`]+)`", r"<code style='background:#faeee8;padding:1px 5px;border-radius:4px'>\1</code>", seguro)

        if seguro.startswith("### ") or seguro.startswith("## ") or seguro.startswith("# "):
            if em_lista:
                blocos_html.append("</ul>")
                em_lista = False
            tit = re.sub(r"^#+\s*", "", seguro)
            blocos_html.append(f"<h3 style='color:#3d352e;margin:18px 0 6px;font-size:16px;border-bottom:1px solid #faeee8;padding-bottom:4px'>{tit}</h3>")
        elif seguro.startswith("- ") or seguro.startswith("* ") or seguro.startswith("• "):
            if not em_lista:
                blocos_html.append("<ul style='margin:6px 0 12px 18px;padding:0;line-height:1.6'>")
                em_lista = True
            item_txt = re.sub(r"^[-*•]\s*", "", seguro)
            blocos_html.append(f"<li style='margin-bottom:4px'>{item_txt}</li>")
        else:
            if em_lista:
                blocos_html.append("</ul>")
                em_lista = False
            blocos_html.append(f"<p style='margin:6px 0;line-height:1.6'>{seguro}</p>")

    if em_lista:
        blocos_html.append("</ul>")

    return "\n".join(blocos_html)


def renderizar_painel_config_google_e_gemini(contexto_key="main"):
    """Renderiza um bloco amigável para configurar a API Key do Gemini e a URL do Google Apps Script / Cloud."""
    cfg = carregar_config_ia_e_google()
    api_key_atual = obter_gemini_api_key()
    webapp_atual = str(cfg.get("google_webapp_url", "")).strip()
    bucket_atual = str(cfg.get("google_bucket_name", "")).strip()
    modelo_atual = obter_modelo_gemini()

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("##### 1. Chave do Google Gemini (IA)")
        st.caption(
            "Crie gratuitamente em 1 clique no **[Google AI Studio (Clique Aqui)](https://aistudio.google.com/app/apikey)** "
            "usando a conta Google do Atelier."
        )
        nova_api_key = st.text_input(
            "Chave da API do Gemini (`AIza...`):",
            value=api_key_atual,
            type="password",
            key=f"in_gemini_key_{contexto_key}"
        )
        idx_mod = MODELOS_GEMINI_DISPONIVEIS.index(modelo_atual) if modelo_atual in MODELOS_GEMINI_DISPONIVEIS else 0
        novo_modelo = st.selectbox(
            "Modelo Gemini:",
            options=MODELOS_GEMINI_DISPONIVEIS,
            index=idx_mod,
            key=f"sel_gemini_mod_{contexto_key}",
            help="gemini-3-flash-preview é rápido e ideal para análises do dia a dia; gemini-3.1-pro-preview realiza raciocínio estratégico profundo."
        )

    with c2:
        st.markdown("##### 2. Link Permanente via Google (Google Drive / Cloud)")
        st.caption(
            "Salva os relatórios diretamente no **Google Drive** da conta do Atelier e gera um link Google (`script.google.com`) para os sócios."
        )
        nova_webapp_url = st.text_input(
            "URL do App da Web Google (`https://script.google.com/macros/s/.../exec`):",
            value=webapp_atual,
            placeholder="https://script.google.com/macros/s/.../exec",
            key=f"in_google_webapp_{contexto_key}"
        )
        novo_bucket = st.text_input(
            "Ou Nome do Bucket Google Cloud / Firebase (opcional):",
            value=bucket_atual,
            placeholder="ex: atelier-amanda.appspot.com (opcional)",
            key=f"in_google_bucket_{contexto_key}"
        )

    with st.expander("Ver passo a passo de 1 minuto e Código Pronto para ativar o Link via Google Drive"):
        st.markdown(
            """
            1. Abra **[script.google.com](https://script.google.com)** logado na conta Google do Atelier e clique em **Novo projeto**.
            2. Apague tudo que estiver no editor e **cole o código abaixo** (clique no ícone de copiar no canto superior direito do bloco de código).
            3. No canto superior direito, clique no botão **Implantar** → **Nova implantação**.
            4. Clique na engrenagem ao lado de *Selecionar tipo* e escolha **App da Web**.
            5. Em **Quem pode acessar**, escolha **Qualquer pessoa** *(importante para os sócios abrirem no celular sem bloqueio)* e clique em **Implantar**.
            6. Copie a **URL do app da Web** gerada (`https://script.google.com/macros/s/.../exec`) e cole no campo acima.
            """
        )
        st.code(CODIGO_APPS_SCRIPT_GOOGLE, language="javascript")

    if st.button("Salvar Configurações Google & Gemini", type="primary", key=f"btn_save_cfg_{contexto_key}"):
        salvar_config_ia_e_google({
            "gemini_api_key": nova_api_key.strip(),
            "gemini_model": novo_modelo,
            "google_webapp_url": nova_webapp_url.strip(),
            "google_bucket_name": novo_bucket.strip()
        })
        st.session_state["gemini_api_key_ativa"] = nova_api_key.strip()
        st.success("Configurações do Google Gemini e Link Google salvas com sucesso.")
        st.rerun()


def obter_avatar_raphinha():
    """Retorna o caminho local do avatar do Raphinha de terno (ou None se ausente)."""
    return CAMINHO_AVATAR_RAPHINHA if os.path.exists(CAMINHO_AVATAR_RAPHINHA) else None


def transcrever_audio_raphinha(audio_bytes, mime_type="audio/wav", api_key=None):
    """
    Usa a API multimodal do Google Gemini para transcrever comandos de voz em português do Brasil
    (funciona no Chrome, Safari, iPhone e Android a partir dos bytes gravados por st.audio_input).
    """
    chave = (api_key or obter_gemini_api_key()).strip()
    if not chave:
        raise ValueError("Chave da API de IA não configurada.")
    if not audio_bytes:
        return ""

    b64_audio = base64.b64encode(audio_bytes).decode("ascii")
    corpo = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "Transcreva fielmente em português do Brasil o áudio falado por um sócio do "
                            "Amanda Magalhães Atelier (Raphael Caiado, Amanda Magalhães ou Breno Meira). "
                            "Preserve exatamente valores em reais, datas (ex: 01/12/2026), nomes de sócios, "
                            "colaboradoras e tipos de pagamento. Retorne APENAS o texto transcrito, sem comentários."
                        )
                    },
                    {
                        "inlineData": {
                            "mimeType": mime_type or "audio/wav",
                            "data": b64_audio
                        }
                    }
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "maxOutputTokens": 1024
        }
    }

    payload_bytes = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
    ctx = ssl._create_unverified_context()
    modelos_audio = [
        obter_modelo_gemini(),
        "gemini-3-flash-preview",
        "gemini-flash-latest",
        "gemini-3.5-flash",
        "gemini-3.1-pro-preview"
    ]
    tentados = set()
    ultimo_erro = None

    for mod in modelos_audio:
        if mod in tentados:
            continue
        tentados.add(mod)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent?key={urllib.parse.quote(chave)}"
        req = urllib.request.Request(
            url,
            data=payload_bytes,
            headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "Atelier-Raphinha-Voice"},
            method="POST"
        )
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=45) as resp:
                dados_r = json.loads(resp.read().decode("utf-8"))
                cands = dados_r.get("candidates", [])
                if cands:
                    partes = cands[0].get("content", {}).get("parts", [])
                    txt = "".join(p.get("text", "") for p in partes).strip()
                    if txt:
                        return txt
        except Exception as e_aud:
            ultimo_erro = str(e_aud)
            continue

    raise RuntimeError(f"Não foi possível transcrever o áudio agora: {ultimo_erro}")


def interpretar_comando_lancamento_raphinha(texto_usuario, api_key=None):
    """
    Detecta se a mensagem (por voz ou texto) é um pedido para realizar um lançamento financeiro
    (ex: 'entrou 100 reais em dinheiro, lança no dia 01/12/26 como retirada pessoal para Raphael')
    e extrai os campos estruturados usando a lista oficial de Tipos de Pagamento do Web Locação.
    Retorna dict com os dados do lançamento ou None se for apenas uma pergunta/consulta.
    """
    txt = str(texto_usuario or "").strip()
    if not txt:
        return None

    # Pré-filtro rápido por palavras de intenção de lançamento para não atrasar perguntas puras
    gatilhos = (
        "lanca", "lança", "lancar", "lançar", "registre", "registrar", "registra",
        "cadastra", "cadastrar", "cadastre", "anota", "anotar", "anote",
        "retirada pessoal", "em dinheiro", "fora do extrato"
    )
    txt_low = txt.lower()
    if not any(g in txt_low for g in gatilhos):
        return None

    lista_cats = [c for c in carregar_tipos_pagamento() if c != "Ignorar / Não Lançar"]
    hoje_br = date.today().strftime("%d/%m/%Y")

    prompt_ext = f"""Analise o pedido abaixo feito por um sócio do **Amanda Magalhães Atelier** ao Diretor Executivo Raphinha das Finanças.
Hoje é dia **{hoje_br}**.

Determine se o usuário está PEDINDO para CRIAR / REGISTRAR / LANÇAR uma despesa ou retirada financeira no sistema (por exemplo: "entrou 100 reais em dinheiro e quero lançar no dia 01/12/26 como retirada pessoal para Raphael", "lança 50 reais de combustível hoje", "registra 80 reais de aviamentos").
Se for apenas uma pergunta/consulta (ex: "quanto lançamos esse mês?"), responda `{{"eh_lancamento": false}}`.

Se FOR um pedido de lançamento, escolha a **categoria** EXATA da lista permitida abaixo:
- Retirada pessoal para Raphael -> `Retirada Raphael`
- Retirada pessoal para Amanda -> `Retirada Amanda`
- Pró-labore -> `Pró-labore`

LISTA OFICIAL DE TIPOS DE PAGAMENTO PERMITIDOS:
{json.dumps(lista_cats, ensure_ascii=False)}

PEDIDO DO SÓCIO:
"{txt}"

Responda APENAS com um JSON válido no formato:
{{
  "eh_lancamento": true,
  "data": "DD/MM/AAAA",
  "valor": 100.00,
  "nome_sistema": "Descrição limpa para lançar no Web Locação",
  "categoria": "Tipo de Pagamento exato da lista",
  "origem": "Dinheiro / Lançamento via Raphinha",
  "observacao": "Resumo breve do contexto informado pelo sócio"
}}
"""
    try:
        resp = chamar_gemini_api(prompt_ext, api_key=api_key, temperatura=0.05)
        m_json = re.search(r"\{.*\}", resp, flags=re.DOTALL)
        if not m_json:
            return None
        obj = json.loads(m_json.group(0))
        if not obj.get("eh_lancamento"):
            return None
        valor_f = round(abs(float(obj.get("valor", 0.0))), 2)
        if valor_f <= 0:
            return None
        data_s = str(obj.get("data") or hoje_br).strip()
        if re.fullmatch(r"\d{2}/\d{2}/\d{2}", data_s):
            data_s = f"{data_s[:6]}20{data_s[6:]}"
        cat_s = normalizar_categoria_valida(obj.get("categoria", "Gastos gerais"), lista_cats)
        nome_s = str(obj.get("nome_sistema") or cat_s).strip()
        return {
            "data": data_s,
            "valor": valor_f,
            "nome_sistema": nome_s,
            "categoria": cat_s,
            "origem": str(obj.get("origem") or "Dinheiro / Lançamento via Raphinha").strip(),
            "observacao": str(obj.get("observacao") or txt).strip()
        }
    except Exception:
        return None


def _processar_entrada_raphinha(texto_usuario, dados_dre, api_key, origem_voz=False):
    """
    Processa uma mensagem (por voz ou texto) enviada ao Diretor Executivo Raphinha das Finanças:
    - Se for um pedido de lançamento financeiro, prepara o rascunho estruturado para confirmação imediata;
    - Responde no histórico unificado do chat (`historico_chat_gemini`).
    """
    texto_limpo = str(texto_usuario or "").strip()
    if not texto_limpo:
        return ""

    if "historico_chat_gemini" not in st.session_state:
        st.session_state["historico_chat_gemini"] = [
            {
                "role": "model",
                "text": (
                    f"Fala, sócio! Aqui é o **{NOME_DIRETOR_IA}** do Amanda Magalhães Atelier.\n\n"
                    "Estou com o DRE, o Fechamento de Caixa e o histórico completo na ponta da língua. "
                    "Pode me perguntar qualquer número por **texto ou voz**, ou pedir para eu **fazer lançamentos manuais** "
                    "(ex.: *\"entrou 100 reais em dinheiro, lança no dia 01/12/26 como retirada pessoal para Raphael\"*)."
                )
            }
        ]

    prefixo_u = "[Comando de voz] " if origem_voz else ""
    st.session_state["historico_chat_gemini"].append({"role": "user", "text": f"{prefixo_u}{texto_limpo}"})

    # 1. Verifica se é um comando de lançamento financeiro
    cmd_lanc = interpretar_comando_lancamento_raphinha(texto_limpo, api_key=api_key)
    if cmd_lanc:
        st.session_state["raphinha_lancamento_pendente"] = cmd_lanc
        resp_confirm = (
            f"Perfeito, já deixei o lançamento preparado aqui na minha mesa! Confira os dados abaixo e clique em confirmar:\n\n"
            f"- **Data:** `{cmd_lanc['data']}`\n"
            f"- **Descrição:** **{cmd_lanc['nome_sistema']}**\n"
            f"- **Valor:** **R$ {cmd_lanc['valor']:,.2f}**\n"
            f"- **Tipo de Pagamento:** `{cmd_lanc['categoria']}`\n"
            f"- **Origem:** {cmd_lanc['origem']}\n\n"
            f"Se estiver tudo certo, escolha abaixo se deseja **salvar na Memória do Atelier** ou **lançar direto no Web Locação**!"
        )
        st.session_state["historico_chat_gemini"].append({"role": "model", "text": resp_confirm})
        st.session_state["raphinha_ultima_resposta_rapida"] = resp_confirm
        return resp_confirm

    # 2. Caso contrário, responde como Diretor Executivo Raphinha das Finanças com 100% dos números reais
    sys_inst = montar_contexto_completo_atelier(dados_dre)
    resposta_ia = chamar_gemini_api(
        st.session_state["historico_chat_gemini"],
        system_instruction=sys_inst,
        api_key=api_key
    )
    st.session_state["historico_chat_gemini"].append({"role": "model", "text": resposta_ia})
    st.session_state["raphinha_ultima_resposta_rapida"] = resposta_ia
    return resposta_ia


def renderizar_cartao_confirmacao_lancamento_raphinha(email_robo="", senha_robo="", contexto_key="chat"):
    """
    Exibe o cartão de confirmação/edição rápida quando o Raphinha identifica um pedido de lançamento por voz ou texto.
    Permite gravar na Memória Permanente do Atelier (e nuvem) ou disparar direto no Web Locação!
    """
    pend = st.session_state.get("raphinha_lancamento_pendente")
    if not isinstance(pend, dict):
        return

    from auth_service import usuario_tem_permissao, obter_usuario_logado, EMAIL_ADM_MAXIMO
    lista_cats = [c for c in carregar_tipos_pagamento() if c != "Ignorar / Não Lançar"]
    cat_padrao = normalizar_categoria_valida(pend.get("categoria", "Gastos gerais"), lista_cats)
    idx_cat = lista_cats.index(cat_padrao) if cat_padrao in lista_cats else 0

    st.markdown('<div class="action-box">', unsafe_allow_html=True)
    st.markdown(f"##### Confirmação de Lançamento · {NOME_DIRETOR_IA}")
    c1, c2 = st.columns(2)
    with c1:
        dt_conf = st.text_input("Data (DD/MM/AAAA):", value=pend.get("data", date.today().strftime("%d/%m/%Y")), key=f"rph_dt_{contexto_key}")
        val_conf = st.number_input("Valor (R$):", min_value=0.01, value=float(pend.get("valor", 100.0)), step=10.0, format="%.2f", key=f"rph_val_{contexto_key}")
    with c2:
        nome_conf = st.text_input("Nome / Descrição no Web Locação:", value=pend.get("nome_sistema", ""), key=f"rph_nom_{contexto_key}")
        cat_conf = st.selectbox("Tipo de Pagamento:", options=lista_cats, index=idx_cat, key=f"rph_cat_{contexto_key}")

    pode_lancar_wl = usuario_tem_permissao("acao_lancar_weblocacao")
    u_log = obter_usuario_logado()
    eh_adm = bool(u_log and (u_log.get("is_master_admin") or u_log.get("email", "").lower() == EMAIL_ADM_MAXIMO))

    b_col1, b_col2, b_col3 = st.columns([1.4, 1.5, 0.8])
    with b_col1:
        if st.button("Salvar na Memória do Atelier", type="primary", use_container_width=True, key=f"rph_btn_mem_{contexto_key}"):
            try:
                reg = registrar_lancamento_manual_raphinha(
                    data_br=dt_conf,
                    nome_sistema=nome_conf,
                    valor=val_conf,
                    categoria=cat_conf,
                    origem=pend.get("origem", "Dinheiro / Lançamento via Raphinha"),
                    observacao=pend.get("observacao", "")
                )
                if eh_adm:
                    try:
                        from cloud_sync import sincronizar_sistema_com_github
                        sincronizar_sistema_com_github(mensagem_commit=f"Lancamento via Raphinha: {reg['nome_sistema']} R$ {reg['valor']:.2f}")
                    except Exception:
                        pass
                msg_ok = (
                    f"Feito! Registrei na Memória Permanente do Atelier: **{reg['nome_sistema']}** · "
                    f"**R$ {reg['valor']:,.2f}** em `{reg['data']}` (`{reg['categoria']}`)."
                )
                st.session_state.setdefault("historico_chat_gemini", []).append({"role": "model", "text": msg_ok})
                st.session_state["raphinha_ultima_resposta_rapida"] = msg_ok
                st.session_state.pop("raphinha_lancamento_pendente", None)
                st.success(msg_ok)
                st.rerun()
            except Exception as e_m:
                st.error(f"Erro ao salvar lançamento: {e_m}")

    with b_col2:
        if pode_lancar_wl:
            if st.button("Lançar Direto no Web Locação", use_container_width=True, key=f"rph_btn_wl_{contexto_key}"):
                try:
                    reg = registrar_lancamento_manual_raphinha(
                        data_br=dt_conf,
                        nome_sistema=nome_conf,
                        valor=val_conf,
                        categoria=cat_conf,
                        origem=pend.get("origem", "Dinheiro / Lançamento via Raphinha"),
                        observacao=pend.get("observacao", "")
                    )
                    df_um = pd.DataFrame([{
                        "Lançar?": True,
                        "Data": reg["data"],
                        "Descrição Banco (MEMO)": reg["memo"],
                        "Nome no Sistema": reg["nome_sistema"],
                        "Valor (R$)": reg["valor"],
                        "Categoria": reg["categoria"],
                        "Grupo": reg["grupo"],
                        "Detalhe": "Lançamento via Raphinha das Finanças",
                        "FITID": reg["chave"]
                    }])
                    cfg_wl = carregar_config_ia_e_google()
                    em_r = email_robo or cfg_wl.get("weblocacao_email", "rosario.kenneth3387@emailhub.kr")
                    sh_r = senha_robo or cfg_wl.get("weblocacao_senha", "UsuárioAI1!04")
                    from weblocacao_service import lancar_no_weblocacao
                    barra = st.progress(0)
                    st_box = st.empty()
                    ok_wl, falhas_wl = lancar_no_weblocacao(df_um, em_r, sh_r, barra, st_box, preencher_obs=False)
                    if ok_wl > 0:
                        msg_wl = (
                            f"Lançado com sucesso no **Web Locação** e gravado na memória: **{reg['nome_sistema']}** · "
                            f"**R$ {reg['valor']:,.2f}** em `{reg['data']}` (`{reg['categoria']}`)."
                        )
                        st.session_state.setdefault("historico_chat_gemini", []).append({"role": "model", "text": msg_wl})
                        st.session_state["raphinha_ultima_resposta_rapida"] = msg_wl
                        st.session_state.pop("raphinha_lancamento_pendente", None)
                        st.success(msg_wl)
                        st.rerun()
                    else:
                        st.warning(f"Salvo na Memória do Atelier, mas o robô do Web Locação retornou pendência: {falhas_wl}")
                except Exception as e_wl:
                    st.warning(
                        f"Salvo na Memória Permanente do Atelier! O disparo automático no Chrome do Web Locação só roda "
                        f"quando o sistema está aberto no computador local (detalhe: {e_wl})."
                    )
        else:
            st.caption("Disparo ao Web Locação restrito pelo Adm.")

    with b_col3:
        if st.button("Cancelar", use_container_width=True, key=f"rph_btn_canc_{contexto_key}"):
            st.session_state.pop("raphinha_lancamento_pendente", None)
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)


def renderizar_botao_flutuante_voz_raphinha(email_robo="", senha_robo=""):
    """
    Renderiza o botão flutuante de Chat por Voz do Diretor Executivo Raphinha das Finanças
    no canto inferior direito, acompanhando TODAS as abas do sistema!
    """
    api_key = obter_gemini_api_key()
    dados_dre = carregar_dados_dre_persistidos()
    avatar_uri = obter_data_uri_logo("claro", "raphinha")

    # Container com key nativa (.st-key-raphinha_fab_container) que o CSS fixa em position: fixed; bottom: 24px; right: 24px;
    try:
        ctx_fab = st.container(key="raphinha_fab_container")
    except TypeError:
        ctx_fab = st.container()

    with ctx_fab:
        st.markdown('<span class="raphinha-fab-anchor"></span>', unsafe_allow_html=True)
        try:
            ctx_pop = st.popover("Falar com Raphinha", key="raphinha_fab_popover", use_container_width=False)
        except TypeError:
            ctx_pop = st.popover("Falar com Raphinha", use_container_width=False)
        with ctx_pop:
            st.markdown(
                f"""
                <div style="display:flex;align-items:center;gap:12px;margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid var(--border-color);">
                    <img src="{avatar_uri}" style="width:46px;height:46px;border-radius:12px;object-fit:cover;border:1.5px solid var(--accent);" alt="Raphinha">
                    <div>
                        <div style="font-family:'Josefin Sans',sans-serif;font-weight:700;font-size:0.92rem;color:var(--text-main);">
                            {NOME_DIRETOR_IA}
                        </div>
                        <div style="font-size:0.73rem;color:var(--text-muted);">
                            Dúvidas financeiras ou lançamentos por voz / texto
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

            # 1. Gravação de Voz direta (funciona no PC, iPhone e Android)
            if hasattr(st, "audio_input"):
                audio_fab = st.audio_input("Toque no microfone para falar com o Raphinha:", key="fab_audio_raphinha")
                if audio_fab is not None:
                    raw_aud = audio_fab.getvalue()
                    hash_aud = hashlib.sha256(raw_aud).hexdigest()
                    if st.session_state.get("ultimo_audio_fab_hash") != hash_aud:
                        st.session_state["ultimo_audio_fab_hash"] = hash_aud
                        if not api_key:
                            st.error("Chave de IA não configurada.")
                        else:
                            mime_fab = getattr(audio_fab, "type", None) or "audio/wav"
                            with st.spinner("Raphinha ouvindo e processando seu comando de voz..."):
                                try:
                                    texto_falado = transcrever_audio_raphinha(raw_aud, mime_type=mime_fab, api_key=api_key)
                                    if texto_falado:
                                        _processar_entrada_raphinha(texto_falado, dados_dre, api_key, origem_voz=True)
                                        st.rerun()
                                    else:
                                        st.warning("Não consegui ouvir fala clara no áudio. Tente novamente.")
                                except Exception as e_v:
                                    st.error(f"Erro ao processar voz: {e_v}")

            # 2. Entrada rápida por texto no balão flutuante
            with st.form("form_fab_texto_raphinha", clear_on_submit=True):
                txt_fab = st.text_input(
                    "Ou digite aqui (ex: 'lança 100 reais hoje como retirada Raphael'):",
                    placeholder="Pergunte ou peça um lançamento ao Raphinha...",
                    label_visibility="collapsed"
                )
                c_fb1, c_fb2 = st.columns([1.2, 1.0])
                with c_fb1:
                    env_fab = st.form_submit_button("Enviar ao Raphinha", type="primary", use_container_width=True)
                with c_fb2:
                    abrir_sala = st.form_submit_button("Chat Completo", use_container_width=True)

            if abrir_sala:
                st.session_state["modulo_navegacao"] = "03 · Consultoria Executiva IA"
                st.rerun()

            if env_fab and txt_fab.strip():
                if not api_key:
                    st.error("Chave de IA não configurada.")
                else:
                    with st.spinner("Raphinha analisando..."):
                        try:
                            _processar_entrada_raphinha(txt_fab.strip(), dados_dre, api_key, origem_voz=False)
                            st.rerun()
                        except Exception as e_t:
                            st.error(f"Erro: {e_t}")

            # 3. Exibe cartão de confirmação caso o comando de voz/texto tenha sido um lançamento
            renderizar_cartao_confirmacao_lancamento_raphinha(email_robo, senha_robo, contexto_key="fab")

            # 4. Exibe a última resposta do Raphinha direto no balão flutuante
            ult_resp = st.session_state.get("raphinha_ultima_resposta_rapida")
            if ult_resp:
                st.markdown("---")
                st.markdown(f"**Raphinha:**\n\n{ult_resp}")


def renderizar_tela_consultor_gemini(email_robo="", senha_robo=""):
    """
    Renderiza o módulo dedicado '03 · Consultoria Executiva IA':
    - A aba mantém o nome oficial 'Consultoria Executiva IA do Amanda Magalhães Atelier'.
    - Dentro do chat, o atendimento é feito pelo 'Diretor Executivo Raphinha das Finanças' com seu ícone de terno,
      suporte a reconhecimento de voz e execução de lançamentos manuais sob demanda.
    """
    st.markdown('<div class="section-heading">Consultoria Executiva IA · Amanda Magalhães Atelier</div>', unsafe_allow_html=True)

    avatar_uri = obter_data_uri_logo("claro", "raphinha")
    avatar_chat = obter_avatar_raphinha()
    st.markdown(
        f"""
        <div class="action-box" style="display:flex;align-items:center;gap:16px;padding:14px 20px;margin-top:0.4rem;">
            <img src="{avatar_uri}" style="width:64px;height:64px;border-radius:16px;object-fit:cover;border:2px solid var(--accent);flex-shrink:0;" alt="Diretor Executivo Raphinha das Finanças">
            <div>
                <div style="font-family:'Josefin Sans',sans-serif;font-weight:700;font-size:1.08rem;color:var(--text-main);letter-spacing:0.04em;">
                    {NOME_DIRETOR_IA}
                </div>
                <div style="font-size:0.82rem;color:var(--text-muted);margin-top:2px;">
                    Conectado ao DRE, Fechamento de Caixa e Memória Histórica Permanente do Atelier.
                    Converse por <b>voz ou texto</b> para tirar dúvidas ou pedir <b>lançamentos financeiros manuais</b>.
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    api_key = obter_gemini_api_key()

    # Carrega automaticamente do disco tanto o DRE + Caixa quanto o Banco Histórico Permanente de Extratos OFX
    dados_dre = carregar_dados_dre_persistidos()

    # Bloco de Comando de Voz sempre visível no topo da aba (impossível de ficar coberto pela barra inferior do chat)
    if hasattr(st, "audio_input"):
        st.markdown('<div class="action-box" style="padding:14px 18px;margin-top:0.2rem;">', unsafe_allow_html=True)
        c_v1, c_v2 = st.columns([2.1, 2.9])
        with c_v1:
            audio_chat = st.audio_input("Comando de Voz · Fale com o Raphinha das Finanças:", key="chat_audio_raphinha")
            if audio_chat is not None:
                raw_aud_c = audio_chat.getvalue()
                hash_aud_c = hashlib.sha256(raw_aud_c).hexdigest()
                if st.session_state.get("ultimo_audio_chat_hash") != hash_aud_c:
                    st.session_state["ultimo_audio_chat_hash"] = hash_aud_c
                    if not api_key:
                        st.error("Configure a chave de IA em Configurações & Preferências.")
                    else:
                        mime_c = getattr(audio_chat, "type", None) or "audio/wav"
                        with st.spinner("Raphinha ouvindo seu áudio..."):
                            try:
                                texto_voz = transcrever_audio_raphinha(raw_aud_c, mime_type=mime_c, api_key=api_key)
                                if texto_voz:
                                    _processar_entrada_raphinha(texto_voz, dados_dre, api_key, origem_voz=True)
                                    st.rerun()
                                else:
                                    st.warning("Não consegui captar voz clara no áudio. Tente novamente.")
                            except Exception as e_vc:
                                st.error(f"Erro ao processar comando de voz: {e_vc}")
        with c_v2:
            st.markdown(
                "**Fale direto com o Raphinha (Microfone aqui ou na caixa de chat lá embaixo):**  \n"
                "<span style='font-size:0.82rem;color:var(--text-muted);'>"
                "Exemplo: <i>\"Entrou 100 reais em dinheiro hoje e quero lançar no dia 01/12/26 como retirada pessoal para Raphael\"</i> "
                "ou <i>\"Raphinha, quanto gastamos com aviamentos em novembro?\"</i>"
                "</span>",
                unsafe_allow_html=True
            )
        st.markdown("</div>", unsafe_allow_html=True)
    mem_hist = carregar_memoria_historica_ia()
    transacoes_hist = [
        t for t in mem_hist.get("transacoes", {}).values()
        if isinstance(t, dict) and t.get("categoria") != "Ignorar / Não Lançar" and float(t.get("valor", 0)) > 0
    ]
    soma_hist = sum(float(t.get("valor", 0)) for t in transacoes_hist)

    c_ctx1, c_ctx2, c_ctx3 = st.columns(3)
    with c_ctx1:
        if dados_dre and dados_dre.get("competencias"):
            comps = dados_dre["competencias"]
            st.success(f"**DRE Persistente na Memória:** `{comps[0]}` a `{comps[-1]}` ({len(comps)} meses)")
        else:
            st.info("**DRE:** Consulte uma vez na aba *DRE & Fluxo de Caixa* para gravar na memória permanente.")
    with c_ctx2:
        if dados_dre and dados_dre.get("cx", {}).get("tem_caixa"):
            qtd_pg = sum(dados_dre["cx"].get("qtd", []))
            st.success(f"**Caixa Mensal na Memória:** Ativo ({qtd_pg} recebimentos gravados)")
        else:
            st.info("**Caixa:** Será gravado automaticamente junto com a consulta do DRE.")
    with c_ctx3:
        if transacoes_hist:
            st.success(f"**Histórico OFX & Planilhas Salvo:** {len(transacoes_hist)} lançamentos (`R$ {soma_hist:,.2f}`)")
        else:
            st.info("**Histórico OFX:** Carregue um arquivo OFX ou planilha uma vez para gravar na memória.")

    if transacoes_hist:
        with st.expander(f"Consultar Base Histórica Salva na Memória ({len(transacoes_hist)} lançamentos de OFX, Planilhas e Manuais)", expanded=False):
            df_mem = pd.DataFrame(transacoes_hist)
            col_ord = ["data", "competencia", "centro_custo", "categoria", "nome_sistema", "valor", "banco", "memo"]
            cols_disp = [c for c in col_ord if c in df_mem.columns]
            df_mem_view = df_mem[cols_disp].rename(columns={
                "data": "Data",
                "competencia": "Mês/Ano",
                "centro_custo": "Centro de Custo",
                "categoria": "Tipo de Pagamento",
                "nome_sistema": "Nome no Sistema",
                "valor": "Valor (R$)",
                "banco": "Origem / Banco",
                "memo": "Descrição Original (MEMO)"
            })
            c_f_cc, c_f_mes = st.columns(2)
            with c_f_cc:
                opcoes_cc = ["Todos os Centros de Custo"] + sorted(list(df_mem_view["Centro de Custo"].dropna().unique()))
                sel_cc = st.selectbox("Filtrar por Centro de Custo:", options=opcoes_cc, key="mem_ia_filtro_cc")
            with c_f_mes:
                opcoes_mes = ["Todos os Meses"] + sorted(list(df_mem_view["Mês/Ano"].dropna().unique()), reverse=True)
                sel_mes = st.selectbox("Filtrar por Competência:", options=opcoes_mes, key="mem_ia_filtro_mes")

            if sel_cc != "Todos os Centros de Custo":
                df_mem_view = df_mem_view[df_mem_view["Centro de Custo"] == sel_cc]
            if sel_mes != "Todos os Meses":
                df_mem_view = df_mem_view[df_mem_view["Mês/Ano"] == sel_mes]

            st.caption(
                f"Exibindo **{len(df_mem_view)}** lançamento(s) salvos na memória permanente — "
                f"Soma: **R$ {df_mem_view['Valor (R$)'].sum():,.2f}** *(Você não precisa recarregar arquivos OFX antigos)*"
            )
            st.dataframe(df_mem_view, use_container_width=True, hide_index=True, height=280)

    if "historico_chat_gemini" not in st.session_state:
        st.session_state["historico_chat_gemini"] = [
            {
                "role": "model",
                "text": (
                    f"Fala, sócio! Aqui é o **{NOME_DIRETOR_IA}** do Amanda Magalhães Atelier.\n\n"
                    "Posso ajudar você e os sócios (**Raphael Caiado, Amanda Magalhães e Breno Meira**) com:\n"
                    "- **Faturamento (DRE) × Entrada Real no Caixa** (liquidez imediata vs. cartão de crédito a receber);\n"
                    "- **Auditoria minuciosa de despesas** (Tecidos, Aviamentos, Combustível, Transporte GRI–VIX, Folha, Tributos e Retiradas dos Sócios);\n"
                    "- **Lançamentos financeiros por voz ou texto** (ex.: *\"entrou 100 reais em dinheiro, lança no dia 01/12/26 como retirada pessoal para Raphael\"*).\n\n"
                    "Toque no microfone abaixo para falar comigo, escolha um atalho executivo ou digite sua mensagem!"
                )
            }
        ]

    st.markdown('<div class="section-heading">Análises Executivas Rápidas</div>', unsafe_allow_html=True)
    b1, b2, b3 = st.columns(3)
    b4, b5, b6 = st.columns(3)

    prompt_disparado = None

    with b1:
        if st.button("Diagnóstico Completo: DRE × Caixa Real", use_container_width=True):
            prompt_disparado = (
                "Faça um diagnóstico executivo completo cruzando o DRE com o Fechamento de Caixa do período carregado: "
                "quanto faturou vs quanto entrou de fato em dinheiro, quanto veio de meses anteriores e qual a real liquidez "
                "imediata (PIX/Dinheiro/Débito) frente às despesas."
            )
    with b2:
        if st.button("Raio-X de Custos: Onde Otimizar Gastos", use_container_width=True):
            prompt_disparado = (
                "Analise detalhadamente todas as nossas despesas por centro de custo e tipo de pagamento "
                "(especialmente Produção: tecidos e aviamentos; Logística: combustível e transporte GRI-VIX; "
                "Administrativo e RH). Identifique excessos, variações fora da curva e onde podemos economizar."
            )
    with b3:
        if st.button("Impacto do Cartão e Capital de Giro", use_container_width=True):
            prompt_disparado = (
                "Analise a estrutura de recebimentos do Atelier entre PIX/Dinheiro/Débito e Cartão de Crédito parcelado. "
                "Qual o risco de descasamento de caixa e qual estratégia comercial ou financeira devemos adotar "
                "para aumentar a entrada de dinheiro imediato sem perder vendas/locações?"
            )
    with b4:
        if st.button("Análise de RH, Folha e Sócios", use_container_width=True):
            prompt_disparado = (
                "Analise o peso do grupo RH (Folha de pagamento, Comissões, Tributos, Vale transporte/refeição, Alimentação na produção) "
                "e do grupo Sócios — Raphael Caiado, Amanda Magalhães e Breno Meira (Pró-labore e retiradas dos sócios) — sobre o faturamento e sobre o caixa real. "
                "Estamos dentro de um patamar saudável para um atelier de alta-costura?"
            )
    with b5:
        if st.button("Equilíbrio Locação vs. Venda", use_container_width=True):
            prompt_disparado = (
                "Compare o desempenho de Locação vs. Venda tanto no DRE quanto no Caixa. "
                "Considerando os custos de confecção (tecidos e aviamentos), qual operação está sustentando melhor "
                "a margem operacional do Atelier e o que ajustar?"
            )
    with b6:
        if st.button("Gerar Resumo Executivo para WhatsApp", use_container_width=True):
            link_atual = st.session_state.get("ultimo_link_gerado", "[Link do Relatório]")
            prompt_disparado = (
                f"Elabore uma mensagem executiva clara, elegante e direta para eu copiar e enviar no grupo de WhatsApp dos sócios "
                f"(use negrito do WhatsApp com *texto*), resumindo o faturamento, o caixa real recebido, o dinheiro disponível imediato, "
                f"os principais gastos do período, os alertas de conferência e incluindo o link do relatório no final: {link_atual}"
            )

    st.divider()
    for msg in st.session_state["historico_chat_gemini"]:
        if msg["role"] == "model":
            with st.chat_message("assistant", avatar=avatar_chat):
                st.markdown(msg["text"])
        else:
            with st.chat_message("user"):
                st.markdown(msg["text"])

    # Cartão de confirmação de lançamento (se houver um comando pendente de voz ou texto)
    renderizar_cartao_confirmacao_lancamento_raphinha(email_robo, senha_robo, contexto_key="chat_main")

    # Caixa de chat inferior com microfone nativo integrado (accept_audio=True quando suportado pelo Streamlit)
    suporta_audio_chat = False
    try:
        suporta_audio_chat = "accept_audio" in inspect.signature(st.chat_input).parameters
    except Exception:
        suporta_audio_chat = False

    if suporta_audio_chat:
        entrada_chat = st.chat_input(
            "Fale no microfone ou digite aqui para o Diretor Executivo Raphinha das Finanças...",
            accept_audio=True
        )
    else:
        entrada_chat = st.chat_input("Fale ou digite aqui para o Diretor Executivo Raphinha das Finanças...")

    pergunta_digitada = ""
    audio_da_caixa_chat = None
    if isinstance(entrada_chat, str):
        pergunta_digitada = entrada_chat.strip()
    elif entrada_chat is not None:
        pergunta_digitada = str(
            getattr(entrada_chat, "text", None)
            or (entrada_chat.get("text") if hasattr(entrada_chat, "get") else "")
            or ""
        ).strip()
        audio_da_caixa_chat = (
            getattr(entrada_chat, "audio", None)
            or (entrada_chat.get("audio") if hasattr(entrada_chat, "get") else None)
        )

    if audio_da_caixa_chat is not None and not pergunta_digitada:
        raw_aud_box = audio_da_caixa_chat.getvalue()
        hash_aud_box = hashlib.sha256(raw_aud_box).hexdigest()
        if st.session_state.get("ultimo_audio_chatbox_hash") != hash_aud_box:
            st.session_state["ultimo_audio_chatbox_hash"] = hash_aud_box
            if not api_key:
                st.error("Configure sua Chave da API de IA no menu Configurações & Preferências.")
            else:
                mime_box = getattr(audio_da_caixa_chat, "type", None) or "audio/wav"
                with st.spinner("Raphinha ouvindo seu comando de voz..."):
                    try:
                        txt_transcrito = transcrever_audio_raphinha(raw_aud_box, mime_type=mime_box, api_key=api_key)
                        if txt_transcrito:
                            _processar_entrada_raphinha(txt_transcrito, dados_dre, api_key, origem_voz=True)
                            st.rerun()
                        else:
                            st.warning("Não consegui captar voz clara no áudio. Tente novamente.")
                    except Exception as e_ab:
                        st.error(f"Erro ao processar áudio no chat: {e_ab}")

    pergunta_final = prompt_disparado or pergunta_digitada

    if pergunta_final:
        if not api_key:
            st.error("Configure sua Chave da API de IA no menu Configurações & Preferências.")
        else:
            with st.spinner("Raphinha analisando os números do Atelier..."):
                try:
                    _processar_entrada_raphinha(pergunta_final, dados_dre, api_key, origem_voz=False)
                    st.rerun()
                except Exception as e:
                    st.error(f"Erro ao consultar o Raphinha: {e}")

    col_limpar_c, _ = st.columns([1.5, 4])
    with col_limpar_c:
        if len(st.session_state.get("historico_chat_gemini", [])) > 1:
            if st.button("Limpar Histórico da Conversa", use_container_width=True):
                st.session_state.pop("historico_chat_gemini", None)
                st.session_state.pop("raphinha_lancamento_pendente", None)
                st.session_state.pop("raphinha_ultima_resposta_rapida", None)
                st.rerun()
