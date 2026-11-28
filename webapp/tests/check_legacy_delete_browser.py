"""Read-only check: an already-deleted real legacy record is archived, never delete live data."""
from pathlib import Path
import json
import os
import streamlit as st
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
records = json.loads((ROOT/'data/memory_式波明日香.json').read_text())
deleted = [m for m in records if m.get('status') == 'deleted']
assert deleted, 'No already-deleted record for read-only check'
text = deleted[0]['text']
password = os.environ.get('APP_PASSWORD') or st.secrets.get('APP_PASSWORD', '')
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width':1440,'height':1000})
    page.goto('http://127.0.0.1:8501/', wait_until='domcontentloaded')
    page.wait_for_function("document.querySelector('[data-testid=stSelectbox]') || document.querySelector('input[type=password]')")
    if page.locator('input[type=password]').count():
        page.locator('input[type=password]').fill(password)
        page.get_by_role('button', name='进入', exact=True).click()
    page.get_by_role('heading', name='式波明日香', exact=True).wait_for()
    archive = page.get_by_text(f'处理记录（{len(deleted)}）', exact=True)
    archive.wait_for()
    assert page.locator('[data-testid=stException]').count() == 0
    # Closed archive must not expose the deleted text in the normal candidate list.
    assert not page.get_by_text(text, exact=True).is_visible()
    archive.click()
    page.get_by_text(text, exact=True).wait_for(state='visible')
    assert page.get_by_role('button', name='确认删除候选', exact=True).count() == 0
    browser.close()
print('Already-deleted legacy record is hidden from candidates and visible only after opening archive. No delete or API action performed.')
