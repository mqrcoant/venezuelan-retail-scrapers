"""Transporte de navegador para las páginas públicas de Plan Suárez.

Usa un perfil aislado del scraper y no copia cookies de otros navegadores.
Una verificación que no termine impide devolver HTML como si fuera catálogo.
"""
from pathlib import Path
import os
import socket
import subprocess
import time
from urllib.parse import urlparse
from urllib.request import urlopen

import requests


class BrowserSession:
    def __init__(self, profile=None, verification_timeout=45000):
        self.profile = Path(profile or os.environ.get('PLANSUAREZ_PROFILE_DIR') or
                            Path(__file__).resolve().parents[1] / 'logs/plansuarez_thorium_normal_profile')
        self.verification_timeout = verification_timeout
        self.playwright = self.context = self.page = None
        self.browser = self.process = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self.profile.mkdir(parents=True, exist_ok=True)
        self.playwright = sync_playwright().start()
        try:
            thorium = Path(os.environ.get('LOCALAPPDATA', '')) / 'Thorium/Application/thorium.exe'
            executable = os.environ.get('PLANSUAREZ_BROWSER_EXECUTABLE') or (
                str(thorium) if thorium.is_file() else self.playwright.chromium.executable_path)
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            self.process = subprocess.Popen([
                executable, f'--user-data-dir={self.profile}', f'--remote-debugging-port={port}',
                '--remote-debugging-address=127.0.0.1', '--no-first-run', '--no-default-browser-check',
                'about:blank',
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for attempt in range(50):
                try:
                    with urlopen(f'http://127.0.0.1:{port}/json/version', timeout=1):
                        break
                except OSError:
                    if self.process.poll() is not None or attempt == 49:
                        raise RuntimeError('No se pudo iniciar el navegador aislado de Plan Suárez')
                    time.sleep(.2)
            self.browser = self.playwright.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
            self.context = self.browser.contexts[0]
            self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
            return self
        except Exception:
            self.__exit__()
            raise

    def __exit__(self, *_args):
        try:
            if self.browser:
                self.browser.close()
        finally:
            try:
                if self.playwright:
                    self.playwright.stop()
            finally:
                if self.process and self.process.poll() is None:
                    self.process.terminate()

    def get(self, url, headers=None, timeout=40):
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        if urlparse(url).hostname not in ('www.plansuarez.com', 'plansuarez.com'):
            raise requests.RequestException('La sesión sólo permite consultar Plan Suárez')
        try:
            response = self.page.goto(url, wait_until='domcontentloaded', timeout=int(timeout * 1000))
            status = response.status if response else 0
            if not response:
                raise requests.RequestException(f'La navegación no devolvió respuesta HTTP: {url}')
            if status == 200:
                try:
                    self.page.locator('#main-menu, #product, .main-products').first.wait_for(
                        state='attached', timeout=self.verification_timeout)
                except PlaywrightTimeout as exc:
                    (self.profile.parent / 'plansuarez_ultimo_html.html').write_text(
                        self.page.content(), encoding='utf-8')
                    raise requests.RequestException(
                        'El navegador no recibió el catálogo; puede requerir verificación manual. '
                        f'URL: {self.page.url}') from exc
            result = requests.Response()
            result.status_code = status
            result.url = self.page.url
            result.encoding = 'utf-8'
            result._content = self.page.content().encode('utf-8')
            result.request = requests.Request('GET', result.url).prepare()
            return result
        except PlaywrightError as exc:
            raise requests.RequestException(f'Error de navegación en {url}: {exc}') from exc
