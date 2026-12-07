import os
import re
import sys
import json
import time
import shutil
import tempfile
import subprocess

from persistencia import (
    salvar_tipos_sincronizados,
    salvar_no_historico_batch,
    obter_chave_fitid,
    eh_fitid_unico_confiavel,
    montar_observacao_weblocacao,
    gerar_assinatura_estavel_divisao,
    valor_para_centavos,
    centavos_para_valor,
    remover_rascunho_divisao
)

_CHROMIUM_PLAYWRIGHT_INSTALADO = False


def eh_ambiente_nuvem_headless():
    """
    Identifica se o sistema está executando em servidor Linux sem tela (ex.: Streamlit Cloud),
    onde o navegador precisa rodar em modo headless com flags de container (--no-sandbox).
    """
    if sys.platform.startswith("linux"):
        if not os.environ.get("DISPLAY"):
            return True
        if os.path.isdir("/mount/src") or os.environ.get("HOME") == "/home/appuser":
            return True
    return False


def _localizar_executavel_chromium_sistema():
    """Procura o binário Chromium/Chrome instalado no sistema (ex.: via packages.txt no Streamlit Cloud)."""
    candidatos = [
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
    ]
    for cam in candidatos:
        if cam and os.path.isfile(cam) and os.access(cam, os.X_OK):
            return cam
    return None


def _garantir_chromium_playwright(status_texto=None):
    """
    Garante que o binário do Chromium gerenciado pelo Playwright esteja disponível caso não exista
    Chromium instalado no sistema (fallback automático na primeira execução em ambiente nuvem).
    """
    global _CHROMIUM_PLAYWRIGHT_INSTALADO
    if _CHROMIUM_PLAYWRIGHT_INSTALADO:
        return
    if status_texto:
        status_texto.info("Preparando o motor de navegação Chromium no servidor da nuvem (primeira execução)...")
    try:
        res = subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
        if res.returncode == 0:
            _CHROMIUM_PLAYWRIGHT_INSTALADO = True
    except Exception:
        pass


def _obter_pasta_sessao_gravavel(pasta_sessao):
    """Retorna a pasta de sessão gravável (no Streamlit Cloud usa /tmp se o diretório do repo não for ideal)."""
    if eh_ambiente_nuvem_headless():
        pasta_tmp = os.path.join(tempfile.gettempdir(), "sessao_weblocacao_atelier")
        os.makedirs(pasta_tmp, exist_ok=True)
        return pasta_tmp
    os.makedirs(pasta_sessao, exist_ok=True)
    return pasta_sessao


def abrir_navegador_persistente(p, pasta_sessao, status_texto=None):
    """
    Abre o navegador persistente adaptado automaticamente ao ambiente:
    - Windows / macOS local: abre o Google Chrome real visível (headless=False) para uso interativo.
    - Servidor Linux na nuvem (Streamlit Cloud): usa o Chromium do sistema (packages.txt) ou Chromium
      do Playwright em modo headless=True com as flags seguras de container (--no-sandbox).
    """
    pasta_final = _obter_pasta_sessao_gravavel(pasta_sessao)

    if eh_ambiente_nuvem_headless():
        args_cloud = [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--window-size=1366,900",
        ]
        exec_sys = _localizar_executavel_chromium_sistema()
        opcoes_cloud = {
            "user_data_dir": pasta_final,
            "headless": True,
            "slow_mo": 40,
            "viewport": {"width": 1366, "height": 900},
            "args": args_cloud,
            "accept_downloads": True,
        }

        # 1ª tentativa: Chromium instalado pelo sistema via packages.txt (/usr/bin/chromium)
        if exec_sys:
            try:
                return p.chromium.launch_persistent_context(
                    executable_path=exec_sys,
                    **opcoes_cloud,
                )
            except Exception:
                pass

        # 2ª tentativa: Chromium gerenciado pelo Playwright (instalando sob demanda se ausente)
        try:
            return p.chromium.launch_persistent_context(**opcoes_cloud)
        except Exception as e_first:
            if "Executable doesn't exist" in str(e_first) or "playwright install" in str(e_first):
                _garantir_chromium_playwright(status_texto=status_texto)
                try:
                    return p.chromium.launch_persistent_context(**opcoes_cloud)
                except Exception as e_second:
                    raise RuntimeError(
                        "O servidor da nuvem ainda não concluiu a instalação do navegador Chromium. "
                        "Aguarde 1 minuto após a atualização ou execute pelo atalho local do computador "
                        "(`Abrir_Sistema_Atelier.vbs`). Detalhe técnico: " + str(e_second)
                    ) from e_second
            raise RuntimeError(
                "Não foi possível iniciar o navegador no servidor da nuvem. "
                "Tente novamente em instantes ou utilize o atalho local no computador (`Abrir_Sistema_Atelier.vbs`). "
                "Detalhe técnico: " + str(e_first)
            ) from e_first

    # Ambiente Local (Windows / macOS com interface gráfica): mantém o Chrome real visível
    opcoes_args = [
        "--disable-blink-features=AutomationControlled",
        "--start-maximized"
    ]
    ignorar_padrao = ["--no-sandbox", "--enable-automation"]
    try:
        context = p.chromium.launch_persistent_context(
            user_data_dir=pasta_final,
            channel="chrome",
            headless=False,
            slow_mo=80,
            no_viewport=True,
            args=opcoes_args,
            ignore_default_args=ignorar_padrao,
            accept_downloads=True
        )
    except Exception:
        context = p.chromium.launch_persistent_context(
            user_data_dir=pasta_final,
            headless=False,
            slow_mo=80,
            no_viewport=True,
            args=opcoes_args,
            ignore_default_args=ignorar_padrao,
            accept_downloads=True
        )
    return context


def navegar_seguro_weblocacao(page, url, status_texto=None):
    """
    Navega para uma rota do Web Locação usando wait_until='domcontentloaded' (mais rápido e resiliente que 'load')
    e realiza até 3 tentativas automáticas caso o servidor Azure do Web Locação apresente oscilação.
    """
    ultimo_erro = None
    for tentativa in range(1, 4):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            return
        except Exception as e:
            ultimo_erro = e
            msg_e = str(e)
            if tentativa < 3 and ("ERR_CONNECTION_TIMED_OUT" in msg_e or "Timeout" in msg_e or "ERR_NETWORK" in msg_e):
                if status_texto:
                    status_texto.warning(
                        f"⚠️ O servidor do Web Locação demorou para responder (tentativa {tentativa}/3). Reconectando em 3 segundos..."
                    )
                time.sleep(3)
            else:
                break

    if ultimo_erro and "ERR_CONNECTION_TIMED_OUT" in str(ultimo_erro):
        raise RuntimeError(
            "O servidor do Web Locação (www2.weblocacao.com.br — IP 13.85.82.0 na Microsoft Azure) "
            "não respondeu à conexão (ERR_CONNECTION_TIMED_OUT). "
            "O site do Web Locação está temporariamente fora do ar ou inacessível pela sua conexão de internet atual. "
            "Tente abrir https://www2.weblocacao.com.br em uma nova aba ou alternar a rede (ex: rotear 4G/5G) e tente novamente."
        )
    raise ultimo_erro

def executar_login_weblocacao(page, email_login, senha_login, status_texto=None):
    em_nuvem = eh_ambiente_nuvem_headless()
    if not em_nuvem:
        page.bring_to_front()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

    campo_login = page.locator('input[name="Login"], #Login').first
    if "Authentication/Login" in page.url or campo_login.is_visible():
        if status_texto:
            status_texto.info("Preenchendo credenciais e autenticando no Web Locação...")

        try:
            campo_login.wait_for(state="visible", timeout=10000 if em_nuvem else 25000)
        except Exception as e_cf:
            if em_nuvem:
                raise RuntimeError(
                    "O Web Locação exibiu a verificação de segurança humana (Cloudflare) antes da tela de login no servidor da nuvem. "
                    "Para varrer duplicidades, lançar despesas ou puxar DRE no Web Locação, abra o sistema pelo atalho local do seu PC "
                    "(`Atelier Local (Web Locacao)` / `Abrir_Sistema_Atelier.vbs` em `http://localhost:8505`), onde o Chrome abre na sua tela "
                    "e sincroniza tudo automaticamente com a nuvem."
                ) from e_cf
            raise

        campo_login.click()
        campo_login.fill(email_login)

        campo_senha = page.locator('input[name="Password"], #Password').first
        campo_senha.click()
        campo_senha.fill(senha_login)

        page.evaluate("""() => {
            const remember = document.querySelector('input[type="checkbox"][name*="Remember"], #login-form input[type="checkbox"]');
            if (remember && !remember.checked) remember.click();
        }""")

        max_tentativas = 15 if em_nuvem else 45
        for tentativa in range(max_tentativas):
            if "Authentication/Login" not in page.url:
                break

            esta_habilitado = page.evaluate("""() => {
                const btn = document.querySelector('#btLoginSite');
                const cfInput = document.querySelector('input[name="cf-turnstile-response"]');
                const temToken = cfInput && cfInput.value && cfInput.value.length > 10;
                return (btn && !btn.disabled) || temToken;
            }""")

            if esta_habilitado:
                page.evaluate("""() => {
                    const btn = document.querySelector('#btLoginSite');
                    if (btn) {
                        btn.disabled = false;
                        btn.click();
                    } else {
                        const form = document.querySelector('#login-form');
                        if (form) form.submit();
                    }
                }""")
                try:
                    page.wait_for_url(lambda u: "Authentication/Login" not in u, timeout=15000)
                    break
                except Exception:
                    pass

            if not em_nuvem and tentativa == 5 and status_texto:
                status_texto.warning("Verifique a janela do Chrome aberta: se o Cloudflare pedir confirmação, marque a caixinha e clique em Login.")

            time.sleep(1)

        if "Authentication/Login" in page.url:
            if em_nuvem:
                raise RuntimeError(
                    "O Web Locação exibiu a verificação de segurança humana (Cloudflare) no servidor da nuvem. "
                    "Como o servidor da nuvem não tem tela para clique humano, execute a varredura/lançamento pelo "
                    "atalho local no seu computador (`Abrir_Sistema_Atelier.vbs` ou `Iniciar_Automacao_Atelier.bat`), "
                    "onde o Chrome abre na sua tela para você confirmar o login."
                )
            raise RuntimeError(
                "Não foi possível concluir o login no Web Locação dentro do tempo limite. "
                "Verifique o e-mail/senha configurados em '04 · Configurações & Preferências' ou confirme o Cloudflare no Chrome."
            )

        try:
            page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass

def extrair_tipos_pagamento_da_pagina(page):
    """Lê todos os Tipos de Pagamento ativos direto do modal /Charge/edit?Id=0 no Web Locação."""
    opcoes = page.evaluate("""async () => {
        const lista = [];
        const coletarDeSelect = (sel) => {
            if (!sel) return;
            for (const opt of sel.options) {
                const t = (opt.textContent || opt.innerText || "").replace(/\\s+/g, " ").trim();
                if (t && opt.value && opt.value !== "0" && !t.toLowerCase().includes("todos os tipos")) {
                    lista.push(t);
                }
            }
        };
        coletarDeSelect(document.querySelector('#ChargeTypeId'));
        if (lista.length > 0) return lista;

        try {
            const resp = await fetch('/Charge/edit?Id=0');
            const html = await resp.text();
            const doc = new DOMParser().parseFromString(html, 'text/html');
            coletarDeSelect(doc.querySelector('#ChargeTypeId'));
        } catch (e) {}
        return lista;
    }""")
    if opcoes:
        return salvar_tipos_sincronizados(opcoes)
    return [], 0

def sincronizar_tipos_weblocacao(email_login, senha_login, status_texto=None):
    """Conecta ao Web Locação, extrai 100% dos Tipos de Pagamento cadastrados e atualiza o sistema."""
    from playwright.sync_api import sync_playwright

    pasta_sessao = os.path.join(os.getcwd(), "sessao_weblocacao")
    with sync_playwright() as p:
        context = abrir_navegador_persistente(p, pasta_sessao, status_texto=status_texto)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            if status_texto:
                status_texto.info("Conectando ao Web Locação para buscar Tipos de Pagamento...")
            navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Charge", status_texto)

            executar_login_weblocacao(page, email_login, senha_login, status_texto)
            if "Authentication/Login" in page.url or not page.url.rstrip("#/").endswith("/Charge"):
                navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Charge", status_texto)
            try:
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass

            novos, total_lidos = extrair_tipos_pagamento_da_pagina(page)
        finally:
            try:
                context.close()
            except Exception:
                pass
    return novos, total_lidos

def varrer_duplicidades_weblocacao(email_login, senha_login, data_inicio, data_fim, status_texto=None, datas_alvo=None):
    """
    Consulta em tempo real o Contas a Pagar (/Charge) do Web Locação no período do extrato OFX
    e retorna a lista exata de lançamentos existentes:
    [{"data": "dd/mm/aaaa", "valor": float, "nome": "nome no sistema", "observacoes": str, "codigo": str}, ...]

    `datas_alvo` (opcional): datas "dd/mm/aaaa" do OFX. Quando informado, lê as Observações
    (tag [DIV#...]) apenas dos lançamentos dessas datas via /Charge/edit?Id={codigo}.
    """
    from playwright.sync_api import sync_playwright

    registros_encontrados = []
    pasta_sessao = os.path.join(os.getcwd(), "sessao_weblocacao")
    ULTIMO_DIAGNOSTICO_VARREDURA.clear()
    ULTIMO_DIAGNOSTICO_VARREDURA.update({"enriquecimento": None, "motivo_excel": "", "excel_usado": False})

    with sync_playwright() as p:
        context = abrir_navegador_persistente(p, pasta_sessao, status_texto=status_texto)
        page = context.pages[0] if context.pages else context.new_page()
        navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Charge", status_texto)

        executar_login_weblocacao(page, email_login, senha_login, status_texto)
        if "Authentication/Login" in page.url or not page.url.rstrip("#/").endswith("/Charge"):
            navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Charge", status_texto)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass

        extrair_tipos_pagamento_da_pagina(page)

        if status_texto:
            status_texto.info(f"📅 Filtrando Contas a Pagar no Web Locação de **{data_inicio}** até **{data_fim}**...")

        # 1. Configura a tabela (#dt_basic) para exibir até 5000 registros de uma vez antes de clicar em Consultar
        try:
            page.evaluate("""() => {
                const selLen = document.querySelector('select[name$="_length"]');
                if (selLen) {
                    let opt5000 = Array.from(selLen.options).find(o => o.value === '5000');
                    if (!opt5000) {
                        opt5000 = document.createElement('option');
                        opt5000.value = '5000';
                        opt5000.text = '5000';
                        selLen.appendChild(opt5000);
                    }
                    selLen.value = '5000';
                    if (window.jQuery) window.jQuery(selLen).val('5000').trigger('change');
                }
                if (window.jQuery && window.jQuery.fn.DataTable && window.jQuery.fn.DataTable.isDataTable('#dt_basic')) {
                    window.jQuery('#dt_basic').DataTable().page.len(5000);
                }
            }""")
        except Exception:
            pass

        # 2. Preenche obrigatoriamente Data Início e Data Fim no filtro da página /Charge (que por padrão abre apenas na semana atual!)
        try:
            seletores_ini = ["#dateStart_filter", "input[name*='start' i]", "input[name*='inicio' i]"]
            seletores_fim = ["#dateEnd_filter", "input[name*='end' i]", "input[name*='fim' i]"]
            sel_ini_ativo = next((s for s in seletores_ini if page.locator(s).count() > 0), None)
            sel_fim_ativo = next((s for s in seletores_fim if page.locator(s).count() > 0), None)

            if sel_ini_ativo and sel_fim_ativo:
                _preencher_data_datepicker_dre(page, sel_ini_ativo, data_inicio)
                _preencher_data_datepicker_dre(page, sel_fim_ativo, data_fim)
            else:
                # Fallback: pega os 2 primeiros inputs datepicker visíveis no cabeçalho de filtro
                page.evaluate("""([dIni, dFim]) => {
                    const inputs = Array.from(document.querySelectorAll('input.datepicker, input.hasDatepicker, input[id*="date" i]'));
                    if (inputs.length >= 2) {
                        if (window.jQuery && window.jQuery.fn.datepicker) {
                            window.jQuery(inputs[0]).datepicker('setDate', dIni).val(dIni).trigger('change');
                            window.jQuery(inputs[1]).datepicker('setDate', dFim).val(dFim).trigger('change');
                        } else {
                            inputs[0].value = dIni;
                            inputs[1].value = dFim;
                        }
                    }
                }""", [data_inicio, data_fim])
        except Exception:
            pass

        # 3. Clica no botão Consultar (a#btnSearch) capturando a resposta AJAX real do DataTables
        resposta_texto = ""
        try:
            btn_s = page.locator("a#btnSearch, button#btnSearch").first
            if btn_s.is_visible():
                try:
                    with page.expect_response(lambda r: "getajaxdata" in r.url.lower(), timeout=25000) as resp_info:
                        btn_s.click()
                    resposta_texto = resp_info.value.text()
                except Exception:
                    btn_s.click()
                try:
                    page.wait_for_load_state("networkidle", timeout=20000)
                except Exception:
                    pass
                time.sleep(1.0)
        except Exception:
            pass

        # 4. Lê também direto da API interna do DataTables (#dt_basic) e do DOM renderizado para garantir 100% dos registros
        try:
            dados_dt_js = page.evaluate("""() => {
                if (window.jQuery && window.jQuery.fn.DataTable && window.jQuery.fn.DataTable.isDataTable('#dt_basic')) {
                    const arr = window.jQuery('#dt_basic').DataTable().rows().data().toArray();
                    if (arr && arr.length > 0) return JSON.stringify({aaData: Array.from(arr)});
                }
                return "";
            }""")
            if dados_dt_js and len(dados_dt_js) > len(resposta_texto or ""):
                resposta_texto = dados_dt_js
        except Exception:
            pass

        if not resposta_texto:
            url_consulta = (
                f"/Charge/getajaxdata?IdStore=221&dateStart={data_inicio}&dateEnd={data_fim}"
                f"&startDate={data_inicio}&endDate={data_fim}"
                f"&sEcho=1&iDisplayStart=0&iDisplayLength=5000&start=0&length=5000"
            )
            resposta_texto = page.evaluate(f"""async () => {{
                try {{
                    const resp = await fetch("{url_consulta}");
                    return await resp.text();
                }} catch(e) {{
                    return "";
                }}
            }}""")

        try:
            with open("ultima_varredura_weblocacao.txt", "w", encoding="utf-8") as f_dbg:
                f_dbg.write(resposta_texto or "")
        except Exception:
            pass

        registros_encontrados = extrair_registros_weblocacao(resposta_texto)

        # 5. Complementa com as linhas HTML da tabela caso haja alguma linha extra no DOM
        try:
            html_tabela = page.evaluate("""() => {
                const tbl = document.querySelector('#dt_basic tbody') || document.querySelector('table tbody');
                return tbl ? tbl.innerHTML : '';
            }""")
            if html_tabela:
                regs_html = extrair_registros_weblocacao(html_tabela)
                if len(regs_html) > len(registros_encontrados):
                    # Preserva o código interno (vindo do JSON) nas linhas HTML, casando 1-para-1 por data + valor
                    pool_cod = [r for r in registros_encontrados if r.get("codigo")]
                    for reg_h in regs_html:
                        if reg_h.get("codigo"):
                            continue
                        for i_c, reg_c in enumerate(pool_cod):
                            if reg_c["data"] == reg_h["data"] and abs(float(reg_c["valor"]) - float(reg_h["valor"])) < 0.01:
                                reg_h["codigo"] = reg_c["codigo"]
                                pool_cod.pop(i_c)
                                break
                    registros_encontrados = regs_html
        except Exception:
            pass

        # 6. Enriquecimento com Observações (tag [DIV#...]) lendo /Charge/edit?Id={codigo} das datas do OFX
        if datas_alvo:
            try:
                ULTIMO_DIAGNOSTICO_VARREDURA["enriquecimento"] = _enriquecer_observacoes_por_codigo(
                    page, registros_encontrados, datas_alvo, status_texto=status_texto
                )
            except Exception:
                ULTIMO_DIAGNOSTICO_VARREDURA["enriquecimento"] = {"consultados": 0, "com_obs": 0, "falhas": 0}

        # 7. Fallback: Observações via exportação Excel da tela /Charge (apenas se ainda não houver nenhuma)
        tem_obs_populada = any(str(r.get("observacoes", "") or "").strip() for r in registros_encontrados)
        if not tem_obs_populada:
            try:
                ULTIMO_DIAGNOSTICO_VARREDURA["excel_usado"] = True
                regs_excel = _extrair_registros_excel_charge(page, diagnostico=ULTIMO_DIAGNOSTICO_VARREDURA)
                if regs_excel:
                    if len(regs_excel) >= len(registros_encontrados):
                        registros_encontrados = regs_excel
                    else:
                        # Mescla observações do Excel nos registros já coletados
                        pool_ex = list(regs_excel)
                        for reg_r in registros_encontrados:
                            for i_ex, reg_ex in enumerate(pool_ex):
                                if (
                                    reg_ex["data"] == reg_r["data"]
                                    and abs(float(reg_ex["valor"]) - float(reg_r["valor"])) < 0.01
                                ):
                                    if reg_ex.get("observacoes"):
                                        reg_r["observacoes"] = reg_ex["observacoes"]
                                    pool_ex.pop(i_ex)
                                    break
            except Exception as e_ex:
                ULTIMO_DIAGNOSTICO_VARREDURA["motivo_excel"] = f"erro inesperado no fallback Excel ({type(e_ex).__name__})"

        context.close()
    return registros_encontrados


ULTIMO_DIAGNOSTICO_VARREDURA = {}

_JS_LER_OBSERVACOES_POR_CODIGO = """async ([codigos, lote, timeoutMs]) => {
    const resultados = [];
    const lerUm = async (cod) => {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), timeoutMs);
        try {
            const resp = await fetch('/Charge/edit?Id=' + encodeURIComponent(cod), {
                credentials: 'include', signal: ctrl.signal
            });
            if (!resp.ok) return {codigo: cod, ok: false, notes: '', erro: 'HTTP ' + resp.status};
            const html = await resp.text();
            const doc = new DOMParser().parseFromString(html, 'text/html');
            const el = doc.querySelector('#notes, textarea[name="Notes"]');
            const txt = el ? (el.value || el.textContent || el.getAttribute('value') || '') : '';
            return {codigo: cod, ok: true, notes: txt};
        } catch (e) {
            return {codigo: cod, ok: false, notes: '', erro: String(e)};
        } finally {
            clearTimeout(timer);
        }
    };
    for (let i = 0; i < codigos.length; i += lote) {
        const fatia = codigos.slice(i, i + lote);
        const parcial = await Promise.all(fatia.map(lerUm));
        resultados.push(...parcial);
    }
    return resultados;
}"""


def obter_ultimo_diagnostico_varredura():
    """Retorna uma cópia do diagnóstico da última varredura (enriquecimento + motivo do fallback Excel)."""
    return dict(ULTIMO_DIAGNOSTICO_VARREDURA)


def _enriquecer_observacoes_por_codigo(page, registros, datas_alvo, status_texto=None, limite=400, lote=8):
    """
    Lê o campo Observações (#notes) de cada lançamento do Web Locação via /Charge/edit?Id={codigo}
    (rota validada) para recuperar a tag [DIV#...|TOT:...|Pi/n] das fatias subdivididas.

    - Consulta APENAS registros com `codigo`, sem `observacoes` e com `data` em `datas_alvo`.
    - Requisições em lotes paralelos (Promise.all) num único page.evaluate, com timeout por item.
    - Falha em um item não interrompe os demais.
    Retorna {"consultados": n, "com_obs": m, "falhas": k}.
    """
    resumo = {"consultados": 0, "com_obs": 0, "falhas": 0}
    datas_set = {str(d).strip() for d in (datas_alvo or []) if str(d).strip()}
    if not datas_set or not registros:
        return resumo

    alvos = [
        r for r in registros
        if isinstance(r, dict)
        and str(r.get("codigo", "") or "").strip()
        and not str(r.get("observacoes", "") or "").strip()
        and str(r.get("data", "")).strip() in datas_set
    ][: max(0, int(limite))]
    if not alvos:
        return resumo

    if status_texto:
        try:
            status_texto.info(f"🔎 Lendo observações de {len(alvos)} lançamentos do Web Locação...")
        except Exception:
            pass

    codigos = list(dict.fromkeys(str(r["codigo"]).strip() for r in alvos))
    resumo["consultados"] = len(codigos)
    try:
        resultados = page.evaluate(_JS_LER_OBSERVACOES_POR_CODIGO, [codigos, max(1, int(lote)), 10000]) or []
    except Exception:
        resumo["falhas"] = len(codigos)
        return resumo

    por_codigo = {}
    for res in resultados:
        if not isinstance(res, dict):
            continue
        cod = str(res.get("codigo", "")).strip()
        if not cod:
            continue
        if not res.get("ok"):
            resumo["falhas"] += 1
            continue
        por_codigo[cod] = str(res.get("notes", "") or "").strip()

    # Códigos sem nenhuma resposta também contam como falha
    respondidos = {str(r.get("codigo", "")).strip() for r in resultados if isinstance(r, dict)}
    resumo["falhas"] += sum(1 for c in codigos if c not in respondidos)

    for reg in alvos:
        obs_lida = por_codigo.get(str(reg["codigo"]).strip(), "")
        if obs_lida:
            reg["observacoes"] = obs_lida
    resumo["com_obs"] = sum(1 for c in codigos if por_codigo.get(c))
    return resumo


def _extrair_registros_excel_charge(page, diagnostico=None):
    """
    Tenta baixar o Excel da página /Charge (Contas a Pagar) que contém a coluna `Observacoes`
    (oculta na tabela visual #dt_basic) e devolve [{"data", "valor", "nome", "tipo", "observacoes"}].
    Em caso de indisponibilidade ou timeout, retorna lista vazia e registra o motivo em
    `diagnostico["motivo_excel"]` (quando um dict for informado).
    """
    import pandas as pd

    def _falha(motivo):
        if isinstance(diagnostico, dict):
            diagnostico["motivo_excel"] = motivo
        return []

    btn_excel = page.locator(
        'a#btnExcel, button#btnExcel, a[href*="Excel" i], a:has(.fa-file-excel-o), button:has(.fa-file-excel-o)'
    ).first
    try:
        visivel = btn_excel.is_visible()
    except Exception:
        visivel = False
    if not visivel:
        return _falha("botão Excel não encontrado na tela /Charge")

    caminho_tmp = os.path.join(tempfile.gettempdir(), f"weblocacao_charge_varredura_{int(time.time() * 1000)}.xlsx")
    try:
        try:
            with page.expect_download(timeout=15000) as dl_info:
                btn_excel.click()
            dl = dl_info.value
            dl.save_as(caminho_tmp)
        except Exception as e_dl:
            return _falha(f"timeout/erro no download do Excel ({type(e_dl).__name__})")
        try:
            df_ex = pd.read_excel(caminho_tmp)
        except Exception as e_rd:
            return _falha(f"Excel baixado mas ilegível ({type(e_rd).__name__})")
    finally:
        try:
            if os.path.exists(caminho_tmp):
                os.remove(caminho_tmp)
        except Exception:
            pass

    if df_ex is None or df_ex.empty:
        return _falha("Excel baixado sem linhas")

    cols_map = {re.sub(r"\s+", "", str(c)).lower(): c for c in df_ex.columns}
    col_data = (
        cols_map.get("datavencimento")
        or cols_map.get("datapagamento")
        or cols_map.get("vencimento")
        or cols_map.get("data")
    )
    col_valor = cols_map.get("valor") or cols_map.get("price") or cols_map.get("total")
    col_nome = cols_map.get("nomepagamento") or cols_map.get("nome") or cols_map.get("descricao")
    col_tipo = cols_map.get("tipopagamento") or cols_map.get("tipo")
    col_obs = cols_map.get("observacoes") or cols_map.get("observacao") or cols_map.get("notes") or cols_map.get("obs")

    if not col_data or not col_valor:
        return _falha("colunas de Data/Valor ausentes no Excel")
    if not col_obs and isinstance(diagnostico, dict):
        diagnostico["motivo_excel"] = "coluna de Observações ausente no Excel"

    saida = []
    for _, r in df_ex.iterrows():
        d_raw = r.get(col_data)
        v_raw = r.get(col_valor)
        if pd.isna(d_raw) or pd.isna(v_raw):
            continue
        if hasattr(d_raw, "strftime"):
            d_br = d_raw.strftime("%d/%m/%Y")
        else:
            d_br = _normalizar_data_br(d_raw)
        v_f = _normalizar_valor_br(v_raw)
        if not d_br or v_f is None or v_f <= 0:
            continue
        nm = "" if (not col_nome or pd.isna(r.get(col_nome))) else str(r.get(col_nome)).strip()
        tp = "" if (not col_tipo or pd.isna(r.get(col_tipo))) else str(r.get(col_tipo)).strip()
        obs = "" if (not col_obs or pd.isna(r.get(col_obs))) else str(r.get(col_obs)).strip()
        saida.append({
            "data": d_br,
            "valor": round(float(v_f), 2),
            "nome": nm,
            "tipo": tp,
            "observacoes": obs,
        })
    return saida


def _normalizar_valor_br(txt):
    """Converte '1.234,56', '150,00', '150.5', 150.5 ou 'R$ 150,00' em float. Retorna None se não for valor monetário."""
    if txt is None or isinstance(txt, bool):
        return None
    if isinstance(txt, (int, float)):
        return round(abs(float(txt)), 2)
    s = re.sub(r"<[^>]+>", "", str(txt)).replace("R$", "").replace("\xa0", "").strip()
    if not re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d{1,2})?|-?\d+(,\d{1,2})?|-?\d+\.\d{1,2}", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(abs(float(s)), 2)
    except ValueError:
        return None


def _normalizar_data_br(txt):
    """Converte 'dd/mm/aaaa', 'aaaa-mm-ddT..' ou '/Date(ms)/' em 'dd/mm/aaaa'. Retorna None se não for data."""
    from datetime import datetime as _dt, timezone as _tz
    if txt is None:
        return None
    s = re.sub(r"<[^>]+>", "", str(txt)).strip()
    m = re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b", s)
    if m:
        return f"{m.group(1)}/{m.group(2)}/{m.group(3)}"
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    m = re.search(r"/Date\((-?\d+)", s)
    if m:
        try:
            return _dt.fromtimestamp(int(m.group(1)) / 1000, tz=_tz.utc).strftime("%d/%m/%Y")
        except Exception:
            return None
    return None


def _extrair_um_registro_estruturado(registro):
    """
    Extrai {"data": "dd/mm/aaaa", "valor": float, "nome": str, "observacoes": str} de um único lançamento
    do Web Locação (seja dict JSON ou linha de células <td> da tabela #dt_basic).
    """
    nomes_valor = ("price", "valor", "value", "amount", "total", "pago", "paid")
    nomes_data = ("duedate", "date", "data", "venc", "due", "pagamento", "payment")
    nomes_desc = ("name", "nome", "title", "description", "descricao", "historic")
    nomes_obs = ("notes", "observation", "observacoes", "observacao", "obs")

    data_enc = None
    valor_enc = None
    nome_enc = ""
    obs_enc = ""
    codigo_enc = ""

    if isinstance(registro, dict):
        # Código interno do lançamento (usado para ler as Observações em /Charge/edit?Id=...)
        for k_cod in ("Id", "ChargeId", "Codigo"):
            v_cod = str(registro.get(k_cod, "") or "").strip()
            if v_cod.isdigit() and v_cod != "0":
                codigo_enc = v_cod
                break
        # Prioriza DueDate (Vencimento exibido na tabela Contas a Pagar)
        for k_pref in ("DueDate", "DueDateString", "PaymentDate", "Date", "Vencimento", "DataPagamento"):
            if k_pref in registro:
                d_try = _normalizar_data_br(registro[k_pref])
                if d_try:
                    data_enc = d_try
                    break
        for chave, val in registro.items():
            if isinstance(val, (dict, list)) or val is None:
                continue
            ch_low = str(chave).lower()
            if not obs_enc and any(n in ch_low for n in nomes_obs):
                txt_obs = re.sub(r"<[^>]+>", "", str(val)).strip()
                if txt_obs:
                    obs_enc = txt_obs
            elif not data_enc and any(n in ch_low for n in nomes_data):
                d_try = _normalizar_data_br(val)
                if d_try:
                    data_enc = d_try
            elif valor_enc is None and any(n in ch_low for n in nomes_valor):
                v_try = _normalizar_valor_br(val)
                if v_try is not None and v_try > 0:
                    valor_enc = v_try
            elif not nome_enc and any(n in ch_low for n in nomes_desc):
                txt_limpo = re.sub(r"<[^>]+>", "", str(val)).strip()
                if txt_limpo and not _normalizar_data_br(txt_limpo):
                    nome_enc = txt_limpo
    elif isinstance(registro, (list, tuple)):
        # Na tabela Contas a Pagar do Web Locação: Col 0 = Vencimento, Col 1 = Nome, Col 5 = Valor
        textos = [re.sub(r"<[^>]+>", "", str(c or "")).strip() for c in registro]
        # Col 7 = Código do lançamento no payload /Charge/getajaxdata (ex.: "354117")
        if len(textos) > 7 and textos[7].isdigit():
            codigo_enc = textos[7]
        for idx_c, txt in enumerate(textos):
            if not txt:
                continue
            if "[DIV#" in txt and not obs_enc:
                obs_enc = txt
            if not data_enc:
                d_try = _normalizar_data_br(txt)
                if d_try:
                    data_enc = d_try
                    continue
            if valor_enc is None and re.search(r"[\.,]\d{2}\s*$", txt):
                v_try = _normalizar_valor_br(txt)
                if v_try is not None and v_try > 0:
                    valor_enc = v_try
                    continue
            if not nome_enc and idx_c in (1, 2) and not re.fullmatch(r"\d+/\d+", txt) and "amanda magalh" not in txt.lower():
                nome_enc = txt

    if data_enc and valor_enc is not None and valor_enc > 0:
        return {
            "data": data_enc,
            "valor": round(float(valor_enc), 2),
            "nome": nome_enc,
            "observacoes": obs_enc,
            "codigo": codigo_enc,
        }
    return None


def extrair_registros_weblocacao(resposta_texto):
    """
    Lê a resposta do /Charge/getajaxdata ou o HTML de #dt_basic do Web Locação e devolve a LISTA
    exata de registros [{"data": "dd/mm/aaaa", "valor": float, "nome": "..."}, ...],
    preservando a quantidade exata de ocorrências e sem jamais cruzar datas e valores de linhas diferentes.
    """
    lista = []
    if not resposta_texto:
        return lista

    # 1. Resposta JSON (DataTables: {"data": [...]} / {"aaData": [...]} ou lista direta)
    try:
        dados = json.loads(resposta_texto)
        registros = None
        if isinstance(dados, dict):
            for k in ("data", "aaData", "Data", "items", "rows", "result"):
                if isinstance(dados.get(k), list):
                    registros = dados[k]
                    break
        elif isinstance(dados, list):
            registros = dados
        if registros is not None:
            for reg in registros:
                item = _extrair_um_registro_estruturado(reg)
                if item:
                    lista.append(item)
            return lista
    except Exception:
        pass

    # 2. Resposta HTML: analisa linha por linha (<tr>...</tr>)
    linhas_html = re.findall(r"<tr[^>]*>(.*?)</tr>", resposta_texto, flags=re.IGNORECASE | re.DOTALL)
    if linhas_html:
        for lh in linhas_html:
            celulas = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", lh, flags=re.IGNORECASE | re.DOTALL)]
            item = _extrair_um_registro_estruturado(celulas)
            if item:
                lista.append(item)
        return lista

    return lista


def extrair_chaves_data_valor_por_registro(resposta_texto):
    """Compatibilidade: retorna conjunto 'dd/mm/aaaa_valor' extraído por registro."""
    return {f"{r['data']}_{r['valor']:.2f}" for r in extrair_registros_weblocacao(resposta_texto)}

def lancar_no_weblocacao(
    df_para_lancar,
    email_login,
    senha_login,
    barra_progresso,
    status_texto,
    preencher_obs=False,
    indices_sucesso_out=None,
):
    from playwright.sync_api import sync_playwright

    pasta_sessao = os.path.join(os.getcwd(), "sessao_weblocacao")
    sucessos = 0
    erros = []
    novos_fitids = []
    novas_chaves = []
    novos_registros = []
    divisoes_estado = {}

    # Pré-registra a estrutura das divisões presentes neste lote para rastrear sucesso total vs parcial
    for df_idx, row in df_para_lancar.iterrows():
        d_id = str(row.get("Divisao_ID", "") or "").strip().upper()
        if d_id:
            if d_id not in divisoes_estado:
                val_orig = centavos_para_valor(valor_para_centavos(row.get("Pai_Valor_Original", 0.0)))
                divisoes_estado[d_id] = {
                    "div_id": d_id,
                    "assinatura_estavel": gerar_assinatura_estavel_divisao(
                        row.get("Data", ""), val_orig, row.get("Descrição Banco (MEMO)", "")
                    ),
                    "chave_v2_pai": str(row.get("Pai_Chave_V2", "") or "").strip(),
                    "fitid_pai": str(row.get("FITID", "") or "").strip(),
                    "data": str(row.get("Data", "")).strip(),
                    "valor_original": val_orig,
                    "memo_original": str(row.get("Descrição Banco (MEMO)", "")).strip(),
                    "total_partes_esperado": int(row.get("Divisao_Total_Partes", 0) or 0),
                    "fatias": [],
                }
            divisoes_estado[d_id]["fatias"].append({
                "df_idx": df_idx,
                "parte": int(row.get("Divisao_Parte", 0) or 0),
                "total_partes": int(row.get("Divisao_Total_Partes", 0) or 0),
                "nome": str(row.get("Nome no Sistema", "")).strip(),
                "valor": centavos_para_valor(valor_para_centavos(row.get("Valor (R$)", 0.0))),
                "categoria": str(row.get("Categoria", "")).strip(),
                "grupo": str(row.get("Grupo", "")).strip(),
                "lancada": False,
            })

    with sync_playwright() as p:
        context = abrir_navegador_persistente(p, pasta_sessao, status_texto=status_texto)
        page = context.pages[0] if context.pages else context.new_page()
        status_texto.info("Abrindo navegador e acessando Contas a Pagar no Web Locação...")
        navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Charge", status_texto)

        executar_login_weblocacao(page, email_login, senha_login, status_texto)
        if "Authentication/Login" in page.url or not page.url.rstrip("#/").endswith("/Charge"):
            navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Charge", status_texto)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.bring_to_front()
        time.sleep(0.8)

        extrair_tipos_pagamento_da_pagina(page)

        total = len(df_para_lancar)
        seletor_btn_novo = '#newItem, a[href="#myModal"], a.btn-success:has-text("Novo")'
        seletor_campo_nome = '#edit-product-form input[placeholder*="Descrição"], input[placeholder="Descrição da despesa"], #edit-product-form input[name="Name"], #edit-product-form input[name="Title"]'

        for idx, (df_idx, row) in enumerate(df_para_lancar.iterrows(), start=1):
            nome = str(row["Nome no Sistema"]).strip()
            categoria_alvo = str(row["Categoria"]).strip()
            data_pag = str(row["Data"]).strip()
            valor_str = f"{row['Valor (R$)']:.2f}".replace('.', ',')
            fitid = str(row["FITID"]).strip()
            div_id_row = str(row.get("Divisao_ID", "") or "").strip().upper()
            obs_final = montar_observacao_weblocacao(row, preencher_obs=preencher_obs)

            status_texto.info(f"⏳ Lançando ({idx}/{total}): **{nome}** - R$ {valor_str} ({data_pag})...")

            try:
                # 1. Clica no botão verde "+ Novo" (#newItem)
                page.wait_for_selector(seletor_btn_novo, state="visible", timeout=20000)
                page.locator(seletor_btn_novo).first.click()

                try:
                    page.wait_for_selector(seletor_campo_nome, state="visible", timeout=8000)
                except Exception:
                    page.evaluate("if (window.jQuery) window.jQuery('#newItem').trigger('click');")
                    page.wait_for_selector(seletor_campo_nome, state="visible", timeout=12000)

                time.sleep(0.4)

                # 2. Preenche o campo Nome (Descrição da despesa)
                campo_nome = page.locator(seletor_campo_nome).first
                campo_nome.click()
                campo_nome.fill(nome)

                # 3. Seleciona Tipo de Pagamento no Select2 (#ChargeTypeId)
                page.evaluate("""(catAlvo) => {
                    const select = document.querySelector('#ChargeTypeId');
                    if (!select) return;
                    const normalizar = (s) => s.normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    const alvoLimpo = normalizar(catAlvo);
                    let encontrado = null;
                    for (const opt of select.options) {
                        const txt = normalizar(opt.text);
                        const partes = txt.split(' - ');
                        const nomeTipo = partes.length > 1 ? partes.slice(1).join(' - ').trim() : txt;
                        if (txt === alvoLimpo || nomeTipo === alvoLimpo) {
                            encontrado = opt.value;
                            break;
                        }
                    }
                    if (!encontrado) {
                        for (const opt of select.options) {
                            const txt = normalizar(opt.text);
                            if (txt.endsWith(alvoLimpo) || txt.includes(alvoLimpo)) {
                                encontrado = opt.value;
                                break;
                            }
                        }
                    }
                    if (encontrado) {
                        select.value = encontrado;
                        if (window.jQuery) {
                            window.jQuery('#ChargeTypeId').val(encontrado).trigger('change');
                        }
                    }
                }""", categoria_alvo)

                # 4. Preenche Data de Vencimento (#DueDate) clicando na célula ativa da tabela (#ui-datepicker-div)
                page.evaluate("""(dataStr) => {
                    if (window.jQuery && window.jQuery.fn.datepicker) {
                        const $due = window.jQuery('#DueDate');
                        $due.datepicker('setDate', dataStr);
                        $due.datepicker('show');
                        const celulaDia = document.querySelector('#ui-datepicker-div td.ui-datepicker-current-day a, #ui-datepicker-div td a.ui-state-active');
                        if (celulaDia) {
                            celulaDia.click();
                        } else {
                            $due.val(dataStr).trigger('change');
                            $due.datepicker('hide');
                        }
                        window.jQuery('#edit-product-form input.datepicker, #edit-product-form input.hasDatepicker').each(function() {
                            if (!this.value || this.value.trim() === '') {
                                window.jQuery(this).datepicker('setDate', dataStr).val(dataStr).trigger('change').trigger('blur');
                            }
                        });
                    } else {
                        const due = document.querySelector('#DueDate');
                        if (due) due.value = dataStr;
                    }
                }""", data_pag)
                time.sleep(0.3)

                # 5. Preenche Valor (input[name="Price"])
                campo_preco = page.locator('#edit-product-form input[name="Price"], input[placeholder="Informe o valor"]').first
                campo_preco.click()
                campo_preco.fill("")
                campo_preco.fill(valor_str)
                page.evaluate("""(val) => {
                    const el = document.querySelector('#edit-product-form input[name="Price"], input[name="Price"]');
                    if (el) {
                        el.value = val;
                        if (window.jQuery) window.jQuery(el).trigger('input').trigger('keyup').trigger('change').trigger('blur');
                    }
                }""", valor_str)

                # 6. Marca a caixa "Despesa paga" (input#IsPaid)
                page.evaluate("""() => {
                    const chk = document.querySelector('#IsPaid, input[name="ChargePaid"]');
                    if (chk && !chk.checked) {
                        const lbl = chk.closest('label.checkbox');
                        if (lbl) {
                            lbl.click();
                        } else {
                            chk.click();
                        }
                        chk.checked = true;
                        if (window.jQuery) window.jQuery(chk).trigger('change');
                    }
                }""")

                # 7. Preenche Observações do pagamento (#notes, maxlength 499) — SEMPRE para divisões ou quando preencher_obs=True
                if obs_final:
                    page.evaluate("""(obsTexto) => {
                        const obs = document.querySelector('#notes, textarea[name="Notes"], #edit-product-form textarea[name="Notes"], #edit-product-form textarea, textarea[name="Observation"]');
                        if (obs) {
                            obs.value = obsTexto;
                            obs.dispatchEvent(new Event('input', { bubbles: true }));
                            obs.dispatchEvent(new Event('change', { bubbles: true }));
                            if (window.jQuery) window.jQuery(obs).trigger('input').trigger('change');
                        }
                    }""", obs_final[:499])

                # 8. Clica no botão Salvar (a#save)
                page.locator('#save, #edit-product-form a.btn-success').first.click()

                page.wait_for_selector(seletor_campo_nome, state="hidden", timeout=15000)
                time.sleep(0.9)

                chave_v2 = obter_chave_fitid(row)
                if not div_id_row:
                    novos_fitids.append(chave_v2)
                    if eh_fitid_unico_confiavel(fitid):
                        novos_fitids.append(fitid)
                else:
                    novos_fitids.append(chave_v2)
                    if div_id_row in divisoes_estado:
                        for fat_st in divisoes_estado[div_id_row]["fatias"]:
                            if fat_st["df_idx"] == df_idx:
                                fat_st["lancada"] = True
                                break

                novos_registros.append({
                    "data": data_pag,
                    "valor": centavos_para_valor(valor_para_centavos(row["Valor (R$)"])),
                    "nome": nome,
                    "categoria": categoria_alvo,
                    "chave_v2": chave_v2,
                    "observacoes": obs_final,
                    "divisao_id": div_id_row,
                })
                if isinstance(indices_sucesso_out, list):
                    indices_sucesso_out.append(df_idx)
                sucessos += 1
            except Exception as e:
                erros.append(f"{data_pag} - {nome} (R$ {valor_str}): {str(e)}")
                try:
                    page.evaluate("""() => {
                        const btnCancel = document.querySelector('#edit-product-form button[data-dismiss="modal"], button[data-dismiss="modal"]');
                        if (btnCancel) btnCancel.click();
                    }""")
                    time.sleep(0.8)
                except Exception:
                    pass

            barra_progresso.progress(idx / total)

        context.close()

    # Consolida divisões (completa vs parcial): só marca o PAI como lançado se 100% das fatias subiram!
    novas_divisoes = []
    for d_id, d_info in divisoes_estado.items():
        fatias_limpas = [
            {k: v for k, v in f.items() if k != "df_idx"}
            for f in d_info["fatias"]
        ]
        qtd_ok = sum(1 for f in fatias_limpas if f.get("lancada"))
        if qtd_ok == 0:
            continue
        total_esp = d_info.get("total_partes_esperado") or len(fatias_limpas)
        completa = (qtd_ok == len(fatias_limpas) and qtd_ok == total_esp)
        status_div = "completa" if completa else "parcial"

        if completa:
            if d_info.get("chave_v2_pai"):
                novos_fitids.append(d_info["chave_v2_pai"])
            if eh_fitid_unico_confiavel(d_info.get("fitid_pai", "")):
                novos_fitids.append(d_info["fitid_pai"])
            remover_rascunho_divisao(d_info.get("chave_v2_pai", ""), div_id=d_id)

        novas_divisoes.append({
            "div_id": d_id,
            "assinatura_estavel": d_info["assinatura_estavel"],
            "chave_v2_pai": d_info["chave_v2_pai"],
            "fitid_pai": d_info["fitid_pai"],
            "data": d_info["data"],
            "valor_original": d_info["valor_original"],
            "memo_original": d_info["memo_original"],
            "status": status_div,
            "fatias": fatias_limpas,
            "lancado_em": time.strftime("%d/%m/%Y %H:%M:%S"),
        })

    if novos_fitids or novos_registros or novas_divisoes:
        salvar_no_historico_batch(
            novos_fitids,
            novas_chaves,
            novos_registros=novos_registros,
            novas_divisoes=novas_divisoes,
        )

    return sucessos, erros


def _preencher_data_datepicker_dre(page, seletor_input, data_str):
    """
    Preenche os campos #dateStart_filter ou #dateEnd_filter na tela de DRE
    seguindo exatamente o caminho do vídeo:
    1. Clica no input para abrir o #ui-datepicker-div
    2. Seleciona o ano em select.ui-datepicker-year
    3. Seleciona o mês (0 a 11) em select.ui-datepicker-month
    4. Clica na célula do dia td[data-handler="selectDay"] a.ui-state-default
    """
    partes = [int(x) for x in str(data_str).strip().split("/")]
    dia, mes, ano = partes[0], partes[1], partes[2]
    mes_zero = mes - 1

    campo = page.locator(seletor_input).first
    campo.wait_for(state="visible", timeout=20000)
    campo.click()

    try:
        page.wait_for_selector("#ui-datepicker-div", state="visible", timeout=5000)
    except Exception:
        page.evaluate(f"if (window.jQuery) window.jQuery('{seletor_input}').datepicker('show');")
        time.sleep(0.3)

    page.evaluate(
        """({seletor, dia, mesZero, ano, dataStr}) => {
            const $ = window.jQuery;
            const dp = document.querySelector('#ui-datepicker-div');
            if (dp && $) {
                const selYear = dp.querySelector('select.ui-datepicker-year');
                if (selYear) {
                    selYear.value = String(ano);
                    $(selYear).val(String(ano)).trigger('change');
                }
                const selMonth = dp.querySelector('select.ui-datepicker-month');
                if (selMonth) {
                    selMonth.value = String(mesZero);
                    $(selMonth).val(String(mesZero)).trigger('change');
                }
                const tds = dp.querySelectorAll('td[data-handler="selectDay"]');
                let clicouDia = false;
                for (const td of tds) {
                    const mAttr = td.getAttribute('data-month');
                    const yAttr = td.getAttribute('data-year');
                    const link = td.querySelector('a.ui-state-default, a');
                    if (link && link.textContent.trim() === String(dia)) {
                        if ((mAttr === null || Number(mAttr) === mesZero) && (yAttr === null || Number(yAttr) === ano)) {
                            link.click();
                            clicouDia = true;
                            break;
                        }
                    }
                }
                if (!clicouDia) {
                    const $inp = $(seletor);
                    if ($inp.datepicker) {
                        $inp.datepicker('setDate', dataStr);
                        $inp.datepicker('hide');
                    }
                    $inp.val(dataStr).trigger('change').trigger('blur');
                }
            } else {
                const inp = document.querySelector(seletor);
                if (inp) {
                    inp.value = dataStr;
                    if ($) $(inp).val(dataStr).trigger('change').trigger('blur');
                }
            }
        }""",
        {
            "seletor": seletor_input,
            "dia": dia,
            "mesZero": mes_zero,
            "ano": ano,
            "dataStr": data_str,
        },
    )
    time.sleep(0.35)


def extrair_dre_weblocacao(email_login, senha_login, data_inicio, data_fim, status_texto=None):
    """
    Navega até Menu Financeiro > DRE no Web Locação, preenche Data Início (#dateStart_filter)
    e Data Fim (#dateEnd_filter), clica no botão Consultar (a#btnSearch), aguarda o carregamento
    completo da tabela de DRE e extrai o HTML/Excel completo (também acionando a#btnExcel).
    """
    import json
    from datetime import datetime
    from playwright.sync_api import sync_playwright
    from config import ARQUIVO_ULTIMO_DRE, ARQUIVO_META_DRE

    pasta_sessao = os.path.join(os.getcwd(), "sessao_weblocacao")
    html_extraido = ""

    with sync_playwright() as p:
        context = abrir_navegador_persistente(p, pasta_sessao, status_texto=status_texto)
        page = context.pages[0] if context.pages else context.new_page()

        if status_texto:
            status_texto.info("Abrindo navegador e autenticando no Web Locação...")

        navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/OperationalDash", status_texto)
        executar_login_weblocacao(page, email_login, senha_login, status_texto)

        # Navegação via Menu Financeiro > DRE (conforme vídeo) com fallback direto para /Dre
        if status_texto:
            status_texto.info("📂 Navegando até Menu Financeiro > DRE...")

        try:
            if not page.url.rstrip("#/").endswith("/Dre"):
                # Tenta clicar no menu Financeiro -> DRE se visível, exatamente como no vídeo
                menu_fin = page.locator('aside#left-panel a[title="Financeiro"], aside#left-panel nav ul li a:has-text("Financeiro")').first
                if not menu_fin.is_visible():
                    btn_toggle = page.locator('#hide-menu a, a[data-action="toggleMenu"]').first
                    if btn_toggle.is_visible():
                        btn_toggle.click()
                        time.sleep(0.4)
                if menu_fin.is_visible():
                    menu_fin.click()
                    time.sleep(0.4)
                    link_dre = page.locator('aside#left-panel a[href="/Dre"], aside#left-panel a:has-text("DRE")').first
                    if link_dre.is_visible():
                        link_dre.click()
                        page.wait_for_load_state("networkidle", timeout=25000)
        except Exception:
            pass

        if "Authentication/Login" in page.url or "/Dre" not in page.url:
            navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Dre", status_texto)

        page.bring_to_front()

        # Aguarda os campos de filtro na tabela #dt_basic
        page.wait_for_selector("#dateStart_filter", state="visible", timeout=25000)
        page.wait_for_selector("#dateEnd_filter", state="visible", timeout=25000)
        time.sleep(0.4)

        if status_texto:
            status_texto.info(f"📅 Preenchendo período de consulta: **{data_inicio}** até **{data_fim}**...")

        _preencher_data_datepicker_dre(page, "#dateStart_filter", data_inicio)
        _preencher_data_datepicker_dre(page, "#dateEnd_filter", data_fim)

        # Marca o estado anterior da tabela para garantir que aguardamos a nova resposta após clicar em Consultar
        page.evaluate("""() => {
            const box = document.querySelector('.scroll-div_result');
            if (box) box.setAttribute('data-stale', '1');
        }""")

        if status_texto:
            status_texto.info("🔍 Clicando em Consultar (#btnSearch) e aguardando geração do DRE...")

        btn_search = page.locator("a#btnSearch").first
        btn_search.wait_for(state="visible", timeout=15000)
        btn_search.click()

        # Espera robusta pelo carregamento da tabela do DRE (.scroll-div_result com Faturamento Bruto e Resultado)
        try:
            page.wait_for_load_state("networkidle", timeout=35000)
        except Exception:
            pass

        page.wait_for_function(
            """() => {
                const box = document.querySelector('.scroll-div_result');
                if (!box) return false;
                const txt = box.innerText || '';
                return txt.includes('Faturamento Bruto') && txt.includes('Despesas');
            }""",
            timeout=45000,
        )
        time.sleep(0.8)

        # Tenta também baixar via botão verde Gerar Excel (a#btnExcel) caso disponível, ou raspa direto do DOM
        baixou_excel = False
        try:
            btn_excel = page.locator("a#btnExcel").first
            if btn_excel.is_visible():
                if status_texto:
                    status_texto.info("📥 Extraindo planilha e tabela completa do DRE (#btnExcel)...")
                with page.expect_download(timeout=15000) as download_info:
                    btn_excel.click()
                download = download_info.value
                download.save_as(ARQUIVO_ULTIMO_DRE)
                with open(ARQUIVO_ULTIMO_DRE, "r", encoding="utf-8", errors="ignore") as f:
                    html_extraido = f.read()
                if "Faturamento Bruto" in html_extraido:
                    baixou_excel = True
        except Exception:
            baixou_excel = False

        if not baixou_excel or not html_extraido:
            html_extraido = page.evaluate("""() => {
                const box = document.querySelector('.scroll-div_result');
                if (box) return box.outerHTML;
                const tbls = Array.from(document.querySelectorAll('table'));
                const dreTbl = tbls.find(t => (t.innerText || '').includes('Faturamento Bruto'));
                return dreTbl ? dreTbl.outerHTML : '';
            }""")
            if html_extraido:
                with open(ARQUIVO_ULTIMO_DRE, "w", encoding="utf-8") as f:
                    f.write(html_extraido)

        context.close()

    if not html_extraido or "Faturamento Bruto" not in html_extraido:
        raise RuntimeError("Não foi possível localizar a tabela de DRE após a consulta no Web Locação.")

    meta = {
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "extraido_em": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    }
    try:
        with open(ARQUIVO_META_DRE, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return html_extraido, meta


def gerar_intervalos_mensais_caixa(data_inicio_str, data_fim_str):
    """
    Divide um intervalo de datas (ex: '01/05/2026' a '31/07/2026') em subintervalos mensais
    individuais porque o Fechamento de Caixa do Web Locação só aceita consulta dentro de 1 mês por vez.
    Retorna lista de tuplas: [(competencia_mm_aaaa, data_ini_mes_br, data_fim_mes_br), ...]
    """
    import calendar
    from datetime import datetime, date

    dt_ini = datetime.strptime(str(data_inicio_str).strip(), "%d/%m/%Y").date()
    dt_fim = datetime.strptime(str(data_fim_str).strip(), "%d/%m/%Y").date()
    if dt_ini > dt_fim:
        dt_ini, dt_fim = dt_fim, dt_ini

    intervalos = []
    ano_atual = dt_ini.year
    mes_atual = dt_ini.month

    while (ano_atual, mes_atual) <= (dt_fim.year, dt_fim.month):
        ultimo_dia_mes = calendar.monthrange(ano_atual, mes_atual)[1]
        ini_mes = dt_ini if (ano_atual == dt_ini.year and mes_atual == dt_ini.month) else date(ano_atual, mes_atual, 1)
        fim_mes = dt_fim if (ano_atual == dt_fim.year and mes_atual == dt_fim.month) else date(ano_atual, mes_atual, ultimo_dia_mes)

        comp_str = f"{mes_atual:02d}/{ano_atual}"
        intervalos.append((
            comp_str,
            ini_mes.strftime("%d/%m/%Y"),
            fim_mes.strftime("%d/%m/%Y")
        ))

        if mes_atual == 12:
            mes_atual = 1
            ano_atual += 1
        else:
            mes_atual += 1

    return intervalos


def extrair_dre_e_caixa_weblocacao(email_login, senha_login, data_inicio, data_fim, status_texto=None, barra_progresso=None):
    """
    Executa a extração completa no Web Locação em uma única sessão do navegador:
    1. Acessa Menu Financeiro > DRE (/Dre), preenche o período completo (Data Início a Data Fim),
       clica em Consultar (#btnSearch) e extrai o DRE completo.
    2. Acessa Menu Administração > Caixa (/Order/Closing), divide o período mês a mês
       (ex: maio, depois junho, depois julho), preenche #closingDate e #closingDateEnd
       pelo calendário (#ui-datepicker-div), clica em Consultar (#btnSearch) e baixa o arquivo
       Excel (#btnExcel) de cada mês para cruzamento Caixa x DRE.
    """
    import json
    from datetime import datetime
    from playwright.sync_api import sync_playwright
    import config as cfg_mod

    arq_ultimo_dre = getattr(cfg_mod, "ARQUIVO_ULTIMO_DRE", "ultimo_dre_weblocacao.xls")
    arq_meta_dre = getattr(cfg_mod, "ARQUIVO_META_DRE", "meta_dre_weblocacao.json")
    pasta_caixa = os.path.join(os.getcwd(), "caixa_extraido")
    os.makedirs(pasta_caixa, exist_ok=True)

    intervalos_mensais = gerar_intervalos_mensais_caixa(data_inicio, data_fim)
    total_etapas = 1 + len(intervalos_mensais)
    etapa_atual = 0

    pasta_sessao = os.path.join(os.getcwd(), "sessao_weblocacao")
    html_extraido = ""
    arquivos_caixa = {}

    with sync_playwright() as p:
        context = abrir_navegador_persistente(p, pasta_sessao, status_texto=status_texto)
        page = context.pages[0] if context.pages else context.new_page()

        if status_texto:
            status_texto.info("Abrindo navegador e autenticando no Web Locação...")

        navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/OperationalDash", status_texto)
        executar_login_weblocacao(page, email_login, senha_login, status_texto)

        # =====================================================================
        # ETAPA 1: EXTRAÇÃO DO DRE (PERÍODO COMPLETO DE UMA SÓ VEZ)
        # =====================================================================
        if status_texto:
            status_texto.info(f"📊 [1/{total_etapas}] Navegando até Menu Financeiro > DRE ({data_inicio} a {data_fim})...")

        try:
            if not page.url.rstrip("#/").endswith("/Dre"):
                menu_fin = page.locator('aside#left-panel a[title="Financeiro"], aside#left-panel nav ul li a:has-text("Financeiro")').first
                if not menu_fin.is_visible():
                    btn_toggle = page.locator('#hide-menu a, a[data-action="toggleMenu"]').first
                    if btn_toggle.is_visible():
                        btn_toggle.click()
                        time.sleep(0.4)
                if menu_fin.is_visible():
                    menu_fin.click()
                    time.sleep(0.4)
                    link_dre = page.locator('aside#left-panel a[href="/Dre"], aside#left-panel a:has-text("DRE")').first
                    if link_dre.is_visible():
                        link_dre.click()
                        page.wait_for_load_state("networkidle", timeout=25000)
        except Exception:
            pass

        if "Authentication/Login" in page.url or "/Dre" not in page.url:
            navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Dre", status_texto)

        page.bring_to_front()
        page.wait_for_selector("#dateStart_filter", state="visible", timeout=25000)
        page.wait_for_selector("#dateEnd_filter", state="visible", timeout=25000)
        time.sleep(0.4)

        _preencher_data_datepicker_dre(page, "#dateStart_filter", data_inicio)
        _preencher_data_datepicker_dre(page, "#dateEnd_filter", data_fim)

        if status_texto:
            status_texto.info(f"🔍 [1/{total_etapas}] Consultando DRE de **{data_inicio}** até **{data_fim}**...")

        btn_search_dre = page.locator("a#btnSearch").first
        btn_search_dre.wait_for(state="visible", timeout=15000)
        btn_search_dre.click()

        try:
            page.wait_for_load_state("networkidle", timeout=35000)
        except Exception:
            pass

        page.wait_for_function(
            """() => {
                const box = document.querySelector('.scroll-div_result');
                if (!box) return false;
                const txt = box.innerText || '';
                return txt.includes('Faturamento Bruto') && txt.includes('Despesas');
            }""",
            timeout=45000,
        )
        time.sleep(0.8)

        baixou_excel_dre = False
        try:
            btn_excel_dre = page.locator("a#btnExcel").first
            if btn_excel_dre.is_visible():
                with page.expect_download(timeout=15000) as download_info:
                    btn_excel_dre.click()
                download = download_info.value
                download.save_as(arq_ultimo_dre)
                with open(arq_ultimo_dre, "r", encoding="utf-8", errors="ignore") as f:
                    html_extraido = f.read()
                if "Faturamento Bruto" in html_extraido:
                    baixou_excel_dre = True
        except Exception:
            baixou_excel_dre = False

        if not baixou_excel_dre or not html_extraido:
            html_extraido = page.evaluate("""() => {
                const box = document.querySelector('.scroll-div_result');
                if (box) return box.outerHTML;
                const tbls = Array.from(document.querySelectorAll('table'));
                const dreTbl = tbls.find(t => (t.innerText || '').includes('Faturamento Bruto'));
                return dreTbl ? dreTbl.outerHTML : '';
            }""")
            if html_extraido:
                with open(arq_ultimo_dre, "w", encoding="utf-8") as f:
                    f.write(html_extraido)

        etapa_atual += 1
        if barra_progresso:
            barra_progresso.progress(etapa_atual / total_etapas)

        # =====================================================================
        # ETAPA 2: EXTRAÇÃO DO FECHAMENTO DE CAIXA MÊS A MÊS (/Order/Closing)
        # =====================================================================
        if status_texto:
            status_texto.info("📂 Navegando até Menu Administração > Caixa (/Order/Closing)...")

        try:
            menu_adm = page.locator('aside#left-panel a[title="Administração"], aside#left-panel nav ul li a:has-text("Administração")').first
            if not menu_adm.is_visible():
                btn_toggle = page.locator('#hide-menu a, a[data-action="toggleMenu"]').first
                if btn_toggle.is_visible():
                    btn_toggle.click()
                    time.sleep(0.4)
            if menu_adm.is_visible():
                menu_adm.click()
                time.sleep(0.4)
                link_caixa = page.locator('aside#left-panel a[href="/Order/Closing"], aside#left-panel a:has-text("Caixa")').first
                if link_caixa.is_visible():
                    link_caixa.click()
                    page.wait_for_load_state("networkidle", timeout=25000)
        except Exception:
            pass

        if "Order/Closing" not in page.url:
            navegar_seguro_weblocacao(page, "https://www2.weblocacao.com.br/Order/Closing", status_texto)

        page.wait_for_selector("#closingDate", state="visible", timeout=25000)
        page.wait_for_selector("#closingDateEnd", state="visible", timeout=25000)
        time.sleep(0.5)

        for idx_m, (comp_str, dt_ini_m, dt_fim_m) in enumerate(intervalos_mensais, start=1):
            etapa_num = 1 + idx_m
            if status_texto:
                status_texto.info(
                    f"💰 [{etapa_num}/{total_etapas}] Extraindo Caixa do mês **{comp_str}** "
                    f"({dt_ini_m} até {dt_fim_m})..."
                )

            _preencher_data_datepicker_dre(page, "#closingDate", dt_ini_m)
            _preencher_data_datepicker_dre(page, "#closingDateEnd", dt_fim_m)

            # Clica no botão azul Consultar (a#btnSearch) e aguarda atualizar os dados do mês
            btn_search_cx = page.locator("a#btnSearch").first
            btn_search_cx.wait_for(state="visible", timeout=15000)
            btn_search_cx.click()

            try:
                page.wait_for_load_state("networkidle", timeout=35000)
            except Exception:
                pass
            time.sleep(1.0)

            # Clica no botão verde Exportar para Excel (a#btnExcel) e salva a planilha do mês
            comp_limpa = comp_str.replace("/", "_")
            caminho_xlsx_mes = os.path.join(pasta_caixa, f"FechamentoCaixa_{comp_limpa}.xlsx")

            btn_excel_cx = page.locator("a#btnExcel").first
            btn_excel_cx.wait_for(state="visible", timeout=15000)
            with page.expect_download(timeout=45000) as dl_caixa_info:
                btn_excel_cx.click()
            dl_caixa = dl_caixa_info.value
            dl_caixa.save_as(caminho_xlsx_mes)
            arquivos_caixa[comp_str] = caminho_xlsx_mes

            etapa_atual += 1
            if barra_progresso:
                barra_progresso.progress(min(1.0, etapa_atual / total_etapas))

        context.close()

    if not html_extraido or "Faturamento Bruto" not in html_extraido:
        raise RuntimeError("Não foi possível localizar a tabela de DRE após a consulta no Web Locação.")

    meta = {
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "extraido_em": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        "arquivos_caixa": arquivos_caixa,
    }
    try:
        with open(arq_meta_dre, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return html_extraido, arquivos_caixa, meta
