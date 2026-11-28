"""Bounded desktop/mobile control check; no chat sends, writes or paid API calls."""
from pathlib import Path
import json
import os
import streamlit as st
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'tests/ablation_ui_artifacts'
OUT.mkdir(exist_ok=True)
password = os.environ.get('APP_PASSWORD') or st.secrets.get('APP_PASSWORD', '')
rows = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    try:
        context = browser.new_context(viewport={'width':1440,'height':1000})
        context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(('http://127.0.0.1:8501/', 'ws://127.0.0.1:8501/')) else route.abort())
        page = context.new_page()
        page.goto('http://127.0.0.1:8501/',wait_until='domcontentloaded')
        page.wait_for_function("document.querySelector('[data-testid=stSelectbox]') || document.querySelector('input[type=password]')")
        if page.locator('input[type=password]').count():
            page.locator('input[type=password]').fill(password)
            page.get_by_role('button',name='进入',exact=True).click()
        page.get_by_role('combobox',name='角色',exact=True).wait_for()
        sidebar = page.locator('[data-testid=stSidebar]')
        sidebar.get_by_text('消融实验',exact=True).click()
        for name, size in [('desktop',{'width':1440,'height':1000}),('mobile',{'width':390,'height':844})]:
            page.set_viewport_size(size)
            if name == 'mobile':
                # Offscreen transformed content is still is_visible() in Playwright.
                # Wait for Streamlit's native collapsed-state update before opening it.
                page.wait_for_function("document.querySelector('[data-testid=stSidebar]')?.dataset.collapsed === 'true'")
                page.locator('[data-testid=stExpandSidebarButton] button, button[data-testid=stExpandSidebarButton], [data-testid=stSidebarCollapsedControl] button').first.click()
                page.wait_for_function("document.querySelector('[data-testid=stSidebar]')?.dataset.collapsed === 'false'")
            for label,g,pv,code in [('全关基线',False,False,'g0p0'),('仅门控',True,False,'g1p0'),('仅来源',False,True,'g0p1'),('完整系统',True,True,'g1p1')]:
                sidebar.get_by_role('button',name=label,exact=True).click()
                expect(sidebar.get_by_text(f'当前：{"基线（全关）" if code == "g0p0" else label} · {code}',exact=True)).to_be_visible()
                expect(sidebar.get_by_label('实验模式',exact=True)).to_be_checked()
                assert sidebar.get_by_label('门控',exact=True).is_checked() == g
                assert sidebar.get_by_label('来源证据',exact=True).is_checked() == pv
                assert page.locator('[data-testid=stException]').count() == 0
                assert page.get_by_role('button',name='确认采用',exact=True).count() == 0
            # Independent switches must also work, not merely the preset labels.
            sidebar.get_by_text('门控',exact=True).click()
            expect(sidebar.get_by_text('当前：仅来源 · g0p1',exact=True)).to_be_visible()
            sidebar.get_by_text('来源证据',exact=True).click()
            expect(sidebar.get_by_text('当前：基线（全关） · g0p0',exact=True)).to_be_visible()
            sidebar.get_by_text('实验模式',exact=True).click()
            expect(sidebar.get_by_text('当前：正式模式 · 两模块全开',exact=True)).to_be_visible()
            for label in ('门控','来源证据'):
                expect(sidebar.get_by_label(label,exact=True)).to_be_checked()
                expect(sidebar.get_by_label(label,exact=True)).to_be_disabled()
            sidebar.get_by_role('button',name='完整系统',exact=True).click()
            expect(sidebar.get_by_text('当前：完整系统 · g1p1',exact=True)).to_be_visible()
            # Capture the actual new surface, not user facts in the formal book.
            sidebar.screenshot(path=str(OUT/f'{name}.png'))
            metrics = page.evaluate('({viewport:innerWidth,width:document.documentElement.scrollWidth})')
            assert metrics['width'] <= metrics['viewport'] + 1
            rows.append({'viewport':name,'presets':4,'independent_switches':True,'formal_forced_on':True,'layout':metrics})
    finally:
        browser.close()
(OUT/'controls.json').write_text(json.dumps({'passed':True,'checks':rows,'chat_sends':0,'memory_actions':0},ensure_ascii=False,indent=2))
print('Desktop/mobile presets, both switches, formal-mode safety and page width passed. No chat or memory actions.')
