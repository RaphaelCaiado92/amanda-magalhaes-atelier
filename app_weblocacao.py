import sys
import asyncio
import importlib

if sys.platform == "win32" and hasattr(asyncio, "WindowsProactorEventLoopPolicy"):
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    except Exception:
        pass

for _mod_name in (
    "config",
    "persistencia",
    "auth_service",
    "ofx_processor",
    "weblocacao_service",
    "gemini_service",
    "relatorios",
    "fluxo_caixa_service",
    "interface_fluxo_caixa",
    "interface",
    "main"
):
    if _mod_name in sys.modules:
        importlib.reload(sys.modules[_mod_name])

from main import main

if __name__ == "__main__":
    main()
