import os
import re
import json
import time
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
                    resultado = {
                        "fitids": fitids_limpos,
                        "chaves_data_valor": chaves_dv if isinstance(chaves_dv, list) else [],
                        "registros_lancados": registros if isinstance(registros, list) else []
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
    return {"fitids": [], "chaves_data_valor": [], "registros_lancados": []}


def salvar_no_historico_batch(novos_fitids, novas_chaves, novos_registros=None):
    hist = carregar_historico()
    fitids_set = set(hist.get("fitids", []))
    chaves_set = set(hist.get("chaves_data_valor", []))
    registros_lista = list(hist.get("registros_lancados", []))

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

    hist["fitids"] = list(fitids_set)
    hist["chaves_data_valor"] = list(chaves_set)
    hist["registros_lancados"] = registros_lista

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

def obter_chave_fitid(row):
    """Gera chave composta imutável (Data + Valor + FITID + Descrição) para que FITIDs repetidos pelo Bradesco nunca colidam."""
    fitid = str(row.get("FITID", "")).strip()
    data = str(row.get("Data", "")).strip()
    valor = f"{float(row.get('Valor (R$)', 0.0)):.2f}"
    memo_norm = sem_acentos(row.get("Descrição Banco (MEMO)", "")).strip()[:40]
    return f"V2|{data}|{valor}|{fitid}|{memo_norm}"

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

def aplicar_memoria_fitid(df):
    """Reaplica marcações, movimentações de aba ('Mover para') e edições manuais verificando a identidade completa da transação."""
    if df.empty:
        return df
    if "memoria_fitid" not in st.session_state:
        st.session_state["memoria_fitid"] = carregar_rascunho_fitid()

    lista_categorias = carregar_tipos_pagamento()
    memoria = st.session_state["memoria_fitid"]

    for idx, row in df.iterrows():
        ch = obter_chave_fitid(row)
        desc_norm = sem_acentos(row.get("Descrição Banco (MEMO)", ""))
        eh_tarifa_pix = ("TARIFA BANCARIA" in desc_norm and "PIX" in desc_norm)
        detalhe_atual = str(row.get("Detalhe", ""))
        confirmado_wl_agora = (row["Grupo"] == "Duplicidade" and "Já consta no Web Locação" in detalhe_atual)

        if memoria and ch in memoria:
            salvo = memoria[ch]
            if salvo.get("Editado_Manualmente") and not eh_tarifa_pix:
                if salvo.get("Nome no Sistema"):
                    df.at[idx, "Nome no Sistema"] = salvo["Nome no Sistema"]
                if salvo.get("Categoria"):
                    df.at[idx, "Categoria"] = normalizar_categoria_valida(salvo["Categoria"], lista_categorias)

            # Se a varredura em tempo real do Web Locação acabou de detectar que o item JÁ CONSTA no Web Locação,
            # ele vai obrigatoriamente para Duplicidades (a menos que o usuário tenha forçado 'Grupo_Manual' diferente após a varredura)
            if confirmado_wl_agora and salvo.get("Grupo_Manual") not in ("Pronto", "Sócios", "Revisão"):
                df.at[idx, "Grupo"] = "Duplicidade"
                df.at[idx, "Lançar?"] = False
                salvo["Lançar?"] = False
                salvo["Grupo_Salvo"] = "Duplicidade"
            elif salvo.get("Grupo_Manual") in ("Pronto", "Sócios", "Revisão", "Duplicidade"):
                grp_m = salvo["Grupo_Manual"]
                df.at[idx, "Grupo"] = grp_m
                if salvo.get("Detalhe_Manual"):
                    df.at[idx, "Detalhe"] = salvo["Detalhe_Manual"]
                if "Lançar?" in salvo:
                    df.at[idx, "Lançar?"] = bool(salvo["Lançar?"])
            elif row["Grupo"] == "Duplicidade" and salvo.get("Grupo_Salvo") != "Duplicidade":
                df.at[idx, "Lançar?"] = False
            elif row["Grupo"] != "Duplicidade" and salvo.get("Grupo_Salvo") == "Duplicidade":
                df.at[idx, "Lançar?"] = True
                salvo["Lançar?"] = True
                salvo["Grupo_Salvo"] = str(row["Grupo"])
            elif "Lançar?" in salvo:
                df.at[idx, "Lançar?"] = bool(salvo["Lançar?"])

        if eh_tarifa_pix:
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
    todas_chaves_v2 = set(rascunho.keys()) | {x for x in hist.get("fitids", []) if str(x).startswith("V2|")}

    for ch_v2 in todas_chaves_v2:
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

        partes = str(ch_v2).split("|", 4)
        if len(partes) < 5:
            continue
        _, data_br, val_str, fitid_raw, memo_raw = partes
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
        val_f = round(float(row.get("Valor (R$)", 0.0)), 2)
        if not data_br or val_f <= 0:
            continue
        comp, data_iso = _extrair_competencia(data_br)
        cat = str(row.get("Categoria", "Gastos gerais")).strip()
        nome_s = str(row.get("Nome no Sistema", "")).strip()
        memo_s = str(row.get("Descrição Banco (MEMO)", "")).strip()
        grp_s = str(row.get("Grupo", "Pronto")).strip()

        transacoes[ch] = {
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
            "origem": f"OFX ({banco_nome})"
        }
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


