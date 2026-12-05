"""Run from backend/ after npm ci in frontend/ and installing Playwright Chromium."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from secrets import token_urlsafe

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright


def exercise(origin, password, film_id, author_headers, follower_headers):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv('CINEATLAS_TEST_CHROMIUM') or None)
        page = browser.new_page()
        page.set_default_timeout(10000)
        page_errors = []
        page.on('pageerror', lambda error: page_errors.append(str(error)))

        def sign_in(username):
            page.get_by_role('button', name='Sign in', exact=True).first.click()
            dialog = page.get_by_role('dialog')
            dialog.get_by_label('Email or username').fill(username)
            dialog.get_by_label('Password', exact=True).fill(password)
            dialog.get_by_role('button', name='Sign in', exact=True).click()
            expect(page.get_by_role('link', name='My profile')).to_contain_text(username)

        page.goto(origin)
        page.keyboard.press('Tab')
        expect(page.get_by_text('Skip to content', exact=True)).to_be_focused()
        page.keyboard.press('Enter')
        expect(page.locator('main')).to_be_focused()
        launcher = page.get_by_role('button', name='Sign in', exact=True).first
        launcher.focus()
        page.keyboard.press('Enter')
        modal = page.get_by_role('dialog', name='Sign in')
        expect(modal.get_by_label('Email or username')).to_be_focused()
        assert modal.evaluate("node => node.matches(':modal')")
        page.keyboard.press('Escape')
        expect(launcher).to_be_focused()
        sign_in('screen_author')
        page.get_by_label('Appearance').select_option('dark')
        page.goto(f'{origin}/notifications')
        audience = page.get_by_label('Who can see my shared activity?')
        expect(audience).to_have_value('friends')
        # A text-field width rule once stretched these native checkboxes across the row.
        choices = page.locator('.community-panel .community-radio input[type="checkbox"]')
        expect(choices).to_have_count(5)
        for width, theme in [(390, 'light'), (1280, 'dark')]:
            page.set_viewport_size({'width':width, 'height':844})
            page.get_by_label('Appearance').select_option(theme)
            for box in choices.all():
                assert box.evaluate("""input => {
                    const control = input.getBoundingClientRect();
                    const text = document.createRange();
                    text.selectNodeContents(input.nextSibling);
                    const first = text.getClientRects()[0];
                    return control.width > 0 && control.width <= 24 &&
                        first.left >= control.right && first.left - control.right <= 16 &&
                        Math.abs((control.top + control.bottom - first.top - first.bottom) / 2) <= 4;
                }"""), f'Misaligned preference at {width}px: {box.get_attribute("type")}'
        page.get_by_label('New reviews', exact=True).check()
        page.get_by_role('button', name='Save preferences').click()
        expect(page.get_by_text('Preferences saved.')).to_be_visible()
        page.goto(f'{origin}/movies/{film_id}')
        page.get_by_label('Your rating').select_option('9')
        page.get_by_role('button', name='Rate film').click()
        expect(page.get_by_role('button', name='Watched — unmark')).to_have_attribute('aria-pressed','true')
        page.get_by_role('textbox',name='Review title',exact=True).fill('Hidden ending')
        page.get_by_label('Review text').fill('A private plot detail.')
        page.get_by_label('Hide my review title and text behind a spoiler warning').check()
        page.get_by_role('button', name='Publish review').click()
        toggle = page.locator('summary').filter(has_text='reveal review')
        expect(toggle).to_be_visible()
        expect(page.get_by_text('Hidden ending', exact=True)).to_be_hidden()
        toggle.focus()
        page.keyboard.press('Enter')
        expect(page.get_by_text('Hidden ending', exact=True)).to_be_visible()

        feed = f'{origin}/api/me/activity'
        with httpx.Client(headers=follower_headers, trust_env=False) as follower:
            assert follower.get(feed).json()['total'] == 0
            page.goto(f'{origin}/notifications')
            audience.select_option('followers')
            page.get_by_role('button', name='Save preferences').click()
            expect(page.get_by_text('Preferences saved.')).to_be_visible()
            assert follower.get(feed).json()['items'][0]['href'] == f'/movies/{film_id}'
            audience.select_option('friends')
            with page.expect_response(lambda r:r.url.endswith('/activity/preferences') and r.request.method=='PATCH' and r.status==200):
                page.get_by_role('button', name='Save preferences').click()
            assert follower.get(feed).json()['total'] == 0
        # Simulate reading the notification on a second device. The focused row
        # must survive the refresh even though its read/unread control changes.
        mark_read = page.get_by_role('button', name='Mark read', exact=True)
        expect(mark_read).to_be_visible()
        dismiss = page.get_by_role('button', name='Dismiss', exact=True)
        dismiss.focus()
        with httpx.Client(base_url=origin + '/api/', headers=author_headers, trust_env=False) as author:
            author.post('me/notifications/read-all').raise_for_status()
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        mark_unread = page.get_by_role('button', name='Mark unread', exact=True)
        expect(mark_unread).to_be_visible()
        expect(dismiss).to_be_focused()
        mark_unread.click()
        expect(page.get_by_role('link', name='Notifications (1 unread)', exact=True)).to_be_visible()
        page.get_by_role('button', name='Mark all as read').click()
        expect(page.get_by_role('link', name='Notifications (0 unread)', exact=True)).to_be_visible()

        page.get_by_role('navigation', name='Main navigation').get_by_role('link', name='Community', exact=True).click()
        member_search = page.get_by_placeholder('Search members…')
        member_search.fill('screen_reader')
        page.locator('.community-results a').click()
        page.locator('button.back-link').click()
        expect(member_search).to_have_value('screen_reader')
        page.get_by_role('button', name='Sign out').click()
        expect(page).to_have_url(origin+'/')
        sign_in('screen_reader')
        page.set_viewport_size({'width':390,'height':844})
        page.get_by_label('Appearance').select_option('light')
        page.get_by_role('navigation', name='Main navigation').get_by_role('link', name='Community', exact=True).click()
        expect(member_search).to_have_value('')
        page.get_by_role('link', name='Activity feed').click()
        expect(page.get_by_text('No shared activity yet.',exact=False)).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.get_by_role('navigation', name='Main navigation').get_by_role('link', name='For You', exact=True).click()
        page.get_by_text('Favorite genres', exact=True).click()
        page.get_by_label('Mystery', exact=True).check()
        with page.expect_response(lambda r:r.url.endswith('/favorite-genres') and r.request.method=='PUT' and r.status==200):
            page.get_by_role('button', name='Save favorite genres').click()
        expect(page.get_by_text('Mystery is one of your favorite genres.',exact=True)).to_be_visible()
        cards = page.locator('.recommendation-grid .movie-title')
        expect(cards.first).to_have_text('Discovery 0')
        first_group = set(cards.all_text_contents())
        page.get_by_role('button', name='Show another selection').click()
        expect(page.get_by_text('Selection 2 of 2')).to_be_visible()
        expect(page.get_by_role('button', name='Show another selection')).to_be_focused()
        assert first_group.isdisjoint(cards.all_text_contents())
        page.reload()
        page.get_by_text('Favorite genres',exact=True).click()
        expect(page.get_by_label('Mystery',exact=True)).to_be_checked()
        expect(page.locator('.recommendation-grid .movie-title').first).to_have_text('Discovery 0')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert not page_errors, page_errors
        browser.close()


def run():
    backend = Path(__file__).resolve().parents[1]
    frontend = backend.parent / 'frontend'
    with tempfile.TemporaryDirectory() as work, closing(socket.socket()) as sock:
        sock.bind(('127.0.0.1', 0))
        origin = f'http://127.0.0.1:{sock.getsockname()[1]}'
        os.environ.update(DATABASE_URL='sqlite:///'+(Path(work)/'browser.db').as_posix(), CINEATLAS_WEB_ORIGINS=origin)
        assets = Path(work)/'dist'
        subprocess.run([shutil.which('npm') or 'npm','run','build','--','--outDir',str(assets)],
                       cwd=frontend,env={**os.environ,'VITE_API_URL':'/api'},check=True)
        subprocess.run([sys.executable,'-m','alembic','upgrade','head'],cwd=backend,check=True)
        from app.main import app
        from app.release import mount_web
        from app.db import SessionLocal
        from app.models import Movie

        mount_web(app, assets)

        with SessionLocal.begin() as db:
            film = Movie(title='Screen Test', year=2020)
            db.add(film)
            db.flush()
            film_id = film.id
            from io import StringIO
            from app.catalog_sync import sync_snapshot
            snapshot = 'film,title,year,genres,runtime\n' + ''.join(
                f"Q{100+i},Discovery {i},2005,{'Mystery' if i == 0 else 'Comedy'},90\n" for i in range(10))
            assert sync_snapshot(db, StringIO(snapshot), apply=True).inserted == 10
        config = uvicorn.Config(app,log_level='error')
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started: break
                time.sleep(.05)
            password=token_urlsafe(24)
            members=[]
            with httpx.Client(base_url=origin+'/api/',trust_env=False) as client:
                for name in ('screen_author','screen_reader'):
                    result=client.post('auth/register',json={'username':name,'email':name+'@example.org','password':password})
                    result.raise_for_status()
                    account=result.json()
                    headers={'Authorization':'Bearer '+account['token']}
                    client.patch('me/profile',headers=headers,json={'display_name':name,'bio':'','profile_public':True}).raise_for_status()
                    members.append((account['user']['id'],headers))
                author_id=members[0][0]
                follower_headers=members[1][1]
                client.post(f'me/social/members/{author_id}',headers=follower_headers,json={'action':'follow'}).raise_for_status()
            exercise(origin,password,film_id,members[0][1],follower_headers)
            print('PASS: Chromium community journey, rating, audience, keyboard spoilers, unread count, Back, account switch, favorite genres and recommendation selections.')
        finally:
            server.should_exit=True
            thread.join(10)


if __name__ == '__main__':
    run()
