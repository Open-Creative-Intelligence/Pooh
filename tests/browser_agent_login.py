"""Exercise MiniMax device-login UI on a disposable site with an offline CLI peer."""
import asyncio
import json
import os
from pathlib import Path
import sys

from browser_director_timing import BrowserBridge, local_site
from spatial_harness.agent.minimax_login import MiniMaxLogin


PEER = '''
from pathlib import Path
import sys, time
assert sys.argv[1:3] == ['login', '--no-browser']
print('Open: https://account.minimax.io/oauth-authorize?user_code=TEST-1234', flush=True)
print('Code: TEST-1234', flush=True)
while not Path(__file__).with_suffix('.approved').exists(): time.sleep(.05)
'''


class BrowserAccount:
    def __init__(self, peer):
        self.peer = peer
        self.login = MiniMaxLogin()
        self.execution_lock = asyncio.Lock()

    async def status(self):
        ready = self.login.view()['status'] == 'succeeded'
        return {'installed': True, 'login_supported': True, 'connected': ready, 'execution_ready': ready,
                'login': self.login.view(), 'model': 'minimax/browser-test' if ready else None,
                'models': [{'id': 'minimax/browser-test', 'name': 'Offline account model'}] if ready else [],
                'message': 'Offline connected' if ready else self.login.view().get('message', 'Offline disconnected')}

    async def start_login(self, region):
        await self.login.start([sys.executable, str(self.peer)], dict(os.environ), region)
        return await self.status()

    async def cancel_login(self):
        await self.login.cancel()
        return await self.status()

    async def close(self):
        await self.login.cancel()


class BrowserCodex(BrowserBridge):
    async def models(self):
        return {'models': [{'model': 'codex-test', 'display_name': 'Codex test',
                            'supports_images': True, 'is_default': True}]}


class MissingAccount:
    async def status(self):
        return {'installed': False, 'connected': False, 'execution_ready': False, 'models': []}

    async def close(self):
        pass


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    record = out / 'run-record.json'
    report = {'status': 'running', 'fixture': 'offline MiniMax login subprocess; no real authorization',
              'paid_model_calls': 0, 'browser_errors': [], 'checks': []}
    root = out / 'projects'
    os.environ['SPATIAL_NEW_PROJECT_STORAGE'] = str(root)
    peer = out / 'login-peer.py'
    peer.write_text(PEER)
    bridge = BrowserAccount(peer)
    try:
        from playwright.sync_api import sync_playwright
        with local_site(root, BrowserCodex(), agent_connections={'minimax': bridge, 'deepseek-harness': MissingAccount()}) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN'), args=[
                '--no-sandbox', '--disable-dev-shm-usage', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
            page = browser.new_page(viewport={'width': 1500, 'height': 1050}, locale='zh-CN')
            page.set_default_timeout(20000)
            page.on('pageerror', lambda error: report['browser_errors'].append(str(error)))
            try:
                page.goto(url + '/?noentry=1', wait_until='networkidle')
                font = os.getenv('POOH_TEST_CJK_FONT')
                if font:
                    page.route(url + '/test-font.otf', lambda route: route.fulfill(path=font, content_type='font/otf'))
                    page.add_style_tag(content="@font-face{font-family:AccountTest;src:url('/test-font.otf')}body{--p-font:AccountTest,system-ui}body,button,select{font-family:AccountTest,system-ui!important}")
                    page.evaluate('document.fonts.ready')
                page.wait_for_function('state.token.length > 0')
                page.click('#expand-projects')
                page.click('#open-pooh-account')
                page.click('#account-tab-minimax')
                page.wait_for_function("document.querySelector('#account-agent-start').disabled === false")
                page.select_option('#account-agent-region', 'global')
                page.click('#account-agent-start')
                page.wait_for_selector('#account-agent-authorization', state='visible')
                assert page.locator('#account-agent-code').inner_text() == 'TEST-1234'
                assert page.locator('#account-agent-link').get_attribute('href').startswith('https://account.minimax.io/oauth-authorize?')
                assert page.locator('#account-agent-use').is_disabled()
                assert page.locator('#account-agent-region').is_disabled()
                report['checks'].append('Official authorization link, displayed code, locked region and disabled generation while pending')
                page.click('#close-pooh-account')
                page.wait_for_function("document.querySelector('#account-agent-link').getAttribute('href') === null")
                assert page.locator('#account-agent-link').get_attribute('href') is None
                assert page.locator('#account-agent-code').inner_text() == ''
                if not page.locator('#open-pooh-account').is_visible():
                    page.click('#expand-projects')
                page.click('#open-pooh-account')
                page.wait_for_selector('#account-agent-authorization', state='visible')
                page.click('#account-agent-cancel')
                page.wait_for_function("state.agents.minimax.login.status === 'cancelled'")
                assert page.locator('#account-agent-link').get_attribute('href') is None
                report['checks'].append('Close/reopen restores pending attempt; cancellation clears authorization')
                page.click('#account-agent-start')
                page.wait_for_selector('#account-agent-authorization', state='visible')
                peer.with_suffix('.approved').touch()
                page.wait_for_function("state.agents.minimax.execution_ready === true")
                assert page.locator('#account-agent-model').input_value() == 'minimax/browser-test'
                assert page.locator('#account-agent-link').get_attribute('href') is None
                assert page.locator('#account-agent-signin').is_hidden()
                assert page.locator('#account-agent-model-field').is_visible()
                page.locator('#pooh-account-dialog').screenshot(path=str(out / 'minimax-connected.png'))
                previous_backend = page.locator('#backend').input_value()
                page.click('#account-tab-deepseek-harness')
                page.wait_for_function("document.querySelector('#account-agent-badge').textContent === '尚未安装'")
                assert page.locator('#account-agent-manual').is_visible()
                assert page.locator('#account-agent-signin').is_hidden()
                assert page.locator('#account-codex-panel').is_hidden()
                page.locator('#pooh-account-dialog').screenshot(path=str(out / 'deepseek-setup.png'))
                page.click('#account-tab-codex')
                page.wait_for_function("document.querySelector('#account-codex-model').options.length > 1")
                assert page.locator('#account-agent-panel').is_hidden()
                page.select_option('#account-codex-model', 'codex-test')
                assert page.locator('#codex-model').input_value() == 'codex-test'
                assert page.locator('#backend').input_value() == previous_backend
                page.locator('#account-tab-codex').focus()
                page.keyboard.press('ArrowRight')
                assert page.locator('#account-tab-minimax').get_attribute('aria-selected') == 'true'
                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.locator('#pooh-account-dialog').evaluate('(e) => e.scrollWidth <= e.clientWidth + 1')
                page.locator('#pooh-account-dialog').screenshot(path=str(out / 'minimax-mobile.png'))
                page.set_viewport_size({'width': 1500, 'height': 1050})
                report['checks'].append('Provider tabs isolate controls; Codex picker sync; keyboard switching; mobile layout without horizontal overflow')
                page.click('#account-agent-use')
                assert page.locator('#backend').input_value() == 'minimax'
                assert not page.locator('#pooh-account-dialog').is_visible()
                storage = page.evaluate('JSON.stringify(localStorage)')
                assert 'TEST-1234' not in storage and 'oauth-authorize' not in storage
                report['checks'].append('Successful login automatically refreshes models; explicit selection; no authorization data in browser storage')
                page.screenshot(path=str(out / 'connected.png'))
                assert not report['browser_errors'], report['browser_errors']
                report['status'] = 'done'
            finally:
                browser.close()
    except BaseException as exc:
        report.update(status='failed', error=str(exc))
        raise
    finally:
        record.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(record, flush=True)


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
