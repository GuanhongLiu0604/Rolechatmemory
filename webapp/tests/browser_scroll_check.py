"""Bounded real-browser layout check. DOM-only long-chat fixture, no send/API/review actions."""
from pathlib import Path
import json
import os
from playwright.sync_api import sync_playwright
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'tests/ui_scroll_artifacts'
OUT.mkdir(exist_ok=True)
password = os.environ.get('APP_PASSWORD') or st.secrets.get('APP_PASSWORD', '')
results = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={'width':1440,'height':1000}, device_scale_factor=1)
    # Keep this check local; use installed fallback fonts if Google Fonts is unavailable.
    context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(('http://127.0.0.1:8501/', 'ws://127.0.0.1:8501/')) else route.abort())
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto('http://127.0.0.1:8501/', wait_until='domcontentloaded')
    page.wait_for_function("document.querySelector('[data-testid=stSelectbox]') || document.querySelector('input[type=password]')")
    if page.locator('input[type=password]').count():
        page.locator('input[type=password]').fill(password)
        page.get_by_role('button', name='进入', exact=True).click()
    page.get_by_role('combobox', name='角色', exact=True).wait_for()
    page.get_by_role('combobox', name='角色', exact=True).click()
    page.get_by_role('option', name='雾雨魔理沙', exact=True).click()
    page.get_by_role('heading', name='雾雨魔理沙', exact=True).wait_for()
    page.keyboard.press('Escape')
    page.locator('.st-key-chat_scroll').wait_for()
    for name, size in [('desktop', {'width':1440,'height':1000}), ('mobile', {'width':390,'height':844})]:
        page.set_viewport_size(size)
        if name == 'mobile':
            page.evaluate('''() => {
              const b=document.querySelector('[data-testid=stSidebarCollapseButton] button');
              if(b && b.getAttribute('aria-expanded') === 'true') b.click();
            }''')
            page.wait_for_function("!document.querySelector('[data-testid=stSidebar]') || document.querySelector('[data-testid=stSidebar]').getBoundingClientRect().right <= 2")
        page.locator('.st-key-chat_scroll').wait_for(state='visible')
        # Non-persistent fixture to exercise a long scroll range without paying for a reply.
        page.evaluate('''() => {
          const wrap = document.querySelector('.st-key-chat_scroll .chat-wrap');
          wrap.querySelectorAll('[data-browser-fixture]').forEach(n=>n.remove());
          for(let i=0;i<30;i++) {
            const p=document.createElement('p');p.dataset.browserFixture='true';
            p.textContent='布局检查用临时记录 '+(i+1)+'：这不是实际聊天，不写入记忆。';
            wrap.appendChild(p);
          }
        }''')
        page.wait_for_function("document.querySelector('.st-key-chat_scroll').getBoundingClientRect().height > 100")
        assert page.locator('[data-testid="stException"]').count() == 0
        if name == 'mobile':
            # Desktop test intentionally left the reader at the top. Resizing must
            # preserve that, not force bottom. Explicitly resume following for this case.
            page.evaluate("() => {const n=document.querySelector('.st-key-chat_scroll');n.scrollTop=n.scrollHeight;n.dispatchEvent(new Event('scroll'));const p=document.createElement('p');p.textContent='继续跟随新增内容';n.querySelector('.chat-wrap').appendChild(p);}")
        try:
            page.wait_for_function("(() => { const n=document.querySelector('.st-key-chat_scroll'); return n.scrollHeight-n.clientHeight-n.scrollTop < 50; })()", timeout=4000)
        except Exception:
            print('SCROLL_DIAGNOSTIC', errors, page.evaluate("() => {const n=document.querySelector('.st-key-chat_scroll');return {tag:n.outerHTML.slice(0,900),top:n.scrollTop,height:n.clientHeight,total:n.scrollHeight,frames:[...document.querySelectorAll('iframe')].map(f=>({title:f.title,src:f.src,html:f.srcdoc?.slice(0,300)}))};}"))
            raise
        before = page.locator('[data-testid="stForm"]').last.bounding_box()
        page.evaluate('''() => {
          const n=document.querySelector('.st-key-chat_scroll');
          n.scrollTop=0; n.dispatchEvent(new Event('scroll'));
          const p=document.createElement('p');p.textContent='模拟流式新增内容，仅限浏览器夹具';
          n.querySelector('.chat-wrap').appendChild(p);
        }''')
        page.evaluate('() => new Promise(resolve => setTimeout(resolve, 300))')
        assert page.locator('.st-key-chat_scroll').evaluate('(n)=>n.scrollTop') < 5, 'Reading position was stolen'
        after = page.locator('[data-testid="stForm"]').last.bounding_box()
        assert abs(before['y']-after['y']) < 2, 'Composer moved during appended content'
        metric = page.evaluate('''() => {
          const info = key => {
            const root=document.querySelector('.st-key-'+key);
            const nodes=[root,...root.querySelectorAll('*')];
            const scroll=nodes.find(n=> /auto|scroll/.test(getComputedStyle(n).overflowY) && n.clientHeight>60 && n.scrollHeight>n.clientHeight+10);
            const r=root.getBoundingClientRect();
            return {height:r.height,scrollable:!!scroll, client:scroll?.clientHeight, total:scroll?.scrollHeight, cssHeight:getComputedStyle(root).height};
          };
          return {chat:info('chat_scroll'),memory:info('memory_scroll'), pageWidth:document.documentElement.scrollWidth, viewport:innerWidth, customCss:[...document.querySelectorAll('style')].filter(s=>s.textContent.includes('.st-key-chat_scroll')).map(s=>s.textContent.slice(s.textContent.indexOf('/* Named'), s.textContent.indexOf('/* popover'))), media:matchMedia('(max-width: 640px)').matches};
        }''')
        metric['viewport_name'] = name
        metric['fixture'] = 'DOM-only long history, no API or stored changes'
        results.append(metric)
        assert metric['chat']['scrollable'], metric
        assert metric['chat']['height'] <= 590, metric
        assert metric['memory']['height'] <= 590, metric
        if name == 'mobile':
            assert metric['chat']['height'] <= 450, metric
            assert metric['memory']['height'] <= 340, metric
        assert metric['pageWidth'] <= size['width']+2, metric
        if not os.environ.get('NO_SCREENSHOTS'):
            page.screenshot(path=str(OUT/f'{name}.png'), full_page=True)
    browser.close()
(OUT/'metrics.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(json.dumps(results,ensure_ascii=False,indent=2))
