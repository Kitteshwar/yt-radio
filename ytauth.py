"""Optional YouTube Music sign-in. Secrets live only in the macOS Keychain.
   ytauth.py browser | browser-check | browser-logout     main sign-in: home, history, likes, private playlists
   ytauth.py login | check | logout                       optional fallback: Google OAuth, likes and playlists only
   ytauth.py like VIDEO_ID | status"""
import getpass, json, shlex, subprocess, sys, time, webbrowser
import keyring, requests
from ytmusicapi import OAuthCredentials, YTMusic
from ytmusicapi.exceptions import YTMusicServerError
from ytmusicapi.models.content.enums import LikeStatus

SERVICE, ACCOUNT, BROWSER = 'YT Radio', 'youtube-oauth', 'youtube-browser'
YTM = 'https://music.youtube.com'

def load():
    raw = keyring.get_password(SERVICE, ACCOUNT)
    return json.loads(raw) if raw else None

API = 'https://www.googleapis.com/youtube/v3/'

def session():
    """Requests session for the official YouTube Data API, or None if nobody is signed in."""
    d = load()
    if not d: return None
    fresh = OAuthCredentials(client_id=d['client_id'], client_secret=d['client_secret']).refresh_token(d['token']['refresh_token'])
    if 'access_token' not in fresh:
        raise RuntimeError(f"Google sign-in has expired ({fresh.get('error', 'unknown error')}). Run ytauth.sh login again.")
    s = requests.Session(); s.headers['Authorization'] = 'Bearer ' + fresh['access_token']
    return s

def get(s, path, **params):
    r = s.get(API + path, params=params, timeout=15)
    if not r.ok:
        e = r.json().get('error', {}) if 'json' in r.headers.get('content-type', '') else {}
        raise RuntimeError(f"YouTube API {r.status_code}: {(e.get('errors') or [{}])[0].get('reason', '')} {e.get('message', '')[:200]}")
    return r.json()

def pages(s, path, count, **params):
    items, token = [], None
    while len(items) < count:
        d = get(s, path, maxResults=50, **params, **({'pageToken': token} if token else {}))
        items += d.get('items', []); token = d.get('nextPageToken')
        if not token: break
    return items

def liked(s, count=200):
    """Video ids of the newest liked songs: the Liked Music list, else liked videos in the Music category."""
    try:
        ids = [i['contentDetails']['videoId'] for i in pages(s, 'playlistItems', count, part='contentDetails', playlistId='LM')]
        if ids: return ids
    except RuntimeError: pass
    return [i['id'] for i in pages(s, 'videos', count, part='snippet', myRating='like') if i['snippet'].get('categoryId') == '10']

def login():
    cid = input('Client ID: ').strip()
    secret = getpass.getpass('Client secret (stays hidden as you paste): ').strip()
    creds = OAuthCredentials(client_id=cid, client_secret=secret)
    code = creds.get_code()
    if 'device_code' not in code: sys.exit(f"Google refused the client: {code.get('error')} {code.get('error_description', '')}")
    print(f"\nOpening {code['verification_url']}\nEnter this code there: {code['user_code']}\nWaiting for you to approve...")
    webbrowser.open(code['verification_url'])
    wait, end = code.get('interval', 5), time.time() + code['expires_in']
    while time.time() < end:
        time.sleep(wait)
        t = creds.token_from_code(code['device_code'])
        if 'access_token' in t: break
        if t.get('error') == 'slow_down': wait += 5
        elif t.get('error') != 'authorization_pending': sys.exit(f"Sign-in failed: {t.get('error')}")
    else: sys.exit('The code expired. Run login again.')
    if 'refresh_token' not in t: sys.exit('Google returned no refresh token.')
    token = {k: t[k] for k in ('scope', 'token_type', 'access_token', 'refresh_token', 'expires_in')}
    token['expires_at'] = int(time.time()) + t['expires_in']
    keyring.set_password(SERVICE, ACCOUNT, json.dumps({'client_id': cid, 'client_secret': secret, 'token': token}))
    print('Signed in; saved to the Keychain.\n'); check()

def check():
    """Read-only: what can this sign-in see through the official API?"""
    s = session()
    if not s: sys.exit('Not signed in.')
    for name, f in (('liked songs', lambda: len(liked(s))), ('my playlists', lambda: len(pages(s, 'playlists', 50, part='id', mine='true')))):
        try: print(f'{name}: OK ({f()} found)')
        except Exception as e: print(f'{name}: FAILED {str(e)[:260]}')

def playlist(s, pid, count=200):
    return [i['contentDetails']['videoId'] for i in pages(s, 'playlistItems', count, part='contentDetails', playlistId=pid)]

def like(video):
    try:
        yt = browser_client()
        if yt:
            yt.rate_song(video, LikeStatus.LIKE); print('Liked on YouTube Music.'); return
    except Exception as e: print(f'browser sign-in failed ({type(e).__name__}), trying Google sign-in', file=sys.stderr)
    s = session()
    if not s: sys.exit('Log in to YouTube Music to like songs.')
    r = s.post(API + 'videos/rate', params={'id': video, 'rating': 'like'}, timeout=15)
    if not r.ok: sys.exit(f'YouTube refused the like ({r.status_code}).')
    print('Liked on YouTube.')

def parse_curl(text):
    """Chrome's 'Copy as cURL' -> only the headers needed to act as this YouTube Music session."""
    try: parts = shlex.split(text.replace('\\\n', ' '))
    except ValueError: parts = []
    if not parts or parts[0] != 'curl' or not any(p.startswith(YTM + '/') for p in parts):
        sys.exit("The clipboard doesn't hold a music.youtube.com request. Use right-click > Copy > Copy as cURL.")
    h = {}
    for flag, value in zip(parts, parts[1:]):
        if flag in ('-H', '--header') and ':' in value:
            k, v = value.split(':', 1); h[k.strip().lower()] = v.strip()
        elif flag in ('-b', '--cookie'): h['cookie'] = value
    if '__Secure-3PAPISID=' not in h.get('cookie', ''): sys.exit('That request is not signed in. Pick a "browse" request while logged in.')
    return {'cookie': h['cookie'], 'x-goog-authuser': h.get('x-goog-authuser', '0'), 'user-agent': h.get('user-agent', 'Mozilla/5.0'),
            'origin': YTM, 'accept': '*/*', 'content-type': 'application/json', 'authorization': 'SAPISIDHASH set-per-request',
            **({'x-goog-pageid': h['x-goog-pageid']} if 'x-goog-pageid' in h else {})}

def browser_client():
    """YTMusic signed in with the browser session, or None."""
    raw = keyring.get_password(SERVICE, BROWSER)
    return YTMusic(json.loads(raw)) if raw else None

def browser():
    input('In Chrome, copy the request as cURL, then press Return here (do not paste it)... ')
    headers = parse_curl(subprocess.run(['pbpaste'], capture_output=True, text=True).stdout)
    subprocess.run(['pbcopy'], input='', text=True)
    keyring.set_password(SERVICE, BROWSER, json.dumps(headers))
    print('Saved to the Keychain and cleared the clipboard.\n'); browser_check()

def browser_check():
    """Read-only."""
    yt = browser_client()
    if not yt: sys.exit('No browser sign-in saved.')
    for name, f in (('account', lambda: 'signed in' if yt.get_account_info().get('accountName') else 'NOT signed in'),
                    ('home', lambda: f'{len(home_seeds(yt))} songs'), ('history', lambda: f'{len(yt.get_history())} songs')):
        try: print(f'{name}: OK ({f()})')
        except Exception as e: print(f'{name}: FAILED {type(e).__name__}: {str(e)[:160]}')

def account_line(info):
    return '\t'.join(('in', info['accountName'], info.get('channelHandle') or ''))

def status():
    """Prints in (with name and handle), out (login ended), none (never set up) or unknown (offline)."""
    try:
        yt = browser_client()
        info = yt.get_account_info() if yt else {}
        print('none' if not yt else account_line(info) if info.get('accountName') else 'out')
    except (requests.ConnectionError, requests.Timeout): print('unknown')
    except KeyError: print('out')                  # the account menu has no account in it
    except YTMusicServerError as e: print('out' if 'HTTP 401' in str(e) or 'HTTP 403' in str(e) else 'unknown')

def browser_clip():
    """Same as browser, for the app: the request is already on the clipboard."""
    headers = parse_curl(subprocess.run(['pbpaste'], capture_output=True, text=True).stdout)
    subprocess.run(['pbcopy'], input='', text=True)
    try: info = YTMusic(headers).get_account_info()
    except KeyError: info = {}
    if not info.get('accountName'): sys.exit('YouTube Music did not accept that login. Copy a fresh request and try again.')
    keyring.set_password(SERVICE, BROWSER, json.dumps(headers)); print(account_line(info))

def browser_logout():
    if keyring.get_password(SERVICE, BROWSER): keyring.delete_password(SERVICE, BROWSER)
    print('Removed from the Keychain. To end the session at Google too, sign it out at myaccount.google.com/device-activity')

def home_seeds(yt):
    """Song ids from the personalised home page, best rows first."""
    ids = []
    for shelf in yt.get_home(limit=6):
        for c in shelf.get('contents') or []:
            if c and c.get('videoId') and c['videoId'] not in ids: ids.append(c['videoId'])
    return ids

def mark_played(yt, video):
    r = yt.add_history_item(yt.get_song(video))
    if r.status_code != 204: raise RuntimeError(f'YouTube Music answered {r.status_code}')

def logout():
    d = load()
    if not d: sys.exit('Not signed in.')
    r = requests.post('https://oauth2.googleapis.com/revoke', data={'token': d['token']['refresh_token']}, timeout=15)
    keyring.delete_password(SERVICE, ACCOUNT)
    print('Removed from the Keychain;', 'access revoked at Google.' if r.ok else 'revoke failed, remove it at myaccount.google.com/permissions')

if __name__ == '__main__':
    cmds = {'login': login, 'check': check, 'logout': logout, 'browser': browser, 'browser-clip': browser_clip, 'status': status, 'browser-check': browser_check, 'browser-logout': browser_logout}
    liking = len(sys.argv) == 3 and sys.argv[1] == 'like'
    if not liking and (len(sys.argv) != 2 or sys.argv[1] not in cmds): sys.exit(__doc__)
    try: like(sys.argv[2]) if liking else cmds[sys.argv[1]]()
    except (KeyboardInterrupt, EOFError): sys.exit('\nCancelled.')
    except Exception as e: sys.exit(f'{type(e).__name__}: {str(e)[:300]}')
