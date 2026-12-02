import os
import base64
import unicodedata

# --- VERSÃO OFICIAL DO SISTEMA ---
VERSAO_SISTEMA = "v2.11"

# --- ARQUIVOS LOCAIS DE PERSISTÊNCIA ---
ARQUIVO_HISTORICO = "historico_lancados.json"
ARQUIVO_TIPOS_PAGAMENTO = "tipos_pagamento_weblocacao.json"
ARQUIVO_REGRAS_CUSTOM = "regras_customizadas.json"
ARQUIVO_RASCUNHO_FITID = "rascunho_edicoes_fitid.json"
ARQUIVO_CONTROLE_BANCOS = "controle_bancos.json"
ARQUIVO_ULTIMO_DRE = "ultimo_dre_weblocacao.xls"
ARQUIVO_META_DRE = "meta_dre_weblocacao.json"
ARQUIVO_MEMORIA_IA = "memoria_historica_atelier.json"
ARQUIVO_USUARIOS_AUTH = "usuarios_seguranca.json"

# --- MAPEAMENTO OFICIAL DE TIPOS DE PAGAMENTO -> CENTROS DE CUSTO ---
MAPA_CENTROS_CUSTO = {
    # Administrativo
    "Acessórios para locação": "Administrativo",
    "ÁGUA": "Administrativo",
    "Aluguel": "Administrativo",
    "Atividade recreativa para equipe": "Administrativo",
    "Cartão de Crédito": "Administrativo",
    "Cheque especial": "Administrativo",
    "Condomínio": "Administrativo",
    "Contabilidade": "Administrativo",
    "Despesas Jurídicas/ legais/ societárias": "Administrativo",
    "Empréstimo": "Administrativo",
    "ESTORNO": "Administrativo",
    "Gastos gerais": "Administrativo",
    "Impostos": "Administrativo",
    "IPTU": "Administrativo",
    "Juros bancários": "Administrativo",
    "Lavanderia": "Administrativo",
    "Luz": "Administrativo",
    "Materiais de consumo (limpeza, higiene e etc...)": "Administrativo",
    "Papelaria": "Administrativo",
    "Pontomais (sistema de controle de ponto)": "Administrativo",
    "Recepção (biscoito, café e etc)": "Administrativo",
    "Sistema Weblocação": "Administrativo",
    "Tarifa bancária": "Administrativo",
    "Tarifa Pix": "Administrativo",
    "Telefone e internet": "Administrativo",
    # Infraestrutura
    "Infraestrutura - Manutenções": "Infraestrutura",
    "Obras e instalações elétricas": "Infraestrutura",
    "Reparos e melhorias": "Infraestrutura",
    # Logística
    "Combustível": "Logística",
    "Manutenção e melhoria veicular": "Logística",
    "Mototaxi": "Logística",
    "Parcela financiamento veicular": "Logística",
    "Pedágios": "Logística",
    "Transporte GRI - VIX -VIX - GRI": "Logística",
    "Uber para colaboradoras": "Logística",
    # Marketing
    "Ensaios Fotográficos": "Marketing",
    "Mimos Clientes": "Marketing",
    "Tráfego pago": "Marketing",
    # Produção
    "Aquisição Maquinário": "Produção",
    "Aviamentos": "Produção",
    "Consignação": "Produção",
    "Manutenção maquinário": "Produção",
    "Produção - Manutenções": "Produção",
    "Produção - Reparos": "Produção",
    "Serviços extras": "Produção",
    "Tecido de teste": "Produção",
    "Tecido para confecção de vestido": "Produção",
    "Tecido para primeiro aluguel": "Produção",
    # RH
    "13º,férias, recisões": "RH",
    "Adiantametos - Vales": "RH",
    "Alimentação dos sócios fora de Guarapari": "RH",
    "Alimentação na produção (café, lanches, água, etc)": "RH",
    "Bonificações por desempenho": "RH",
    "Comissões": "RH",
    "Folha de pagamento": "RH",
    "Horas extras": "RH",
    "Prestadores de serviços": "RH",
    "Tributos": "RH",
    "Vale refeição": "RH",
    "Vale transporte": "RH",
    # Sócios
    "Pró-labore": "Sócios",
    "Retirada Amanda": "Sócios",
    "Retirada Raphael": "Sócios",
}


def obter_centro_custo_categoria(categoria):
    """Retorna o Centro de Custo correspondente a um Tipo de Pagamento."""
    if not categoria:
        return "Administrativo"
    cat_s = str(categoria).strip()
    if cat_s in MAPA_CENTROS_CUSTO:
        return MAPA_CENTROS_CUSTO[cat_s]
    cat_norm = sem_acentos(cat_s)
    for k, v in MAPA_CENTROS_CUSTO.items():
        if sem_acentos(k) == cat_norm:
            return v
    if "RETIRADA" in cat_norm or "PRO-LABORE" in cat_norm or "SOCIO" in cat_norm:
        return "Sócios"
    if "TECIDO" in cat_norm or "AVIAMENTO" in cat_norm or "MAQUINARIO" in cat_norm or "PRODUCAO" in cat_norm:
        return "Produção"
    if "COMBUSTIVEL" in cat_norm or "TRANSPORTE" in cat_norm or "UBER" in cat_norm or "MOTOTAXI" in cat_norm:
        return "Logística"
    if "FOLHA" in cat_norm or "VALE" in cat_norm or "TRIBUTO" in cat_norm or "PRESTADOR" in cat_norm or "COMISS" in cat_norm:
        return "RH"
    if "TRAFEGO" in cat_norm or "ENSAIO" in cat_norm or "MIMO" in cat_norm:
        return "Marketing"
    if "OBRA" in cat_norm or "INFRAESTRUTURA" in cat_norm:
        return "Infraestrutura"
    return "Administrativo"

# --- LOGO OFICIAL EMBUTIDO (SEM FUNDO) ---
LOGO_BASE64 = (
    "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"
    "Ln7QJAAAAAAAAAA="
)

def obter_data_uri_logo(tema="claro", variante="completo"):
    """
    Retorna o Data URI em alta definição do logo oficial sem fundo do Amanda Magalhães Atelier
    a partir da pasta 'assets_marca' (extraída de LOGO EM PNG), adaptando-se automaticamente ao Tema Claro ou Escuro.
    - tema='claro': assinatura em Taupe/Marrom Acinzentado (#6E5D54) e formas orgânicas em Rosé Nude (#E8CABB)
    - tema='escuro': assinatura e formas orgânicas em Marfim/Branco Puro sobre fundo escuro
    - variante='completo' (logo + formas orgânicas), 'assinatura' (só tipografia) ou 'simbolo' (só formas orgânicas)
    """
    mapa_arquivos = {
        ("claro", "completo"): "assets_marca/web_logo amanda-01.png",
        ("claro", "completo_duplo"): "assets_marca/web_logo amanda-02.png",
        ("claro", "assinatura"): "assets_marca/web_logo amanda-03.png",
        ("claro", "simbolo"): "assets_marca/web_logo amanda-04.png",
        ("escuro", "completo"): "assets_marca/web_logo amanda-09.png",
        ("escuro", "completo_duplo"): "assets_marca/web_logo amanda-10.png",
        ("escuro", "assinatura"): "assets_marca/web_logo amanda-11.png",
        ("escuro", "simbolo"): "assets_marca/web_logo amanda-12.png",
        ("claro", "icone_app"): "assets_marca/app_icon_atelier.png",
        ("escuro", "icone_app"): "assets_marca/app_icon_atelier.png",
        ("claro", "raphinha"): "assets_marca/web_raphinha_avatar.png",
        ("escuro", "raphinha"): "assets_marca/web_raphinha_avatar.png",
    }
    chave = (str(tema or "claro").lower(), str(variante or "completo").lower())
    caminho_preferido = mapa_arquivos.get(chave, "assets_marca/web_logo amanda-01.png")
    if os.path.exists(caminho_preferido):
        try:
            with open(caminho_preferido, "rb") as f:
                b64_img = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/png;base64,{b64_img}"
        except Exception:
            pass

    if os.path.exists("logo.png"):
        try:
            with open("logo.png", "rb") as f:
                b64_local = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/png;base64,{b64_local}"
        except Exception:
            pass
    return f"data:image/webp;base64,{LOGO_BASE64}"

def sem_acentos(texto):
    """Remove acentos e coloca em maiúsculas para comparação universal entre bancos."""
    if not texto:
        return ""
    nfd = unicodedata.normalize("NFD", str(texto))
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn").upper()

# --- TODOS OS 63 TIPOS DE PAGAMENTO CADASTRADOS NO WEB LOCAÇÃO (ATUALIZADO COM PLANILHA 14/11/2026) ---
TIPOS_PAGAMENTO_PADRAO = [
    "Ignorar / Não Lançar",
    # Administrativo (25 tipos)
    "Acessórios para locação",
    "ÁGUA",
    "Aluguel",
    "Atividade recreativa para equipe",
    "Cartão de Crédito",
    "Cheque especial",
    "Condomínio",
    "Contabilidade",
    "Despesas Jurídicas/ legais/ societárias",
    "Empréstimo",
    "ESTORNO",
    "Gastos gerais",
    "Impostos",
    "IPTU",
    "Juros bancários",
    "Lavanderia",
    "Luz",
    "Materiais de consumo (limpeza, higiene e etc...)",
    "Papelaria",
    "Pontomais (sistema de controle de ponto)",
    "Recepção (biscoito, café e etc)",
    "Sistema Weblocação",
    "Tarifa bancária",
    "Tarifa Pix",
    "Telefone e internet",
    # Infraestrutura (3 tipos)
    "Infraestrutura - Manutenções",
    "Obras e instalações elétricas",
    "Reparos e melhorias",
    # Logística (7 tipos)
    "Combustível",
    "Manutenção e melhoria veicular",
    "Mototaxi",
    "Parcela financiamento veicular",
    "Pedágios",
    "Transporte GRI - VIX -VIX - GRI",
    "Uber para colaboradoras",
    # Marketing (3 tipos)
    "Ensaios Fotográficos",
    "Mimos Clientes",
    "Tráfego pago",
    # Produção (10 tipos - incluindo Aquisição Maquinário e Manutenção maquinário)
    "Aquisição Maquinário",
    "Aviamentos",
    "Consignação",
    "Manutenção maquinário",
    "Produção - Manutenções",
    "Produção - Reparos",
    "Serviços extras",
    "Tecido de teste",
    "Tecido para confecção de vestido",
    "Tecido para primeiro aluguel",
    # RH (12 tipos)
    "13º,férias, recisões",
    "Adiantametos - Vales",
    "Alimentação dos sócios fora de Guarapari",
    "Alimentação na produção (café, lanches, água, etc)",
    "Bonificações por desempenho",
    "Comissões",
    "Folha de pagamento",
    "Horas extras",
    "Prestadores de serviços",
    "Tributos",
    "Vale refeição",
    "Vale transporte",
    # Sócios (3 tipos)
    "Pró-labore",
    "Retirada Amanda",
    "Retirada Raphael"
]

# --- REGRAS AUTOMÁTICAS DE FORNECEDORES (CALIBRADAS COM CONTAS_A_PAGAR_20261114_1200.XLSX) ---
REGRAS_FORNECEDORES_BASE = {
    # Tarifas, Impostos, Juros e Empréstimos Bancários
    "TARIFA BANCARIA LIQUIDACAO QRCODE PIX": ("tarifa pix", "Tarifa Pix"),
    "TARIFA BANCARIA TRANSF PGTO PIX": ("tarifa pix", "Tarifa Pix"),
    "TARIFA BANCARIA MAX": ("tarifas bancarias", "Tarifa bancária"),
    "IOF S/ UTILIZACAO": ("juros / iof limite", "Juros bancários"),
    "ENCARGOS LIMITE DE CRED": ("juros limite", "Juros bancários"),
    "ENCARGOS BANCARIOS": ("encargos bancarios", "Juros bancários"),
    "RECEITA FEDERAL": ("tributos receita federal", "Tributos"),
    "MINISTERIO DA FAZENDA": ("darf / simples nacional", "Tributos"),
    "SIMPLES NACIONAL": ("darf / simples nacional", "Tributos"),
    "CAIXA ECONOMICA FEDER": ("fgts / consignado", "Tributos"),
    "EXAME ADMISSIONAL": ("Exame admissional", "Tributos"),
    "OPERACAO CAPITAL GIRO": ("emprestimo", "Empréstimo"),
    "CAPITAL DE GIRO": ("Capital de giro", "Empréstimo"),
    "BRADESCO ADMIN": ("Consórcio", "Empréstimo"),
    "CONSORCIO": ("Consórcio", "Empréstimo"),
    "WANDERLEA DOS SANTOS": ("Empréstimo Vanderleia", "Empréstimo"),
    # Contas Fixas, Utilidades, Sistemas e Jurídico
    "EDP ESPIRITO SANTO": ("edp", "Luz"),
    "CESAN": ("agua cesan", "ÁGUA"),
    "PONTOMAIS": ("pontomais", "Pontomais (sistema de controle de ponto)"),
    "TELEFONICA BRASIL": ("telefone", "Telefone e internet"),
    "CONTA DE TELEFONE": ("Conta De Telefone", "Telefone e internet"),
    "BRASIL RADIOWAVE": ("internet produção", "Telefone e internet"),
    "ALUGUEL BLUECHIP": ("Alughey Vitória", "Aluguel"),
    "ALUGHEY": ("Alughey Vitória", "Aluguel"),
    "CAIXA DE PREVIDENCIA": ("Condominio vitoria", "Condomínio"),
    "SANDRA REGINA BUTKE": ("aluguel fabrica", "Aluguel"),
    "CONTABILIDADE": ("Contabilidade", "Contabilidade"),
    "CONTSERV PRESTACAO": ("Contabilidade", "Contabilidade"),
    "MKL IT SOLUTIONS": ("weblocação", "Sistema Weblocação"),
    "WEBLOCACAO": ("weblocação", "Sistema Weblocação"),
    "SINDICATO DAS EMPRESA": ("sindicato das empresas", "Despesas Jurídicas/ legais/ societárias"),
    "PROCESSO ROBERTA": ("Processo roberta", "Despesas Jurídicas/ legais/ societárias"),
    # Cartões de Crédito
    "GASTOS CARTAO DE CREDITO": ("Cartão de crédito", "Cartão de Crédito"),
    "PROVISAO GASTO CART CRED": ("Cartão de crédito", "Cartão de Crédito"),
    "RECEBTO PAGTO ANTEC G": ("Cartão de crédito", "Cartão de Crédito"),
    "FATURA CARTAO STONE": ("Cartão de crédito Stone", "Cartão de Crédito"),
    # Logística e Motoboys (Transporte GRI - VIX - VIX - GRI)
    "DANIEL DE AZEVEDO MAR": ("motouber daniel", "Transporte GRI - VIX -VIX - GRI"),
    "MOTOUBER DANIEL": ("motouber daniel", "Transporte GRI - VIX -VIX - GRI"),
    "EXPRESSO DANIEL": ("Expresso Daniel", "Transporte GRI - VIX -VIX - GRI"),
    "39 830 664 RODRIGO NU": ("Rodrigo motoboy mensal", "Transporte GRI - VIX -VIX - GRI"),
    "RODRIGO MOTOBOY": ("Rodrigo motoboy mensal", "Transporte GRI - VIX -VIX - GRI"),
    "WENDEL MACEDO PRIMO": ("wendell", "Transporte GRI - VIX -VIX - GRI"),
    "FARLEY JEFTER DE OLIV": ("Farley Jefter De Oliv", "Transporte GRI - VIX -VIX - GRI"),
    "UBER DO BRASIL": ("uber", "Transporte GRI - VIX -VIX - GRI"),
    "99 TECNOLOGIA": ("uber", "Transporte GRI - VIX -VIX - GRI"),
    # Combustível
    "POSTO ": ("combustivel", "Combustível"),
    "BECAR PETROLEO": ("combustivel", "Combustível"),
    "BECAR PETR LEO": ("combustivel", "Combustível"),
    "GUARAVE GUARAPARI VEI": ("combustivel", "Combustível"),
    # Aviamentos, Maquinário, Consignação e Tecidos (Produção)
    "FIO A FIO COMERCIAL": ("aviamentos fio a fio", "Aviamentos"),
    "ARMARINHO FIO FORTE": ("Armarinho fio forte", "Aviamentos"),
    "D S J LONDRINA ARMARI": ("D S J Londrina Armari", "Aviamentos"),
    "MARCIA MARIA ZANON": ("Marcia Maria Zanon Al", "Aviamentos"),
    "GS DE SOUZA COMERCIO": ("aviamentos", "Aviamentos"),
    "AIBR INSTITUICAO": ("aviamentos", "Aviamentos"),
    "MAREE INSTITUICAO": ("aviamentos", "Aviamentos"),
    "ERANIO HENRIQUE": ("aviamentos", "Aviamentos"),
    "MATERIAIS DE BORDADO": ("Materiais de bordado", "Aviamentos"),
    "ALFINETES": ("alfinetes", "Aviamentos"),
    "SAO CAETANO": ("tecidos sao caetano", "Tecido para confecção de vestido"),
    "SALMO CAETANO": ("tecidos sao caetano", "Tecido para confecção de vestido"),
    "PAULO VICTOR NAZARETH": ("Varejão dos tecidos", "Tecido para confecção de vestido"),
    "VAREJAO DOS TECIDOS": ("Varejão dos tecidos", "Tecido para confecção de vestido"),
    "MALHARIA COLMEIA": ("malharia colmeia", "Tecido para confecção de vestido"),
    "TECIDOS GLORIA": ("Tecidos", "Tecido para confecção de vestido"),
    "N L SAADE TECIDOS": ("Tecidos", "Tecido para confecção de vestido"),
    "LISBEL TECIDOS": ("Tecidos", "Tecido para confecção de vestido"),
    "MARIANA SCARAMUSSA": ("Mariana Scaramussa Ni", "Consignação"),
    "VANTUIR SOARES DO NAS": ("Vantuir Soares Do Nas", "Manutenção maquinário"),
    "FERRO DE PASSAR": ("Ferro de passar e sapata", "Aquisição Maquinário"),
    # Recepção (Água recepção, biscoitos, café)
    "DISK TOP DISTRIBUIDOR": ("copo de agua", "Recepção (biscoito, café e etc)"),
    "MILHOLI AGUAS": ("copo de agua", "Recepção (biscoito, café e etc)"),
    "AGUA RECEPCAO": ("Agua recepção", "Recepção (biscoito, café e etc)"),
    "BISCOITOS": ("Biscoitos", "Recepção (biscoito, café e etc)"),
    # Alimentação na Produção (Padaria, Lanches, iFood, Nonaka)
    "PADARIA E CONFEITARIA": ("Padaria", "Alimentação na produção (café, lanches, água, etc)"),
    "PADARIA": ("Padaria", "Alimentação na produção (café, lanches, água, etc)"),
    "CALDO DE CANA GARAPA": ("Caldo De Cana Garapa", "Alimentação na produção (café, lanches, água, etc)"),
    "IFOOD.COM": ("Ifood Pago Instituica", "Alimentação na produção (café, lanches, água, etc)"),
    "IFOOD PAGO INSTITUICA": ("Ifood Pago Instituica", "Alimentação na produção (café, lanches, água, etc)"),
    "NONAKA LTDA": ("Lanche fábrica", "Alimentação na produção (café, lanches, água, etc)"),
    "NONAKA": ("Lanche fábrica", "Alimentação na produção (café, lanches, água, etc)"),
    # Materiais de Consumo (Limpeza, Higiene, Descartáveis)
    "PTY*CLEAR PERFEC": ("Compra No Débito - Pty*Clear Perfec", "Materiais de consumo (limpeza, higiene e etc...)"),
    "CLEAR PERFEC": ("Compra No Débito - Pty*Clear Perfec", "Materiais de consumo (limpeza, higiene e etc...)"),
    "EXTRABOM": ("Extrabom - produtos de limpeza", "Materiais de consumo (limpeza, higiene e etc...)"),
    "MEGA COMERCIO": ("mega comércio", "Materiais de consumo (limpeza, higiene e etc...)"),
    "SACO DE LIXO": ("Saco de lixo, produto de limpeza e etc.", "Materiais de consumo (limpeza, higiene e etc...)"),
    "MATERIAIS DE LIMPEZA": ("Materiais de limpeza", "Materiais de consumo (limpeza, higiene e etc...)"),
    "PRODUTOS DE LIMPEZA": ("Produtos de limpeza", "Materiais de consumo (limpeza, higiene e etc...)"),
    "MATERIAL VARIADO": ("Material variado", "Materiais de consumo (limpeza, higiene e etc...)"),
    # Prestadores de Serviços e Folha Fixa
    "MARIA CORREA DA ROCHA": ("faxina semanal", "Prestadores de serviços"),
    "MARLUCI WERNER PAIVA": ("marluci plissado", "Prestadores de serviços"),
    "MARISMAR DAS GRACAS": ("Marismar Das Gracas F", "Prestadores de serviços"),
    "MARIA DAS DORES PACHE": ("Maria das Dores costura", "Prestadores de serviços"),
    "WALDIRENE IONE DE MEI": ("salario wal", "Folha de pagamento"),
    "DELZA ARAUJO LIMA": ("Pagamento Dona Delza", "Folha de pagamento"),
    # Papelaria, Infraestrutura e Obras
    "ELCY MARIA DE SOUZA": ("Papelaria", "Papelaria"),
    "PAPELARIA": ("Papelaria", "Papelaria"),
    "ENGEARTE SOLUCOES": ("Engenharte", "Obras e instalações elétricas"),
    "LEROY MERLIN": ("tintas leroy", "Obras e instalações elétricas"),
    "LUCAS ALVES SOBRINHO": ("Marcenaria", "Obras e instalações elétricas"),
    "LAMPADAS": ("Lâmpadas e etc", "Obras e instalações elétricas"),
    # Gastos Gerais e Farmácias Mapeadas na Planilha
    "DROGARIAS PACHEC": ("Compra No Débito - Drogarias Pachec", "Gastos gerais"),
    "DROGARIA COSTA E CORR": ("Drogaria Costa E Corr", "Gastos gerais"),
    "FARMACIA": ("Farmácia", "Gastos gerais"),
    "AERODOCES LTDA": ("Compra No Débito - Aerodoces Ltda", "Gastos gerais"),
    "COLIBRI GUARAPAR": ("Compra No Débito - Colibri Guarapar", "Gastos gerais"),
    "JIM.COM": ("Compra No Débito - Jim.Com* 5317697", "Gastos gerais"),
    "OSANA MARIA DE P": ("Compra No Débito - Osana Maria De P", "Gastos gerais"),
    "COMPROPAY LTDA": ("Compropay Ltda", "Gastos gerais"),
    "SUPERMERCADOS BH": ("Supermercados Bh Come", "Gastos gerais"),
    "TECNOPAR BRASIL": ("Tecnopar Brasil Comer", "Gastos gerais"),
    "MERCADAO DE NEGOCIOS": ("Mercadao De Negocios", "Gastos gerais"),
    "PIX MARKETPLACE": ("Pix Marketplace", "Gastos gerais"),
    "ADRIANA CRISTINA FERN": ("Adriana Cristina Fern", "Gastos gerais"),
    # Estornos Conhecidos
    "CAMILA USBERTI PEREIR": ("Camila Usberti Pereir", "ESTORNO"),
}

REGRAS_SOCIOS = {
    "AMANDA DE MEIRA": ("Retirada Amanda", "Retirada Amanda"),
    "HOTEL RAVELLY": ("Hotel Ravelly Ltda", "Retirada Amanda"),
    "NU PAGAMENTOS S/A": ("Nu Pagamentos S/A", "Retirada Amanda"),
    "RAPHAEL FROZI CAIADO": ("Retirada Raphael", "Retirada Raphael"),
    "TITULO DE CAPITALIZACAO": ("Capitalização", "Retirada Raphael"),
    "BRENO HENRIQUE DE MEI": ("Estorno Breno tráfego", "Tráfego pago"),
}

EQUIPE = [
    "MAYNAH", "AESHILEY", "DANIELA LIMA", "ODILAINE", "JEISSIANE",
    "JOSILENE", "LEILA PEREIRA", "NICOLY SILVA", "REGIANE FELIX",
    "VANDERLEA GUEDES", "JOSEANE LIMA", "WALCLEA MARIA",
    "LESLEY KATTHEN", "ISABELLI CABRAL", "LARA DE SOUZA", "LAVINIA SOUZA"
]

MESES_PT = {
    1: "janeiro", 2: "fevereiro", 3: "março", 4: "abril",
    5: "maio", 6: "junho", 7: "julho", 8: "agosto",
    9: "setembro", 10: "outubro", 11: "novembro", 12: "dezembro"
}

BANCOS_PRINCIPAIS = ["Bradesco", "Stone", "Nubank"]

COLUNAS_PADRAO_DF = [
    "Lançar?", "Data", "Descrição Banco (MEMO)", "Nome no Sistema",
    "Valor (R$)", "Categoria", "Grupo", "Detalhe", "FITID"
]

# --- CONSTANTES DE SUBDIVISÃO / RATEIO DE LANÇAMENTOS OFX ---
COLUNAS_AUX_DIVISAO = [
    "Divisao_ID",
    "Pai_Chave_V2",
    "Pai_Valor_Original",
    "Divisao_Parte",
    "Divisao_Total_Partes",
    "Obs_WebLocacao",
]
REGEX_TAG_DIVISAO = r"\[DIV#([0-9A-Fa-f]{6,12})\|TOT:(\d+\.\d{2})\|P(\d+)/(\d+)\]"
TOLERANCIA_SOMA_PCT = 0.0025
TOLERANCIA_SOMA_MAX_REAIS = 2.00
TOLERANCIA_SOMA_MIN_REAIS = 0.05
