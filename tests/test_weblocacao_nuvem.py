import os
import types

import cloud_sync
import weblocacao_service


def test_packages_txt_existe_e_sincroniza_com_nuvem():
    assert os.path.isfile("packages.txt"), "packages.txt deve existir para instalar Chromium no Streamlit Cloud"
    with open("packages.txt", "r", encoding="utf-8") as f:
        conteudo = f.read().lower()
    assert "chromium" in conteudo
    assert "packages.txt" in cloud_sync.ARQUIVOS_RAIZ_SYNC


def test_abrir_navegador_em_nuvem_linux_usa_headless_e_chromium_sistema(monkeypatch, tmp_path):
    chamadas = []

    class FakeChromium:
        def launch_persistent_context(self, **kwargs):
            chamadas.append(kwargs)
            return "ctx_cloud_ok"

    fake_p = types.SimpleNamespace(chromium=FakeChromium())

    monkeypatch.setattr(weblocacao_service, "eh_ambiente_nuvem_headless", lambda: True)
    monkeypatch.setattr(weblocacao_service, "_localizar_executavel_chromium_sistema", lambda: "/usr/bin/chromium")
    monkeypatch.setattr(weblocacao_service, "_obter_pasta_sessao_gravavel", lambda p: str(tmp_path))

    res = weblocacao_service.abrir_navegador_persistente(fake_p, str(tmp_path))
    assert res == "ctx_cloud_ok"
    assert len(chamadas) == 1
    assert chamadas[0]["headless"] is True
    assert chamadas[0]["executable_path"] == "/usr/bin/chromium"
    assert "--no-sandbox" in chamadas[0]["args"]
    assert "ignore_default_args" not in chamadas[0]


def test_abrir_navegador_em_nuvem_instala_chromium_se_executavel_ausente(monkeypatch, tmp_path):
    chamadas = []
    instalou = {"ok": False}

    class FakeChromium:
        def launch_persistent_context(self, **kwargs):
            chamadas.append(kwargs)
            if len(chamadas) == 1:
                raise RuntimeError("BrowserType.launch_persistent_context: Executable doesn't exist at /home/appuser/.cache/ms-playwright/...")
            return "ctx_cloud_apos_install"

    fake_p = types.SimpleNamespace(chromium=FakeChromium())

    def fake_install(status_texto=None):
        instalou["ok"] = True

    monkeypatch.setattr(weblocacao_service, "eh_ambiente_nuvem_headless", lambda: True)
    monkeypatch.setattr(weblocacao_service, "_localizar_executavel_chromium_sistema", lambda: None)
    monkeypatch.setattr(weblocacao_service, "_garantir_chromium_playwright", fake_install)
    monkeypatch.setattr(weblocacao_service, "_obter_pasta_sessao_gravavel", lambda p: str(tmp_path))

    res = weblocacao_service.abrir_navegador_persistente(fake_p, str(tmp_path))
    assert res == "ctx_cloud_apos_install"
    assert instalou["ok"] is True
    assert len(chamadas) == 2


def test_abrir_navegador_local_windows_preserva_chrome_visivel(monkeypatch, tmp_path):
    chamadas = []

    class FakeChromium:
        def launch_persistent_context(self, **kwargs):
            chamadas.append(kwargs)
            return "ctx_local_chrome"

    fake_p = types.SimpleNamespace(chromium=FakeChromium())

    monkeypatch.setattr(weblocacao_service, "eh_ambiente_nuvem_headless", lambda: False)
    monkeypatch.setattr(weblocacao_service, "_obter_pasta_sessao_gravavel", lambda p: str(tmp_path))

    res = weblocacao_service.abrir_navegador_persistente(fake_p, str(tmp_path))
    assert res == "ctx_local_chrome"
    assert len(chamadas) == 1
    assert chamadas[0]["headless"] is False
    assert chamadas[0]["channel"] == "chrome"
    assert chamadas[0]["no_viewport"] is True
