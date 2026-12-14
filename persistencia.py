import os
import re
import json
import time
import hashlib
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
import pandas as pd
import streamlit as st

from config import (
    ARQUIVO_HISTORICO,
    ARQUIVO_TIPOS_PAGAMENTO,
    ARQUIVO_REGRAS_CUSTOM,
    ARQUIVO_RASCUNHO_FITID,
    ARQUIVO_CONTROLE_BANCOS,
    ARQUIVO_MEMORIA_IA,
    TIPOS_PAGAMENTO_PADRAO,
    BANCOS_PRINCIPAIS,
    EQUIPE,
    REGRAS_FORNECEDORES_BASE,
    REGRAS_SOCIOS,
    COLUNAS_AUX_DIVISAO,
    REGEX_TAG_DIVISAO,
    obter_centro_custo_categoria,
    sem_acentos
)

def carregar_tipos_pagamento():
    """Carrega os tipos de pagamento padrão unidos aos sincronizados do Web Locação (sempre limpos sem espaços extras)."""
    lista = [x.strip() for x in TIPOS_PAGAMENTO_PADRAO if x.strip()]
    if os.path.exists(ARQUIVO_TIPOS_PAGAMENTO):
        try:
            with open(ARQUIVO_TIPOS_PAGAMENTO, "r", encoding="utf-8") as f:
                dados = json.load(f)
                sincronizados = dados.get("tipos", [])
                norms_existentes = {re.sub(r'\s+', ' ', x).strip().lower() for x in lista}
                for item in sincronizados:
                    item_limpo = str(item).strip()
                    if item_limpo and re.sub(r'\s+', ' ', item_limpo).lower() not in norms_existentes:
                        lista.append(item_limpo)
                        norms_existentes.add(re.sub(r'\s+', ' ', item_limpo).lower())
        except Exception:
            pass
    resto = sorted(list({x for x in lista if x != "Ignorar / Não Lançar"}), key=lambda s: s.lower())
    return ["Ignorar / Não Lançar"] + resto

def normalizar_categoria_valida(cat_nome, lista_opcoes=None):
    """Garante que a categoria corresponda exatamente a um item de LISTA_CATEGORIAS (nunca fica em branco na tabela)."""
    opcoes = lista_opcoes or carregar_tipos_pagamento()
    if not cat_nome:
        return "Gastos gerais"
    cat_limpa = str(cat_nome).strip()
    if cat_limpa in opcoes:
        return cat_limpa
    cat_norm = sem_acentos(re.sub(r'\s+', ' ', cat_limpa))
    for opt in opcoes:
        if sem_acentos(re.sub(r'\s+', ' ', opt.strip())) == cat_norm:
            return opt
    return "Gastos gerais"

def salvar_tipos_sincronizados(opcoes_extraidas):
    """Salva novas categorias vindas do select #ChargeTypeId do Web Locação."""
    atuais = carregar_tipos_pagamento()
    norms_atuais = {re.sub(r'\s+', ' ', x).strip().lower() for x in atuais}
    novos_adicionados = []

    lista_para_salvar = [x for x in atuais if x != "Ignorar / Não Lançar"]

    for texto_completo in opcoes_extraidas:
        txt = texto_completo.strip()
        if not txt or "selecione" in txt.lower():
            continue
        partes = txt.split(" - ")
        nome_curto = " - ".join(partes[1:]).strip() if len(partes) >= 2 else txt

        norm_curto = re.sub(r'\s+', ' ', nome_curto).lower()
        norm_completo = re.sub(r'\s+', ' ', txt).lower()

        if norm_curto not in norms_atuais and norm_completo not in norms_atuais:
            lista_para_salvar.append(nome_curto)
            norms_atuais.add(norm_curto)
            novos_adicionados.append(f"{txt}")

    for _ in range(3):
        try:
            with open(ARQUIVO_TIPOS_PAGAMENTO, "w", encoding="utf-8") as f:
                json.dump({
                    "ultima_sincronizacao": time.strftime("%d/%m/%Y %H:%M:%S"),
                    "total_opcoes_weblocacao": len(opcoes_extraidas),
                    "tipos": lista_para_salvar
                }, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.3)

    return novos_adicionados, len(opcoes_extraidas)

def carregar_regras_customizadas():
    if os.path.exists(ARQUIVO_REGRAS_CUSTOM):
        try:
            with open(ARQUIVO_REGRAS_CUSTOM, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    return dados
        except Exception:
            pass
    return {}

def salvar_todas_regras_customizadas(regras_dict):
    """Salva o dicionário completo de regras customizadas no arquivo JSON."""
    lista_categorias = carregar_tipos_pagamento()
    regras_limpas = {}
    for k, val in (regras_dict or {}).items():
        ch = str(k).strip().upper()
        if not ch or not isinstance(val, (list, tuple)) or len(val) < 2:
            continue
        nome_s = str(val[0]).strip()
        cat_s = normalizar_categoria_valida(val[1], lista_categorias)
        if nome_s:
            regras_limpas[ch] = [nome_s, cat_s]

    for _ in range(3):
        try:
            with open(ARQUIVO_REGRAS_CUSTOM, "w", encoding="utf-8") as f:
                json.dump(regras_limpas, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.3)
    return regras_limpas

def limpar_cache_fitid_por_palavras(palavras_lista):
    """Remove do cache de edição (memoria_fitid) os lançamentos cujo MEMO contenha as palavras de regras alteradas/excluídas."""
    if not palavras_lista:
        return
    termos_norm = [sem_acentos(p).strip() for p in palavras_lista if str(p).strip()]
    if not termos_norm:
        return
    memoria = carregar_rascunho_fitid()
    chaves_remover = []
    for ch_comp in list(memoria.keys()):
        ch_norm = sem_acentos(ch_comp)
        if any(t in ch_norm for t in termos_norm):
            chaves_remover.append(ch_comp)
    if chaves_remover:
        for ch_r in chaves_remover:
            memoria.pop(ch_r, None)
        salvar_rascunho_fitid(memoria)
        if "memoria_fitid" in st.session_state and isinstance(st.session_state["memoria_fitid"], dict):
            for ch_r in chaves_remover:
                st.session_state["memoria_fitid"].pop(ch_r, None)

def salvar_regra_customizada(palavra_chave, nome_sistema, categoria):
    lista_categorias = carregar_tipos_pagamento()
    regras = carregar_regras_customizadas()
    ch = palavra_chave.strip().upper()
    regras[ch] = [
        nome_sistema.strip(),
        normalizar_categoria_valida(categoria, lista_categorias)
    ]
    salvar_todas_regras_customizadas(regras)
    limpar_cache_fitid_por_palavras([ch])

def atualizar_regra_customizada(palavra_antiga, palavra_nova, nome_sistema, categoria):
    """Edita uma regra existente (inclusive permitindo renomear a palavra-chave)."""
    lista_categorias = carregar_tipos_pagamento()
    regras = carregar_regras_customizadas()
    ch_antiga = str(palavra_antiga).strip().upper()
    ch_nova = str(palavra_nova).strip().upper()
    if ch_antiga in regras and ch_antiga != ch_nova:
        regras.pop(ch_antiga, None)
    if ch_nova and nome_sistema.strip():
        regras[ch_nova] = [
            nome_sistema.strip(),
            normalizar_categoria_valida(categoria, lista_categorias)
        ]
    salvar_todas_regras_customizadas(regras)
    limpar_cache_fitid_por_palavras([ch_antiga, ch_nova])

def excluir_regra_customizada(palavra_chave):
    """Remove uma regra customizada pelo nome da palavra-chave."""
    regras = carregar_regras_customizadas()
    ch = str(palavra_chave).strip().upper()
    removida = False
    if ch in regras:
        regras.pop(ch, None)
        removida = True
    else:
        for k in list(regras.keys()):
            if k.strip().upper() == ch:
                regras.pop(k, None)
                removida = True
    if removida:
        salvar_todas_regras_customizadas(regras)
        limpar_cache_fitid_por_palavras([ch])
    return removida

def aprender_regras_da_planilha(df_planilha):
    """Extrai padrões de NomePagamento -> TipoPagamento de planilhas Contas a Pagar (.xlsx) enviadas pelo usuário."""
    if "NomePagamento" not in df_planilha.columns or "TipoPagamento" not in df_planilha.columns:
        return 0
    lista_categorias = carregar_tipos_pagamento()
    regras = carregar_regras_customizadas()
    termos_genericos = {
        "TARIFA PIX", "TARIFA", "RETIRADA", "RETIRADA AMANDA", "RETIRADA RAPHAEL",
        "TECIDO", "TECIDOS", "PADARIA", "PADRIA", "PAO", "COMBUSTIVEL", "GASOLINA",
        "AVIAMENTOS", "PAPELARIA", "TELEFONE", "EMPRESTIMO", "PASSAGENS", "SALARIOS",
        "FARMACIA", "ALFINETES", "UBER", "MATERIAIS DE LIMPEZA", "MATERIAL VARIADO",
        "PRODUTOS DE LIMPEZA", "PRODUTO DE CONSUMO", "SACO DE LIXO"
    }
    aprendidos = 0
    for _, r in df_planilha.iterrows():
        nome_raw = str(r.get("NomePagamento", "")).strip()
        tipo_raw = str(r.get("TipoPagamento", "")).strip()
        if not nome_raw or nome_raw == "." or not tipo_raw or pd.isna(r.get("NomePagamento")) or pd.isna(r.get("TipoPagamento")):
            continue
        chave_limpa = re.sub(r'\s+\d{2}/\d{2}$', '', nome_raw).strip()
        chave_limpa = re.sub(r'^Compra No Débito\s*-\s*', '', chave_limpa, flags=re.IGNORECASE).strip()
        chave_norm = sem_acentos(chave_limpa)
        if len(chave_norm) >= 5 and chave_norm not in termos_genericos:
            if not any(sem_acentos(eq) in chave_norm for eq in EQUIPE):
                cat_valida = normalizar_categoria_valida(tipo_raw, lista_categorias)
                nome_limpo_final = re.sub(r'\s+\d{2}/\d{2}$', '', nome_raw).strip()
                if chave_norm not in regras:
                    regras[chave_norm] = [nome_limpo_final, cat_valida]
                    aprendidos += 1
    if aprendidos > 0:
        for _ in range(3):
            try:
                with open(ARQUIVO_REGRAS_CUSTOM, "w", encoding="utf-8") as f:
                    json.dump(regras, f, ensure_ascii=False, indent=2)
                break
            except Exception:
                time.sleep(0.2)
    return aprendidos

def eh_fitid_unico_confiavel(fitid_str):
    """
    Retorna True APENAS se o identificador for globalmente único:
    - Chave composta completa do App: 'V2|Data|Valor|FITID|MEMO'
    - UUID verdadeiro de bancos digitais (ex: Nubank/Stone com >= 24 caracteres e hífens)
    Rejeita códigos curtos sequenciais/posicionais como os do Bradesco ('N101AC', 'N11760', etc.),
    pois o Bradesco repete exatamente os mesmos códigos em todos os arquivos OFX exportados.
    """
    if not fitid_str:
        return False
    s = str(fitid_str).strip()
    if s.startswith("V2|"):
        return True
    if len(s) >= 24 and "-" in s:
        return True
    return False


def carregar_historico():
    if os.path.exists(ARQUIVO_HISTORICO):
        try:
            with open(ARQUIVO_HISTORICO, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    fitids_orig = dados.get("fitids", [])
                    fitids_limpos = [x for x in fitids_orig if eh_fitid_unico_confiavel(x)]
                    registros = dados.get("registros_lancados", [])
                    chaves_dv = dados.get("chaves_data_valor", [])
                    divisoes = dados.get("divisoes_lancadas", [])
                    resultado = {
                        "fitids": fitids_limpos,
                        "chaves_data_valor": chaves_dv if isinstance(chaves_dv, list) else [],
                        "registros_lancados": registros if isinstance(registros, list) else [],
                        "divisoes_lancadas": divisoes if isinstance(divisoes, list) else []
                    }
                    # Se havia FITIDs curtos repetíveis do Bradesco poluindo o arquivo, limpa automaticamente em disco
                    if len(fitids_limpos) != len(fitids_orig):
                        try:
                            with open(ARQUIVO_HISTORICO, "w", encoding="utf-8") as fw:
                                json.dump(resultado, fw, ensure_ascii=False, indent=2)
                        except Exception:
                            pass
                    return resultado
        except Exception:
            pass
    return {"fitids": [], "chaves_data_valor": [], "registros_lancados": [], "divisoes_lancadas": []}


def salvar_no_historico_batch(novos_fitids, novas_chaves, novos_registros=None, novas_divisoes=None):
    hist = carregar_historico()
    fitids_set = set(hist.get("fitids", []))
    chaves_set = set(hist.get("chaves_data_valor", []))
    registros_lista = list(hist.get("registros_lancados", []))
    divisoes_lista = list(hist.get("divisoes_lancadas", []))

    for f in (novos_fitids or []):
        if eh_fitid_unico_confiavel(f):
            fitids_set.add(str(f).strip())
    for c in (novas_chaves or []):
        if c:
            chaves_set.add(c)
    if novos_registros:
        chaves_reg_exist = {
            f"{r.get('data')}|{float(r.get('valor', 0)):.2f}|{r.get('chave_v2', '')}"
            for r in registros_lista if isinstance(r, dict)
        }
        for reg in novos_registros:
            if isinstance(reg, dict):
                id_r = f"{reg.get('data')}|{float(reg.get('valor', 0)):.2f}|{reg.get('chave_v2', '')}"
                if id_r not in chaves_reg_exist:
                    registros_lista.append(reg)
                    chaves_reg_exist.add(id_r)
    if novas_divisoes:
        mapa_div = {}
        for idx_d, d_ex in enumerate(divisoes_lista):
            if isinstance(d_ex, dict) and d_ex.get("div_id"):
                mapa_div[f"{d_ex.get('data', '')}|{str(d_ex.get('div_id')).upper()}"] = idx_d
        for d_nova in novas_divisoes:
            if not isinstance(d_nova, dict) or not d_nova.get("div_id"):
                continue
            chave_d = f"{d_nova.get('data', '')}|{str(d_nova.get('div_id')).upper()}"
            if chave_d in mapa_div:
                divisoes_lista[mapa_div[chave_d]] = d_nova
            else:
                mapa_div[chave_d] = len(divisoes_lista)
                divisoes_lista.append(d_nova)

    hist["fitids"] = list(fitids_set)
    hist["chaves_data_valor"] = list(chaves_set)
    hist["registros_lancados"] = registros_lista
    hist["divisoes_lancadas"] = divisoes_lista

    for _ in range(3):
        try:
            with open(ARQUIVO_HISTORICO, "w", encoding="utf-8") as f:
                json.dump(hist, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.3)

def carregar_controle_bancos():
    """Carrega do disco o registro permanente de última data por banco (Bradesco, Stone, Nubank)."""
    padrao = {
        b: {
            "ultima_data_iso": "",
            "ultima_data_br": "",
            "periodo_ofx": "",
            "conta": "",
            "nome_arquivo": "",
            "status_conciliacao": "",
            "atualizado_em": ""
        }
        for b in BANCOS_PRINCIPAIS
    }
    if os.path.exists(ARQUIVO_CONTROLE_BANCOS):
        try:
            with open(ARQUIVO_CONTROLE_BANCOS, "r", encoding="utf-8") as f:
                salvo = json.load(f)
                if isinstance(salvo, dict):
                    for k, v in salvo.items():
                        if isinstance(v, dict):
                            padrao[k] = v
        except Exception:
            pass
    return padrao

def salvar_controle_bancos(dados_bancos):
    """Grava permanentemente em controle_bancos.json."""
    for _ in range(3):
        try:
            with open(ARQUIVO_CONTROLE_BANCOS, "w", encoding="utf-8") as f:
                json.dump(dados_bancos, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.2)

def carregar_rascunho_fitid():
    """Carrega do disco apenas chaves compostas válidas (V2|Data|Valor|FITID|MEMO), descartando chaves antigas conflitantes."""
    if os.path.exists(ARQUIVO_RASCUNHO_FITID):
        try:
            with open(ARQUIVO_RASCUNHO_FITID, "r", encoding="utf-8") as f:
                dados = json.load(f)
                if isinstance(dados, dict):
                    limpo = {k: v for k, v in dados.items() if str(k).startswith("V2|") and isinstance(v, dict)}
                    if len(limpo) != len(dados):
                        salvar_rascunho_fitid(limpo)
                    return limpo
        except Exception:
            pass
    return {}

def salvar_rascunho_fitid(memoria_dict):
    """Persiste em disco o dicionário de seleções e edições."""
    for _ in range(3):
        try:
            with open(ARQUIVO_RASCUNHO_FITID, "w", encoding="utf-8") as f:
                json.dump(memoria_dict, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.2)

def valor_para_centavos(valor):
    """Converte valor monetário (float/int/Decimal/str) em centavos inteiros exatos usando ROUND_HALF_UP."""
    if valor is None or isinstance(valor, bool):
        return 0
    try:
        if isinstance(valor, Decimal):
            d = valor
        else:
            s = str(valor).strip().replace("R$", "").replace("\xa0", "").replace(" ", "")
            if "," in s and "." in s:
                s = s.replace(".", "").replace(",", ".")
            elif "," in s:
                s = s.replace(",", ".")
            d = Decimal(s)
        cents = (d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP)
        return int(cents)
    except (InvalidOperation, ValueError, TypeError):
        return 0


def centavos_para_valor(centavos):
    """Converte centavos inteiros para float com 2 casas decimais exatas."""
    return round(int(centavos) / 100.0, 2)


def formatar_reais_br(valor):
    """Formata um valor numérico como 'R$ 5.000,00'."""
    v = centavos_para_valor(valor_para_centavos(valor))
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def calcular_rateio_percentual_centavos(valor_bloco_centavos, percentual):
    """
    Divide `valor_bloco_centavos` em `(fatia_pct_cents, restante_cents)` usando Decimal ROUND_HALF_UP.
    Invariante garantido: `fatia_pct_cents + restante_cents == valor_bloco_centavos`.
    """
    total_c = int(valor_bloco_centavos)
    if total_c <= 0:
        return 0, 0
    try:
        pct_d = Decimal(str(percentual).replace(",", "."))
    except (InvalidOperation, ValueError, TypeError):
        return 0, total_c
    if pct_d <= 0:
        return 0, total_c
    if pct_d >= 100:
        return total_c, 0
    sub_c = int(
        (Decimal(total_c) * pct_d / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    sub_c = max(0, min(total_c, sub_c))
    return sub_c, total_c - sub_c


def gerar_assinatura_estavel_divisao(data_br, valor_original, memo_original):
    """
    Gera assinatura determinística independente de FITID (crítico para o Bradesco, cujo FITID
    muda entre exportações de períodos diferentes).
    """
    val_f = centavos_para_valor(valor_para_centavos(valor_original))
    memo_norm = sem_acentos(memo_original or "").strip()[:40]
    return f"{str(data_br or '').strip()}|{val_f:.2f}|{memo_norm}"


def gerar_divisao_id(data_br, valor_original, memo_original):
    """Gera hash curto determinístico (6 chars hex maiúsculos) da divisão sem depender de FITID."""
    assinatura = gerar_assinatura_estavel_divisao(data_br, valor_original, memo_original)
    return hashlib.sha1(assinatura.encode("utf-8")).hexdigest()[:6].upper()


def montar_tag_divisao(div_id, valor_original, parte, total_partes):
    """Monta a tag padronizada gravada no início do campo Observações (#notes) do Web Locação."""
    val_f = centavos_para_valor(valor_para_centavos(valor_original))
    return f"[DIV#{str(div_id).strip().upper()}|TOT:{val_f:.2f}|P{int(parte)}/{int(total_partes)}]"


def extrair_tag_divisao(texto_obs):
    """Extrai os metadados da tag `[DIV#...|TOT:...|P{i}/{n}]` de uma string de observação."""
    if not texto_obs:
        return None
    m = re.search(REGEX_TAG_DIVISAO, str(texto_obs))
    if not m:
        return None
    try:
        return {
            "div_id": m.group(1).upper(),
            "valor_original": round(float(m.group(2)), 2),
            "valor_original_cents": valor_para_centavos(m.group(2)),
            "parte": int(m.group(3)),
            "total_partes": int(m.group(4)),
        }
    except Exception:
        return None


def montar_observacao_weblocacao(row, preencher_obs=False):
    """
    Monta o texto final para o campo `#notes` (maxlength 499) do Web Locação.
    Para fatias divididas, a tag `[DIV#...]` vem SEMPRE no início, independentemente de `preencher_obs`.
    """
    div_id = str(row.get("Divisao_ID", "") or "").strip()
    obs_tag = str(row.get("Obs_WebLocacao", "") or "").strip()
    fitid = str(row.get("FITID", "") or "").strip()
    memo = str(row.get("Descrição Banco (MEMO)", "") or "").strip()

    if div_id and not obs_tag:
        obs_tag = montar_tag_divisao(
            div_id,
            row.get("Pai_Valor_Original", row.get("Valor (R$)", 0.0)),
            int(row.get("Divisao_Parte", 1) or 1),
            int(row.get("Divisao_Total_Partes", 1) or 1),
        )

    if obs_tag:
        if preencher_obs and (fitid or memo):
            extra = f" | OFX ID: {fitid} | {memo}"
            return (obs_tag + extra)[:499]
        return obs_tag[:499]

    if preencher_obs and (fitid or memo):
        return f"OFX ID: {fitid} | {memo}"[:499]
    return ""


def garantir_colunas_auxiliares_divisao(df):
    """Garante a presença das colunas auxiliares de divisão sem alterar a ordem de COLUNAS_PADRAO_DF."""
    defaults = {
        "Divisao_ID": "",
        "Pai_Chave_V2": "",
        "Pai_Valor_Original": 0.0,
        "Divisao_Parte": 0,
        "Divisao_Total_Partes": 0,
        "Obs_WebLocacao": "",
    }
    for col, val_def in defaults.items():
        if col not in df.columns:
            df[col] = val_def
    return df


def validar_fatias_divisao(valor_original, fatias, lista_categorias=None):
    """
    Valida uma proposta de divisão com aritmética exata em centavos inteiros.
    Retorna `(valido: bool, erros: list[str], resumo: dict)`.
    """
    opcoes_cat = lista_categorias or carregar_tipos_pagamento()
    cats_validas = {c for c in opcoes_cat if c != "Ignorar / Não Lançar"}
    total_orig_c = valor_para_centavos(valor_original)
    erros = []

    if total_orig_c <= 0:
        erros.append("O valor original do lançamento deve ser maior que zero.")
    if not fatias or len(fatias) < 2:
        erros.append("Informe pelo menos 2 fatias para subdividir o lançamento.")

    soma_c = 0
    for idx_f, fat in enumerate(fatias or [], start=1):
        val_c = int(fat["valor_cents"]) if "valor_cents" in fat else valor_para_centavos(fat.get("valor", 0.0))
        soma_c += val_c
        nome_f = str(fat.get("nome", "") or "").strip()
        cat_f = str(fat.get("categoria", "") or "").strip()
        grp_f = str(fat.get("grupo", "Pronto") or "").strip()

        if val_c <= 0:
            erros.append(f"Fatia {idx_f}: o valor deve ser maior que R$ 0,00.")
        if not nome_f:
            erros.append(f"Fatia {idx_f}: informe o Nome no Web Locação.")
        if not cat_f or cat_f == "Ignorar / Não Lançar" or cat_f not in cats_validas:
            erros.append(f"Fatia {idx_f}: selecione um Tipo de Pagamento válido (diferente de 'Ignorar / Não Lançar').")
        if grp_f not in ("Pronto", "Sócios", "Revisão"):
            erros.append(f"Fatia {idx_f}: aba/grupo inválido ('{grp_f}').")

    restante_c = total_orig_c - soma_c
    if restante_c != 0:
        if restante_c > 0:
            erros.append(f"Faltam {formatar_reais_br(centavos_para_valor(restante_c))} para fechar 100% do lançamento original.")
        else:
            erros.append(f"A soma excede o valor original em {formatar_reais_br(centavos_para_valor(abs(restante_c)))}.")

    resumo = {
        "total_original_cents": total_orig_c,
        "soma_cents": soma_c,
        "restante_cents": restante_c,
        "pct_alocado": (soma_c / total_orig_c * 100.0) if total_orig_c > 0 else 0.0,
    }
    return len(erros) == 0, erros, resumo


def validar_integridade_divisoes_para_envio(df_master, df_autorizados):
    """
    Trava pré-envio da Etapa 2: verifica todos os `Divisao_ID` presentes em `df_autorizados`
    e bloqueia se houver fatia irmã desmarcada, categoria inválida ou soma divergente do pai.
    """
    if df_autorizados is None or df_autorizados.empty or "Divisao_ID" not in df_autorizados.columns:
        return True, []

    div_ids_aut = [
        str(x).strip()
        for x in df_autorizados["Divisao_ID"].dropna().unique().tolist()
        if str(x).strip()
    ]
    if not div_ids_aut:
        return True, []

    nomes_abas = {"Pronto": "Prontos", "Sócios": "Sócios", "Revisão": "Equipe & Revisão", "Duplicidade": "Duplicidades"}
    erros = []
    for div_id in div_ids_aut:
        irmas_master = df_master[df_master["Divisao_ID"].astype(str).str.strip() == div_id]
        irmas_aut = df_autorizados[df_autorizados["Divisao_ID"].astype(str).str.strip() == div_id]

        total_partes = int(irmas_master["Divisao_Total_Partes"].max() or len(irmas_master))
        pai_val_c = valor_para_centavos(irmas_master["Pai_Valor_Original"].max() or 0.0)
        memo_pai = str(irmas_master.iloc[0].get("Descrição Banco (MEMO)", "")) if not irmas_master.empty else div_id

        faltantes = irmas_master.loc[~irmas_master.index.isin(irmas_aut.index)]
        if not faltantes.empty or len(irmas_aut) < total_partes:
            detalhes_falt = []
            for _, rf in faltantes.iterrows():
                aba_nm = nomes_abas.get(str(rf.get("Grupo", "")), str(rf.get("Grupo", "")))
                detalhes_falt.append(
                    f"parte {int(rf.get('Divisao_Parte', 0))}/{total_partes} ('{rf.get('Nome no Sistema', '')}' · "
                    f"{formatar_reais_br(rf.get('Valor (R$)', 0.0))}) na aba **{aba_nm}**"
                )
            info_falt = "; ".join(detalhes_falt) if detalhes_falt else f"apenas {len(irmas_aut)}/{total_partes} fatias selecionadas"
            erros.append(
                f"Divisão `#{div_id}` ({memo_pai[:35]} · {formatar_reais_br(centavos_para_valor(pai_val_c))}) está incompleta: "
                f"marque também {info_falt}."
            )
            continue

        soma_aut_c = sum(valor_para_centavos(v) for v in irmas_aut["Valor (R$)"].tolist())
        if pai_val_c > 0 and soma_aut_c != pai_val_c:
            erros.append(
                f"Divisão `#{div_id}` ({memo_pai[:35]}): soma autorizada ({formatar_reais_br(centavos_para_valor(soma_aut_c))}) "
                f"difere do valor original ({formatar_reais_br(centavos_para_valor(pai_val_c))})."
            )

    return len(erros) == 0, erros


def obter_chave_fitid(row):
    """
    Gera chave composta imutável (Data + Valor + FITID + Descrição) para que FITIDs repetidos
    pelo Bradesco nunca colidam. Para fatias de divisão, inclui `|DIV:{div_id}:{parte}/{total}`
    impedindo colisão entre duas fatias de mesmo valor (ex: R$ 500 + R$ 500).
    """
    fitid = str(row.get("FITID", "")).strip()
    data = str(row.get("Data", "")).strip()
    valor = f"{centavos_para_valor(valor_para_centavos(row.get('Valor (R$)', 0.0))):.2f}"
    memo_norm = sem_acentos(row.get("Descrição Banco (MEMO)", "")).strip()[:40]
    base = f"V2|{data}|{valor}|{fitid}|{memo_norm}"
    div_id = str(row.get("Divisao_ID", "") or "").strip().upper()
    parte = int(row.get("Divisao_Parte", 0) or 0)
    total_p = int(row.get("Divisao_Total_Partes", 0) or 0)
    if div_id and parte > 0 and total_p > 0:
        return f"{base}|DIV:{div_id}:{parte}/{total_p}"
    return base


def extrair_memo_de_chave_v2(chave_v2):
    """
    Extrai o trecho de MEMO normalizado (5ª parte) de uma chave composta 'V2|data|valor|fitid|memo[|DIV:...]'.
    Retorna string vazia se a chave não estiver no formato V2 esperado.
    """
    if not chave_v2:
        return ""
    s = str(chave_v2).strip()
    if not s.startswith("V2|"):
        return ""
    partes = s.split("|")
    if len(partes) < 5:
        return ""
    return sem_acentos(partes[4]).strip()[:40]

def registrar_na_memoria_fitid(df_m, indices=None, salvar_textos=False, salvar_grupo_manual=False):
    """Grava no session_state e em disco o estado dos itens. Ações de checkbox salvam apenas 'Lançar?'."""
    if "memoria_fitid" not in st.session_state:
        st.session_state["memoria_fitid"] = carregar_rascunho_fitid()

    lista_categorias = carregar_tipos_pagamento()
    alvo = df_m.loc[indices] if indices is not None else df_m
    for _, r in alvo.iterrows():
        ch = obter_chave_fitid(r)
        reg_atual = st.session_state["memoria_fitid"].get(ch, {})
        reg_atual["Lançar?"] = bool(r["Lançar?"])
        reg_atual["Grupo_Salvo"] = str(r["Grupo"])
        if salvar_grupo_manual:
            reg_atual["Grupo_Manual"] = str(r["Grupo"])
            reg_atual["Detalhe_Manual"] = str(r.get("Detalhe", ""))
        if salvar_textos:
            reg_atual["Nome no Sistema"] = str(r["Nome no Sistema"]).strip()
            reg_atual["Categoria"] = normalizar_categoria_valida(r["Categoria"], lista_categorias)
            reg_atual["Editado_Manualmente"] = True
        st.session_state["memoria_fitid"][ch] = reg_atual
    salvar_rascunho_fitid(st.session_state["memoria_fitid"])
    try:
        sincronizar_edicoes_na_memoria_historica(alvo)
    except Exception:
        pass

def construir_linhas_fatias_divisao(pai_snapshot, fatias, div_id=None, chave_v2_pai=None):
    """Constrói a lista de dicts das N fatias filhas a partir do snapshot do lançamento pai."""
    data_pai = str(pai_snapshot.get("Data", "")).strip()
    memo_pai = str(pai_snapshot.get("Descrição Banco (MEMO)", "")).strip()
    fitid_pai = str(pai_snapshot.get("FITID", "")).strip()
    val_orig_c = valor_para_centavos(pai_snapshot.get("Valor (R$)", 0.0))
    val_orig = centavos_para_valor(val_orig_c)
    d_id = str(div_id or gerar_divisao_id(data_pai, val_orig, memo_pai)).strip().upper()
    ch_pai = chave_v2_pai or obter_chave_fitid({
        "Data": data_pai,
        "Valor (R$)": val_orig,
        "FITID": fitid_pai,
        "Descrição Banco (MEMO)": memo_pai,
    })

    total_p = len(fatias)
    val_br = formatar_reais_br(val_orig)
    linhas = []
    for idx_f, fat in enumerate(fatias, start=1):
        val_c = int(fat["valor_cents"]) if "valor_cents" in fat else valor_para_centavos(fat.get("valor", 0.0))
        val_f = centavos_para_valor(val_c)
        nome_f = str(fat.get("nome", "") or "").strip()
        cat_f = str(fat.get("categoria", "Gastos gerais") or "").strip()
        grp_f = str(fat.get("grupo", "Pronto") or "Pronto").strip()
        lancar_f = bool(fat.get("lancar", True))
        tag_obs = montar_tag_divisao(d_id, val_orig, idx_f, total_p)
        linhas.append({
            "Lançar?": lancar_f,
            "Data": data_pai,
            "Descrição Banco (MEMO)": memo_pai,
            "Nome no Sistema": nome_f,
            "Valor (R$)": val_f,
            "Categoria": cat_f,
            "Grupo": grp_f,
            "Detalhe": f"Dividido ({idx_f}/{total_p} de {val_br} · #{d_id})",
            "FITID": fitid_pai,
            "Divisao_ID": d_id,
            "Pai_Chave_V2": ch_pai,
            "Pai_Valor_Original": val_orig,
            "Divisao_Parte": idx_f,
            "Divisao_Total_Partes": total_p,
            "Obs_WebLocacao": tag_obs,
        })
    return linhas


def remover_rascunho_divisao(chave_v2_pai, div_id=None):
    """Remove o rascunho de divisão (`Divisao_Rascunho`) da chave do pai e eventuais rascunhos das fatias."""
    memoria = st.session_state.get("memoria_fitid")
    if not isinstance(memoria, dict):
        memoria = carregar_rascunho_fitid()
    alterou = False
    if chave_v2_pai and chave_v2_pai in memoria and isinstance(memoria[chave_v2_pai], dict):
        if "Divisao_Rascunho" in memoria[chave_v2_pai]:
            if not div_id:
                div_id = memoria[chave_v2_pai]["Divisao_Rascunho"].get("div_id")
            memoria[chave_v2_pai].pop("Divisao_Rascunho", None)
            alterou = True
    if div_id:
        marcador = f"|DIV:{str(div_id).strip().upper()}:"
        for k_m in list(memoria.keys()):
            if marcador in k_m:
                memoria.pop(k_m, None)
                alterou = True
    if alterou:
        st.session_state["memoria_fitid"] = memoria
        salvar_rascunho_fitid(memoria)


def aplicar_divisao_no_df_e_persistencia(df_master, chave_v2_pai, fatias, banco_nome="OFX", nome_arquivo=""):
    """
    Aplica (ou atualiza) uma subdivisão validada em centavos sobre `df_master`,
    persiste `Divisao_Rascunho` na chave `V2|...` do pai em `rascunho_edicoes_fitid.json`
    e substitui o registro do pai pelas N fatias em `memoria_historica_atelier.json` (zero dupla contagem).
    Retorna `(df_novo, div_id)`.
    """
    df_work = garantir_colunas_auxiliares_divisao(df_master.copy())
    lista_categorias = carregar_tipos_pagamento()

    memoria = st.session_state.get("memoria_fitid")
    if not isinstance(memoria, dict):
        memoria = carregar_rascunho_fitid()

    # Localiza pai intacto OU fatias já existentes de uma divisão em edição
    idx_pai = None
    indices_remover = []
    pai_snapshot = None

    for idx_r, row_r in df_work.iterrows():
        div_r = str(row_r.get("Divisao_ID", "") or "").strip()
        pai_ch_r = str(row_r.get("Pai_Chave_V2", "") or "").strip()
        if not div_r and obter_chave_fitid(row_r) == chave_v2_pai:
            idx_pai = idx_r
            indices_remover.append(idx_r)
            pai_snapshot = {
                "Lançar?": bool(row_r.get("Lançar?", True)),
                "Data": str(row_r.get("Data", "")).strip(),
                "Descrição Banco (MEMO)": str(row_r.get("Descrição Banco (MEMO)", "")).strip(),
                "Nome no Sistema": str(row_r.get("Nome no Sistema", "")).strip(),
                "Valor (R$)": centavos_para_valor(valor_para_centavos(row_r.get("Valor (R$)", 0.0))),
                "Categoria": str(row_r.get("Categoria", "Gastos gerais")).strip(),
                "Grupo": str(row_r.get("Grupo", "Revisão")).strip(),
                "Detalhe": str(row_r.get("Detalhe", "")).strip(),
                "FITID": str(row_r.get("FITID", "")).strip(),
            }
            break
        if div_r and pai_ch_r == chave_v2_pai:
            if idx_pai is None:
                idx_pai = idx_r
            indices_remover.append(idx_r)

    if pai_snapshot is None:
        reg_pai_mem = memoria.get(chave_v2_pai, {})
        rasc_ant = reg_pai_mem.get("Divisao_Rascunho") if isinstance(reg_pai_mem, dict) else None
        if isinstance(rasc_ant, dict) and isinstance(rasc_ant.get("pai_snapshot"), dict):
            pai_snapshot = dict(rasc_ant["pai_snapshot"])
        elif indices_remover:
            r0 = df_work.loc[indices_remover[0]]
            pai_snapshot = {
                "Lançar?": True,
                "Data": str(r0.get("Data", "")).strip(),
                "Descrição Banco (MEMO)": str(r0.get("Descrição Banco (MEMO)", "")).strip(),
                "Nome no Sistema": str(r0.get("Nome no Sistema", "")).strip(),
                "Valor (R$)": centavos_para_valor(valor_para_centavos(r0.get("Pai_Valor_Original", 0.0))),
                "Categoria": "Gastos gerais",
                "Grupo": "Revisão",
                "Detalhe": "Restaurado da divisão",
                "FITID": str(r0.get("FITID", "")).strip(),
            }
        else:
            raise ValueError("Lançamento original não encontrado no extrato atual.")

    val_orig = centavos_para_valor(valor_para_centavos(pai_snapshot["Valor (R$)"]))
    fatias_norm = []
    for fat in fatias:
        val_c = int(fat["valor_cents"]) if "valor_cents" in fat else valor_para_centavos(fat.get("valor", 0.0))
        cat_n = normalizar_categoria_valida(fat.get("categoria", "Gastos gerais"), lista_categorias)
        fatias_norm.append({
            "nome": str(fat.get("nome", "") or "").strip(),
            "valor": centavos_para_valor(val_c),
            "valor_cents": val_c,
            "categoria": cat_n,
            "grupo": str(fat.get("grupo", "Pronto") or "Pronto").strip(),
            "lancar": bool(fat.get("lancar", True)),
        })

    ok_val, erros_val, _ = validar_fatias_divisao(val_orig, fatias_norm, lista_categorias=lista_categorias)
    if not ok_val:
        raise ValueError(" | ".join(erros_val))

    div_id = gerar_divisao_id(pai_snapshot["Data"], val_orig, pai_snapshot["Descrição Banco (MEMO)"])
    linhas_filhas = construir_linhas_fatias_divisao(pai_snapshot, fatias_norm, div_id=div_id, chave_v2_pai=chave_v2_pai)

    # Reconstrói DataFrame substituindo as linhas antigas pelas novas fatias na mesma posição
    pos_insercao = df_work.index.get_loc(indices_remover[0]) if indices_remover else len(df_work)
    df_sem_ant = df_work.drop(index=indices_remover)
    df_antes = df_sem_ant.iloc[:pos_insercao]
    df_depois = df_sem_ant.iloc[pos_insercao:]
    df_filhas = pd.DataFrame(linhas_filhas)
    for col in df_work.columns:
        if col not in df_filhas.columns:
            df_filhas[col] = ""
    df_filhas = df_filhas[df_work.columns]
    df_final = pd.concat([df_antes, df_filhas, df_depois], ignore_index=True)

    # Persiste Divisao_Rascunho DENTRO da chave V2|... do pai em rascunho_edicoes_fitid.json
    marcador_div = f"|DIV:{div_id}:"
    for k_old in list(memoria.keys()):
        if marcador_div in k_old:
            memoria.pop(k_old, None)
    reg_pai = dict(memoria.get(chave_v2_pai, {}))
    reg_pai["Divisao_Rascunho"] = {
        "div_id": div_id,
        "assinatura_estavel": gerar_assinatura_estavel_divisao(pai_snapshot["Data"], val_orig, pai_snapshot["Descrição Banco (MEMO)"]),
        "pai_snapshot": pai_snapshot,
        "fatias": fatias_norm,
        "atualizado_em": time.strftime("%d/%m/%Y %H:%M:%S"),
    }
    memoria[chave_v2_pai] = reg_pai
    st.session_state["memoria_fitid"] = memoria
    salvar_rascunho_fitid(memoria)

    # Atualiza memória histórica da IA: remove o pai e substitui pelas N fatias (sem dupla contagem)
    dados_ia = carregar_memoria_historica_ia()
    transacoes = dados_ia.get("transacoes", {})
    transacoes.pop(chave_v2_pai, None)
    for k_t in list(transacoes.keys()):
        t_v = transacoes.get(k_t)
        if marcador_div in k_t or (isinstance(t_v, dict) and str(t_v.get("divisao_id", "")).upper() == div_id):
            transacoes.pop(k_t, None)

    for lf in linhas_filhas:
        ch_f = obter_chave_fitid(lf)
        comp_f, data_iso_f = _extrair_competencia(lf["Data"])
        transacoes[ch_f] = {
            "chave": ch_f,
            "data": lf["Data"],
            "data_iso": data_iso_f,
            "competencia": comp_f,
            "valor": lf["Valor (R$)"],
            "memo": lf["Descrição Banco (MEMO)"],
            "nome_sistema": lf["Nome no Sistema"],
            "categoria": lf["Categoria"],
            "centro_custo": obter_centro_custo_categoria(lf["Categoria"]),
            "grupo": lf["Grupo"],
            "banco": banco_nome or "OFX",
            "arquivo": nome_arquivo,
            "origem": f"OFX ({banco_nome}) · Dividido #{div_id}",
            "divisao_id": div_id,
            "pai_chave_v2": chave_v2_pai,
            "pai_valor_original": val_orig,
            "divisao_parte": lf["Divisao_Parte"],
            "divisao_total_partes": lf["Divisao_Total_Partes"],
        }
    dados_ia["transacoes"] = transacoes
    salvar_memoria_historica_ia(dados_ia)

    return df_final, div_id


def desfazer_divisao_no_df_e_persistencia(df_master, div_id, banco_nome="OFX", nome_arquivo=""):
    """
    Desfaz uma divisão ativa antes da Etapa 2: remove as N fatias filhas e restaura o lançamento pai
    intacto no `df_master`, no `rascunho_edicoes_fitid.json` e na `memoria_historica_atelier.json`.
    Retorna `(df_restaurado, pai_snapshot)`.
    """
    div_id_norm = str(div_id or "").strip().upper()
    df_work = garantir_colunas_auxiliares_divisao(df_master.copy())

    memoria = st.session_state.get("memoria_fitid")
    if not isinstance(memoria, dict):
        memoria = carregar_rascunho_fitid()

    indices_filhos = df_work.index[df_work["Divisao_ID"].astype(str).str.strip().str.upper() == div_id_norm].tolist()
    chave_v2_pai = ""
    pai_snapshot = None

    if indices_filhos:
        chave_v2_pai = str(df_work.loc[indices_filhos[0], "Pai_Chave_V2"] or "").strip()

    for k_m, v_m in memoria.items():
        if isinstance(v_m, dict) and isinstance(v_m.get("Divisao_Rascunho"), dict):
            if str(v_m["Divisao_Rascunho"].get("div_id", "")).upper() == div_id_norm:
                chave_v2_pai = chave_v2_pai or k_m
                pai_snapshot = dict(v_m["Divisao_Rascunho"].get("pai_snapshot", {}))
                break

    if not pai_snapshot and indices_filhos:
        r0 = df_work.loc[indices_filhos[0]]
        pai_snapshot = {
            "Lançar?": True,
            "Data": str(r0.get("Data", "")).strip(),
            "Descrição Banco (MEMO)": str(r0.get("Descrição Banco (MEMO)", "")).strip(),
            "Nome no Sistema": str(r0.get("Nome no Sistema", "")).strip(),
            "Valor (R$)": centavos_para_valor(valor_para_centavos(r0.get("Pai_Valor_Original", 0.0))),
            "Categoria": "Gastos gerais",
            "Grupo": "Revisão",
            "Detalhe": "Divisão desfeita",
            "FITID": str(r0.get("FITID", "")).strip(),
        }

    if not pai_snapshot:
        raise ValueError(f"Divisão #{div_id_norm} não encontrada para desfazer.")

    # Restaura linha única do pai no DataFrame
    linha_pai = dict(pai_snapshot)
    linha_pai.update({
        "Divisao_ID": "",
        "Pai_Chave_V2": "",
        "Pai_Valor_Original": 0.0,
        "Divisao_Parte": 0,
        "Divisao_Total_Partes": 0,
        "Obs_WebLocacao": "",
    })
    pos_insercao = df_work.index.get_loc(indices_filhos[0]) if indices_filhos else len(df_work)
    df_sem_filhos = df_work.drop(index=indices_filhos)
    df_antes = df_sem_filhos.iloc[:pos_insercao]
    df_depois = df_sem_filhos.iloc[pos_insercao:]
    df_pai = pd.DataFrame([linha_pai])
    for col in df_work.columns:
        if col not in df_pai.columns:
            df_pai[col] = ""
    df_pai = df_pai[df_work.columns]
    df_final = pd.concat([df_antes, df_pai, df_depois], ignore_index=True)

    # Limpa Divisao_Rascunho e chaves filhas no rascunho
    chave_pai_efetiva = chave_v2_pai or obter_chave_fitid(linha_pai)
    remover_rascunho_divisao(chave_pai_efetiva, div_id=div_id_norm)

    # Atualiza memória histórica da IA: remove as N fatias e restaura o registro único do pai
    dados_ia = carregar_memoria_historica_ia()
    transacoes = dados_ia.get("transacoes", {})
    marcador_div = f"|DIV:{div_id_norm}:"
    for k_t in list(transacoes.keys()):
        t_v = transacoes.get(k_t)
        if marcador_div in k_t or (isinstance(t_v, dict) and str(t_v.get("divisao_id", "")).upper() == div_id_norm):
            transacoes.pop(k_t, None)

    comp_p, data_iso_p = _extrair_competencia(linha_pai["Data"])
    cat_p = linha_pai.get("Categoria") or "Gastos gerais"
    transacoes[chave_pai_efetiva] = {
        "chave": chave_pai_efetiva,
        "data": linha_pai["Data"],
        "data_iso": data_iso_p,
        "competencia": comp_p,
        "valor": centavos_para_valor(valor_para_centavos(linha_pai["Valor (R$)"])),
        "memo": linha_pai["Descrição Banco (MEMO)"],
        "nome_sistema": linha_pai.get("Nome no Sistema") or "Despesa",
        "categoria": cat_p,
        "centro_custo": obter_centro_custo_categoria(cat_p),
        "grupo": linha_pai.get("Grupo") or "Revisão",
        "banco": banco_nome or "OFX",
        "arquivo": nome_arquivo,
        "origem": f"OFX ({banco_nome})",
    }
    dados_ia["transacoes"] = transacoes
    salvar_memoria_historica_ia(dados_ia)

    return df_final, pai_snapshot


def aplicar_memoria_fitid(df):
    """Reaplica marcações, movimentações de aba ('Mover para'), divisões em rascunho e edições manuais."""
    if df.empty:
        return df
    if "memoria_fitid" not in st.session_state:
        st.session_state["memoria_fitid"] = carregar_rascunho_fitid()

    lista_categorias = carregar_tipos_pagamento()
    memoria = st.session_state["memoria_fitid"]

    # 1. Expande automaticamente lançamentos pais que possuem Divisao_Rascunho salva (e não foram bloqueados como duplicidade)
    tem_alguma_divisao = False
    if memoria:
        for _, row_chk in df.iterrows():
            ch_chk = obter_chave_fitid(row_chk)
            salvo_chk = memoria.get(ch_chk)
            if isinstance(salvo_chk, dict) and isinstance(salvo_chk.get("Divisao_Rascunho"), dict):
                det_chk = str(row_chk.get("Detalhe", ""))
                bloqueado_dup = (
                    row_chk.get("Grupo") == "Duplicidade"
                    and (
                        "Já consta no Web Locação" in det_chk
                        or "Já consta no Histórico Local" in det_chk
                        or "Já lançado anteriormente" in det_chk
                        or det_chk == "Estornado no mesmo dia"
                    )
                )
                if not bloqueado_dup:
                    tem_alguma_divisao = True
                    break

    if tem_alguma_divisao:
        df = garantir_colunas_auxiliares_divisao(df.copy())
        novas_linhas = []
        for _, row_e in df.iterrows():
            div_atual = str(row_e.get("Divisao_ID", "") or "").strip()
            ch_e = obter_chave_fitid(row_e)
            salvo_e = memoria.get(ch_e) if isinstance(memoria, dict) else None
            det_e = str(row_e.get("Detalhe", ""))
            bloqueado_dup = (
                row_e.get("Grupo") == "Duplicidade"
                and (
                    "Já consta no Web Locação" in det_e
                    or "Já consta no Histórico Local" in det_e
                    or "Já lançado anteriormente" in det_e
                    or det_e == "Estornado no mesmo dia"
                )
            )
            if (
                not div_atual
                and not bloqueado_dup
                and isinstance(salvo_e, dict)
                and isinstance(salvo_e.get("Divisao_Rascunho"), dict)
            ):
                rasc = salvo_e["Divisao_Rascunho"]
                fatias_salvas = rasc.get("fatias", [])
                if len(fatias_salvas) >= 2:
                    pai_snap = rasc.get("pai_snapshot") or row_e.to_dict()
                    linhas_f = construir_linhas_fatias_divisao(
                        pai_snap,
                        fatias_salvas,
                        div_id=rasc.get("div_id"),
                        chave_v2_pai=ch_e,
                    )
                    novas_linhas.extend(linhas_f)
                    continue
            novas_linhas.append(row_e.to_dict())
        df = pd.DataFrame(novas_linhas)
        df = garantir_colunas_auxiliares_divisao(df)

    for idx, row in df.iterrows():
        ch = obter_chave_fitid(row)
        desc_norm = sem_acentos(row.get("Descrição Banco (MEMO)", ""))
        eh_tarifa_pix = ("TARIFA BANCARIA" in desc_norm and "PIX" in desc_norm)

        if memoria and ch in memoria:
            salvo = memoria[ch]
            if salvo.get("Editado_Manualmente") and not eh_tarifa_pix:
                if salvo.get("Nome no Sistema"):
                    df.at[idx, "Nome no Sistema"] = salvo["Nome no Sistema"]
                if salvo.get("Categoria"):
                    df.at[idx, "Categoria"] = normalizar_categoria_valida(salvo["Categoria"], lista_categorias)

            # Precedência conservadora:
            # 1) Decisão manual explícita (Grupo_Manual) sempre prevalece (permite liberar manualmente se apagado no WL)
            # 2) Duplicidade vinda do Web Locação OU do Histórico Local força Lançar? = False
            # 3) Nunca auto-autoriza Lançar? de False para True sem ação explícita do usuário
            if salvo.get("Grupo_Manual") in ("Pronto", "Sócios", "Revisão", "Duplicidade"):
                grp_m = salvo["Grupo_Manual"]
                df.at[idx, "Grupo"] = grp_m
                if salvo.get("Detalhe_Manual"):
                    df.at[idx, "Detalhe"] = salvo["Detalhe_Manual"]
                if "Lançar?" in salvo:
                    df.at[idx, "Lançar?"] = bool(salvo["Lançar?"])
            elif row["Grupo"] == "Duplicidade":
                df.at[idx, "Grupo"] = "Duplicidade"
                df.at[idx, "Lançar?"] = False
                salvo["Lançar?"] = False
                salvo["Grupo_Salvo"] = "Duplicidade"
            elif "Lançar?" in salvo:
                # Preserva desmarcação do usuário, sem jamais promover False -> True automaticamente
                if bool(df.at[idx, "Lançar?"]):
                    df.at[idx, "Lançar?"] = bool(salvo["Lançar?"])

        if eh_tarifa_pix and not str(row.get("Divisao_ID", "") or "").strip():
            df.at[idx, "Nome no Sistema"] = "tarifa pix"
            df.at[idx, "Categoria"] = "Tarifa Pix"
        else:
            df.at[idx, "Categoria"] = normalizar_categoria_valida(df.at[idx, "Categoria"], lista_categorias)

    return df


# ==============================================================================
# BANCO HISTÓRICO PERMANENTE PARA CONSULTORIA IA (OFX + PLANILHAS + WEBLOCAÇÃO)
# ==============================================================================

def _inferir_nome_e_categoria_memo(memo_str, valor_float=0.0, data_str=""):
    """Infere Nome no Sistema, Tipo de Pagamento e Aba/Grupo a partir de uma descrição MEMO bruta."""
    desc = str(memo_str or "").strip().upper()
    desc_norm = sem_acentos(desc)
    lista_categorias = carregar_tipos_pagamento()

    if "TARIFA BANCARIA" in desc_norm and "PIX" in desc_norm:
        return "tarifa pix", "Tarifa Pix", "Pronto"

    if "LIVIA DE SOUZA SANT" in desc_norm:
        cat = "Prestadores de serviços" if valor_float >= 100 else ("Vale transporte" if valor_float >= 35 else "Alimentação na produção (café, lanches, água, etc)")
        return f"Livia De Souza Sant A {data_str[:5]}".strip(), cat, "Pronto"

    for ch_s, (n_s, c_s) in REGRAS_SOCIOS.items():
        if sem_acentos(ch_s) in desc_norm:
            return n_s, normalizar_categoria_valida(c_s, lista_categorias), "Sócios"

    nome_eq = next((n for n in EQUIPE if sem_acentos(n) in desc_norm), None)
    if nome_eq:
        dia_m = int(data_str[:2]) if len(data_str) >= 2 and data_str[:2].isdigit() else 1
        if valor_float <= 280:
            cat_e = "Vale transporte"
        elif 280 < valor_float <= 780 and 13 <= dia_m <= 22:
            cat_e = "Adiantametos - Vales"
        else:
            cat_e = "Folha de pagamento"
        return nome_eq.title(), cat_e, "Revisão"

    regras_cust = carregar_regras_customizadas()
    for k_c, (n_c, c_c) in reversed(list(regras_cust.items())):
        if sem_acentos(k_c) in desc_norm:
            return n_c, normalizar_categoria_valida(c_c, lista_categorias), "Pronto"

    for k_b, (n_b, c_b) in REGRAS_FORNECEDORES_BASE.items():
        if sem_acentos(k_b) in desc_norm:
            return n_b, normalizar_categoria_valida(c_b, lista_categorias), "Pronto"

    nome_limpo = re.sub(
        r'^(PIX ENVIADO DES:|PIX QR CODE \w+ DES:|PAGTO ELETRON\s+COBRANCA|TRANSFER[EÊ]NCIA ENVIADA PELO PIX\s*-\s*|PAGAMENTO DE BOLETO EFETUADO\s*-\s*|COMPRA NO D[EÉ]BITO\s*-\s*)\s*',
        '',
        desc,
        flags=re.IGNORECASE
    ).strip()
    nome_limpo = re.sub(r'\s*-\s*TRANSFER[EÊ]NCIA\s*\|\s*PIX.*$', '', nome_limpo, flags=re.IGNORECASE).strip()
    return (nome_limpo[:35].title() or "Despesa"), "Gastos gerais", "Revisão"


def _extrair_competencia(data_br):
    """Converte 'dd/mm/aaaa' em ('mm/aaaa', 'aaaa-mm-dd')."""
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", str(data_br or "").strip())
    if m:
        d, mes, ano = m.group(1), m.group(2), m.group(3)
        return f"{mes}/{ano}", f"{ano}-{mes}-{d}"
    return "N/D", ""


def carregar_memoria_historica_ia():
    """
    Carrega o banco histórico permanente de lançamentos (`memoria_historica_atelier.json`).
    Se o arquivo ainda não existir ou precisar ser enriquecido com os arquivos locais já salvos
    (`rascunho_edicoes_fitid.json`, `historico_lancados.json`), reconstrói e mescla automaticamente!
    """
    dados = {"transacoes": {}, "arquivos_importados": [], "atualizado_em": ""}
    if os.path.exists(ARQUIVO_MEMORIA_IA):
        try:
            with open(ARQUIVO_MEMORIA_IA, "r", encoding="utf-8") as f:
                lido = json.load(f)
                if isinstance(lido, dict) and isinstance(lido.get("transacoes"), dict):
                    dados = lido
        except Exception:
            pass

    transacoes = dados.get("transacoes", {})
    alterou = False
    hoje_iso = time.strftime("%Y-%m-%d")

    # Remove eventuais agendamentos futuros (> hoje) que tenham sido gravados por engano
    chaves_futuras = [k for k, v in transacoes.items() if isinstance(v, dict) and v.get("data_iso", "") > hoje_iso]
    if chaves_futuras:
        for kf in chaves_futuras:
            transacoes.pop(kf, None)
        alterou = True

    # Retroalimentação automática a partir de rascunho_edicoes_fitid.json e historico_lancados.json
    rascunho = carregar_rascunho_fitid()
    hist = carregar_historico()

    # Coleta chaves de lançamentos PAIS que possuem divisão ativa (rascunho) ou lançada (histórico),
    # para NUNCA coexistir pai + filhos somados na memória histórica da IA (evita dupla contagem!)
    chaves_pais_divididos = set()
    for k_r, v_r in rascunho.items():
        if isinstance(v_r, dict) and isinstance(v_r.get("Divisao_Rascunho"), dict):
            chaves_pais_divididos.add(k_r)
    for d_l in hist.get("divisoes_lancadas", []):
        if isinstance(d_l, dict) and d_l.get("chave_v2_pai"):
            chaves_pais_divididos.add(str(d_l["chave_v2_pai"]))
    for t_ex in list(transacoes.values()):
        if isinstance(t_ex, dict) and t_ex.get("pai_chave_v2"):
            chaves_pais_divididos.add(str(t_ex["pai_chave_v2"]))

    for ch_pai_rem in chaves_pais_divididos:
        if ch_pai_rem in transacoes:
            transacoes.pop(ch_pai_rem, None)
            alterou = True

    todas_chaves_v2 = set(rascunho.keys()) | {x for x in hist.get("fitids", []) if str(x).startswith("V2|")}

    for ch_v2 in todas_chaves_v2:
        if ch_v2 in chaves_pais_divididos:
            continue
        if ch_v2 in transacoes:
            # Atualiza nome/categoria se foi editado manualmente no rascunho
            info_r = rascunho.get(ch_v2, {})
            if info_r.get("Editado_Manualmente"):
                reg_ex = transacoes[ch_v2]
                if info_r.get("Nome no Sistema") and reg_ex.get("nome_sistema") != info_r["Nome no Sistema"]:
                    reg_ex["nome_sistema"] = info_r["Nome no Sistema"]
                    alterou = True
                if info_r.get("Categoria") and reg_ex.get("categoria") != info_r["Categoria"]:
                    reg_ex["categoria"] = info_r["Categoria"]
                    reg_ex["centro_custo"] = obter_centro_custo_categoria(info_r["Categoria"])
                    alterou = True
            continue

        partes = str(ch_v2).split("|")
        if len(partes) < 5:
            continue
        _, data_br, val_str, fitid_raw, memo_raw = partes[0], partes[1], partes[2], partes[3], partes[4]
        try:
            val_f = round(float(val_str), 2)
        except Exception:
            continue

        info_r = rascunho.get(ch_v2, {})
        nome_inf, cat_inf, grp_inf = _inferir_nome_e_categoria_memo(memo_raw, val_f, data_br)
        nome_final = info_r.get("Nome no Sistema") or nome_inf
        cat_final = info_r.get("Categoria") or cat_inf
        grp_final = info_r.get("Grupo_Manual") or info_r.get("Grupo_Salvo") or grp_inf
        comp, data_iso = _extrair_competencia(data_br)
        if data_iso and data_iso > hoje_iso:
            continue

        # Identifica banco provável pelo formato do FITID
        banco_prov = "Bradesco" if re.match(r"^N\d+[A-Z0-9]*$", str(fitid_raw)) else ("Stone / Nubank" if len(str(fitid_raw)) >= 20 else "OFX")

        transacoes[ch_v2] = {
            "chave": ch_v2,
            "data": data_br,
            "data_iso": data_iso,
            "competencia": comp,
            "valor": val_f,
            "memo": memo_raw,
            "nome_sistema": nome_final,
            "categoria": cat_final,
            "centro_custo": obter_centro_custo_categoria(cat_final),
            "grupo": grp_final,
            "banco": banco_prov,
            "origem": "Histórico OFX"
        }
        alterou = True

    # Inclui também registros explícitos de historico_lancados.json
    for reg_l in hist.get("registros_lancados", []):
        if not isinstance(reg_l, dict):
            continue
        ch_l = reg_l.get("chave_v2") or f"WL|{reg_l.get('data')}|{float(reg_l.get('valor', 0)):.2f}|{sem_acentos(reg_l.get('nome', ''))[:30]}"
        if ch_l in chaves_pais_divididos:
            continue
        if ch_l not in transacoes:
            d_br = str(reg_l.get("data", "")).strip()
            v_f = round(float(reg_l.get("valor", 0.0)), 2)
            nm_l = str(reg_l.get("nome", "")).strip()
            _, cat_l, grp_l = _inferir_nome_e_categoria_memo(nm_l, v_f, d_br)
            comp, data_iso = _extrair_competencia(d_br)
            transacoes[ch_l] = {
                "chave": ch_l,
                "data": d_br,
                "data_iso": data_iso,
                "competencia": comp,
                "valor": v_f,
                "memo": nm_l,
                "nome_sistema": nm_l,
                "categoria": reg_l.get("categoria") or cat_l,
                "centro_custo": obter_centro_custo_categoria(reg_l.get("categoria") or cat_l),
                "grupo": grp_l,
                "banco": reg_l.get("banco", "Web Locação"),
                "origem": "Lançado no Web Locação"
            }
            alterou = True

    dados["transacoes"] = transacoes
    if alterou:
        salvar_memoria_historica_ia(dados)
    return dados


def salvar_memoria_historica_ia(dados):
    """Salva o banco histórico permanente em `memoria_historica_atelier.json`."""
    dados["atualizado_em"] = time.strftime("%d/%m/%Y %H:%M:%S")
    for _ in range(3):
        try:
            with open(ARQUIVO_MEMORIA_IA, "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False, indent=2)
            break
        except Exception:
            time.sleep(0.2)


def registrar_df_ofx_na_memoria_historica(df_cat, banco_nome="OFX", nome_arquivo=""):
    """
    Salva todas as transações de um extrato OFX carregado no banco histórico permanente da IA,
    para que o usuário nunca mais precise recarregar o arquivo OFX em sessões futuras.
    """
    if df_cat is None or df_cat.empty:
        return 0
    dados = carregar_memoria_historica_ia()
    transacoes = dados.get("transacoes", {})
    arquivos = list(dados.get("arquivos_importados", []))
    novos_ou_atualizados = 0

    for _, row in df_cat.iterrows():
        det = str(row.get("Detalhe", ""))
        if det == "Estornado no mesmo dia" or "Transf. entre Contas" in det:
            continue
        ch = obter_chave_fitid(row)
        data_br = str(row.get("Data", "")).strip()
        val_f = centavos_para_valor(valor_para_centavos(row.get("Valor (R$)", 0.0)))
        if not data_br or val_f <= 0:
            continue
        comp, data_iso = _extrair_competencia(data_br)
        cat = str(row.get("Categoria", "Gastos gerais")).strip()
        nome_s = str(row.get("Nome no Sistema", "")).strip()
        memo_s = str(row.get("Descrição Banco (MEMO)", "")).strip()
        grp_s = str(row.get("Grupo", "Pronto")).strip()
        div_id_r = str(row.get("Divisao_ID", "") or "").strip().upper()
        pai_ch_r = str(row.get("Pai_Chave_V2", "") or "").strip()

        if div_id_r and pai_ch_r:
            transacoes.pop(pai_ch_r, None)

        reg_mem = {
            "chave": ch,
            "data": data_br,
            "data_iso": data_iso,
            "competencia": comp,
            "valor": val_f,
            "memo": memo_s,
            "nome_sistema": nome_s,
            "categoria": cat,
            "centro_custo": obter_centro_custo_categoria(cat),
            "grupo": grp_s,
            "banco": banco_nome or "OFX",
            "arquivo": nome_arquivo,
            "origem": f"OFX ({banco_nome}) · Dividido #{div_id_r}" if div_id_r else f"OFX ({banco_nome})"
        }
        if div_id_r:
            reg_mem["divisao_id"] = div_id_r
            reg_mem["pai_chave_v2"] = pai_ch_r
            reg_mem["pai_valor_original"] = centavos_para_valor(valor_para_centavos(row.get("Pai_Valor_Original", 0.0)))
            reg_mem["divisao_parte"] = int(row.get("Divisao_Parte", 0) or 0)
            reg_mem["divisao_total_partes"] = int(row.get("Divisao_Total_Partes", 0) or 0)

        transacoes[ch] = reg_mem
        novos_ou_atualizados += 1

    if nome_arquivo and nome_arquivo not in arquivos:
        arquivos.append(nome_arquivo)
    dados["transacoes"] = transacoes
    dados["arquivos_importados"] = arquivos[-50:]
    salvar_memoria_historica_ia(dados)
    return novos_ou_atualizados


def sincronizar_edicoes_na_memoria_historica(df_alvo):
    """Atualiza na memória histórica da IA qualquer edição de Nome, Categoria ou Aba feita pelo usuário na tabela."""
    if df_alvo is None or df_alvo.empty:
        return
    dados = carregar_memoria_historica_ia()
    transacoes = dados.get("transacoes", {})
    mudou = False
    for _, row in df_alvo.iterrows():
        ch = obter_chave_fitid(row)
        if ch in transacoes:
            cat = str(row.get("Categoria", "")).strip()
            nome_s = str(row.get("Nome no Sistema", "")).strip()
            grp_s = str(row.get("Grupo", "")).strip()
            if nome_s:
                transacoes[ch]["nome_sistema"] = nome_s
            if cat:
                transacoes[ch]["categoria"] = cat
                transacoes[ch]["centro_custo"] = obter_centro_custo_categoria(cat)
            if grp_s:
                transacoes[ch]["grupo"] = grp_s
            mudou = True
    if mudou:
        dados["transacoes"] = transacoes
        salvar_memoria_historica_ia(dados)


def registrar_planilha_na_memoria_historica(df_planilha, nome_arquivo="Planilha Contas a Pagar"):
    """
    Salva todas as linhas de uma planilha Contas a Pagar (.xlsx) importada na barra lateral
    dentro da memória histórica permanente da IA.
    """
    if df_planilha is None or df_planilha.empty:
        return 0
    if "DataPagamento" not in df_planilha.columns or "Valor" not in df_planilha.columns:
        return 0

    lista_categorias = carregar_tipos_pagamento()
    dados = carregar_memoria_historica_ia()
    transacoes = dados.get("transacoes", {})
    arquivos = list(dados.get("arquivos_importados", []))
    adicionados = 0

    for idx_r, r in df_planilha.iterrows():
        if pd.isna(r.get("DataPagamento")) or pd.isna(r.get("Valor")):
            continue
        try:
            d_br = pd.to_datetime(r["DataPagamento"]).strftime("%d/%m/%Y")
            v_f = round(abs(float(r["Valor"])), 2)
        except Exception:
            continue
        if v_f <= 0:
            continue

        nome_p = str(r.get("NomePagamento", "") or "").strip()
        tipo_p = str(r.get("TipoPagamento", "") or "").strip()
        cat_norm = normalizar_categoria_valida(tipo_p, lista_categorias) if tipo_p else "Gastos gerais"
        comp, data_iso = _extrair_competencia(d_br)
        ch_plan = f"XLSX|{d_br}|{v_f:.2f}|{sem_acentos(nome_p)[:35]}|{idx_r}"

        # Evita duplicar se já houver uma transação OFX no mesmo dia, mesmo valor e nome compatível
        ja_existe_ofx = any(
            t.get("data") == d_br and abs(float(t.get("valor", 0)) - v_f) < 0.01 and (
                sem_acentos(nome_p)[:10] in sem_acentos(t.get("nome_sistema", "")) or
                sem_acentos(t.get("nome_sistema", ""))[:10] in sem_acentos(nome_p)
            )
            for t in transacoes.values()
        )
        if ja_existe_ofx:
            continue

        grp_p = "Sócios" if obter_centro_custo_categoria(cat_norm) == "Sócios" else "Pronto"
        transacoes[ch_plan] = {
            "chave": ch_plan,
            "data": d_br,
            "data_iso": data_iso,
            "competencia": comp,
            "valor": v_f,
            "memo": nome_p,
            "nome_sistema": nome_p or cat_norm,
            "categoria": cat_norm,
            "centro_custo": obter_centro_custo_categoria(cat_norm),
            "grupo": grp_p,
            "banco": "Planilha Web Locação",
            "arquivo": nome_arquivo,
            "origem": "Planilha Contas a Pagar"
        }
        adicionados += 1

    if nome_arquivo and nome_arquivo not in arquivos:
        arquivos.append(nome_arquivo)
    dados["transacoes"] = transacoes
    dados["arquivos_importados"] = arquivos[-50:]
    salvar_memoria_historica_ia(dados)
    return adicionados


def registrar_lancamento_manual_raphinha(
    data_br,
    nome_sistema,
    valor,
    categoria,
    origem="Dinheiro / Lançamento via Raphinha",
    observacao=""
):
    """
    Registra um lançamento manual (ex: dinheiro fora do extrato bancário, retirada pessoal ditada por voz)
    diretamente na Memória Histórica Permanente do Atelier (`memoria_historica_atelier.json`)
    e devolve o registro padronizado (pronto também para disparo opcional no Web Locação).
    """
    lista_categorias = carregar_tipos_pagamento()
    cat_valida = normalizar_categoria_valida(categoria, lista_categorias)
    val_f = round(abs(float(valor)), 2)
    if val_f <= 0:
        raise ValueError("O valor do lançamento deve ser maior que zero.")

    data_limpa = str(data_br or "").strip()
    if re.fullmatch(r"\d{2}/\d{2}/\d{2}", data_limpa):
        data_limpa = f"{data_limpa[:6]}20{data_limpa[6:]}"
    comp, data_iso = _extrair_competencia(data_limpa)
    if not data_iso:
        data_limpa = time.strftime("%d/%m/%Y")
        comp, data_iso = _extrair_competencia(data_limpa)

    nome_limpo = str(nome_sistema or cat_valida).strip()
    cc = obter_centro_custo_categoria(cat_valida)
    grp = "Sócios" if cc == "Sócios" else "Pronto"
    stamp = int(time.time() * 1000) % 1000000
    ch_manual = f"MANUAL|{data_limpa}|{val_f:.2f}|{sem_acentos(nome_limpo)[:30]}|{stamp}"

    registro = {
        "chave": ch_manual,
        "data": data_limpa,
        "data_iso": data_iso,
        "competencia": comp,
        "valor": val_f,
        "memo": observacao.strip() or f"{origem} — {nome_limpo}",
        "nome_sistema": nome_limpo,
        "categoria": cat_valida,
        "centro_custo": cc,
        "grupo": grp,
        "banco": origem,
        "origem": origem
    }

    dados = carregar_memoria_historica_ia()
    dados.setdefault("transacoes", {})[ch_manual] = registro
    salvar_memoria_historica_ia(dados)
    return registro


