"""YouTube Music recommendations, played in the Apple Music app.
   radio.py "song artist"        start a radio
   radio.py --dry-run "song"     only show the queue and matches"""
import argparse, difflib, itertools, json, pathlib, random, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
import requests
from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicError

HERE = pathlib.Path(__file__).parent
JSON, T0 = False, time.time()
def emit(kind, text, **extra):
    print(json.dumps({'kind': kind, 'text': text, **extra}) if JSON else f'{kind}: {text}' + ''.join(f'  [{k}: {v}]' for k, v in extra.items() if k != 'songs'), flush=True)
label = lambda t: f"{t['title']} - {(t.get('artists') or [{'name': '?'}])[0]['name']}"
VERSION = re.compile(r'\b(remix|live|acoustic|version|sped up|slowed|instrumental|karaoke|edit|demo|cover|mix|reverb|8d|lofi|lo-fi)\b', re.I)
clean = lambda s: re.sub(r'[\W_]+', ' ', re.sub(r'[\(\[].*?[\)\]]|\s-\s.*$', '', s.lower())).strip()
sim = lambda a, b: difflib.SequenceMatcher(None, clean(a), clean(b)).ratio()
tags = lambda s: {m.lower() for m in VERSION.findall(s)}

same = lambda a, b: a.casefold().strip() == b.casefold().strip()

def seconds(text):
    n = 0
    for p in (text or '0').split(':'): n = n * 60 + int(p)
    return n

def itunes(path, **params):
    r = requests.get('https://itunes.apple.com/' + path, timeout=15, params=params)
    r.raise_for_status()
    return r.json()['results']

CATALOGUE = {}
def catalogue(artist, country):
    """An artist's own songs. Apple's search misses many tracks that are listed here."""
    key = (clean(artist), country)
    if key not in CATALOGUE:
        ids = [x['artistId'] for x in itunes('search', term=artist, entity='musicArtist', limit=5, country=country)
               if clean(x['artistName']) == clean(artist)][:2]
        CATALOGUE[key] = [x for i in ids for x in itunes('lookup', id=i, entity='song', limit=200, country=country)
                          if x.get('wrapperType') == 'track']
    return CATALOGUE[key]

def best_match(track, results):
    title, artist = track['title'], (track.get('artists') or [{'name': ''}])[0]['name']
    secs, best, score = seconds(track.get('length')), None, 0
    for x in results:
        if tags(title) != tags(x['trackName']) or not x.get('isStreamable', True): continue
        a = 1.0 if clean(artist) and clean(artist) in clean(x['artistName']) else sim(artist, x['artistName'])
        t, gap = sim(title, x['trackName']), abs(x.get('trackTimeMillis', 0) / 1000 - secs) if secs else 0
        if t < .75 or a < .6 or gap > 15: continue
        s = t + a - gap / 30 + sim(artist, x['artistName']) / 5   # prefer the plain credit
        if s > score: best, score = x, s
    return best

def match(track, country):
    title, artist = track['title'], (track.get('artists') or [{'name': ''}])[0]['name']
    term = f'{re.sub(r"[(\[].*?[)\]]", "", title)} {artist}'
    found = best_match(track, itunes('search', term=term, entity='song', limit=25, country=country))
    return found or (best_match(track, catalogue(artist, country)) if clean(artist) else None)

def osa(*args):
    r = subprocess.run(['osascript', *args], capture_output=True, text=True, timeout=120)
    if r.returncode: raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()

def now():
    out = osa('-e', '''if application "Music" is not running then return "quit" & tab & "" & tab & "0"
tell application "Music"
set s to player state as text
try
return s & tab & (name of current track) & tab & (((duration of current track) - (player position)) as integer)
end try
return s & tab & "" & tab & "0"
end tell''').split('\t')
    return out[0], out[1], int(out[2])

def tell(cmd): return osa('-e', f'tell application "Music" to {cmd}')

def show(song):
    subprocess.run(['open', song['trackViewUrl'].replace('https:', 'music:', 1)], check=True); time.sleep(2.5)

def row(mode, song): return osa(str(HERE / 'row.applescript'), mode, song['trackName'])

def started(song, seconds=4):
    end = time.time() + seconds
    while time.time() < end:
        time.sleep(.15); state, title, _left = now()
        if state == 'playing' and same(title, song['trackName']): return True
    return False

def queue(song):
    """Put the song next in Music's own queue, in the background when Music allows it."""
    r = subprocess.run([str(HERE / 'musicctl'), 'queue', song['trackViewUrl'].replace('https:', 'music:', 1), song['trackName']],
                       capture_output=True, text=True, timeout=40)
    out = r.stdout.strip() or r.stderr.strip() or f'helper exit {r.returncode}'
    return out.startswith('PICKED'), out

def play(song):
    """Start this exact song now. Returns 'OK how' or 'FAIL why'."""
    ok, why = queue(song)
    if ok:
        time.sleep(.3); tell('next track'); tell('play')      # Play Next puts it right after the current song
        if started(song): return f'OK {why}'
        tell('play')
        if started(song, 2): return f'OK second try, {why}'
        why = f'queued but {now()[:2]}; {why}'
    show(song); where = row('where', song)
    if where[:1].isdigit():
        osa('-l', 'JavaScript', str(HERE / 'dblclick.js'), *where.split())
        if started(song): return f'OK double-click; {why}'
    return f'FAIL {why}; row {where}'

def music_in_front():
    try:
        asn = subprocess.run(['lsappinfo', 'front'], capture_output=True, text=True, timeout=5).stdout.strip()
        return 'com.apple.Music"' in subprocess.run(['lsappinfo', 'info', '-only', 'bundleid', asn], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired): return False

class Listening:
    """Follows one song in Music: pauses, how much was really heard, and how it ended."""
    def __init__(self, song, heard=None):
        self.name, self.heard = song['trackName'], heard
        self.length = song.get('trackTimeMillis', 0) / 1000
        self.listened, self.last, self.left, self.state = 0, time.time(), None, 'playing'
        self.over, self.natural, self.quit, self.title = False, False, False, self.name

    def tick(self):
        state, title, left = now(); t = time.time(); gap = t - self.last
        if state == 'stopped':                     # can also be the moment between two songs
            time.sleep(1.5); state, title, left = now()
        if state in ('stopped', 'quit') or (title and not same(title, self.name)):
            self.over = True; self.title = '' if state in ('stopped', 'quit') else title
            self.quit = state == 'quit'
            self.natural = self.left is not None and self.state == 'playing' and self.left - gap <= 3
            return
        if state == 'playing': self.listened += min(gap, 10)
        if state != self.state and state in ('playing', 'paused'): emit('state', state)
        self.state, self.left, self.last = state, left, t
        if self.heard and self.length and self.listened >= min(self.length / 2, 240): self.heard(); self.heard = None

    def until_queue_time(self):
        """Adding a song changes the page in Music, so wait while the user is looking at Music."""
        told = False
        while True:
            self.tick()
            if self.over or not music_in_front() or (self.state == 'playing' and self.left <= 40): return
            if not told: emit('waiting', 'The next song is added when you leave the Music window'); told = True
            time.sleep(2)

    def until_over(self):
        while not self.over:
            time.sleep(1 if (self.left or 99) < 10 else 3); self.tick()

def radio(yt, seeds, seen):
    """YouTube Music radio for each seed video, interleaved; continues from the last songs."""
    while seeds:
        lists = []
        for v in seeds:                            # some videos have no radio: move on to the next one
            try: lists.append(yt.get_watch_playlist(videoId=v, radio=True, limit=25)['tracks'])
            except (YTMusicError, KeyError): continue
            if len(lists) == 5: break
        if not lists: emit('skip', 'YouTube Music has no radio for this'); return
        fresh = []
        for i in range(max(map(len, lists))):
            for l in lists:
                if i < len(l) and l[i]['videoId'] not in seen:
                    seen.add(l[i]['videoId']); fresh.append(l[i])
        if not fresh: return
        for i, t in enumerate(fresh):
            emit('recs', f'{len(fresh) - i} from YouTube Music', songs=[label(x) for x in fresh[i:i + 12]]); yield t
        seeds = [t['videoId'] for t in fresh[-len(lists):]]

def find_seeds(yt, text, me=None):
    """A search, a song link or a playlist link -> (description, seed video ids)."""
    m = re.search(r'[?&]list=([\w-]+)', text)
    if m and not m[1].startswith('RD'):
        try: pl = (me or yt).get_playlist(m[1], limit=200)
        except Exception:                          # fallback: the optional Google sign-in
            import ytauth
            s = ytauth.session()
            if not s: sys.exit('Could not open that playlist. If it is private, log in to YouTube Music first.')
            ids = ytauth.playlist(s, m[1])
            return 'your playlist', random.sample(ids, len(ids))
        ids = [t['videoId'] for t in pl['tracks'] if t.get('videoId')]
        return f"playlist {pl['title']}", random.sample(ids, len(ids))
    m = re.search(r'(?:[?&]v=|youtu\.be/)([\w-]{11})', text)
    if m: return 'song link', [m[1]]
    found = yt.search(text, filter='songs')
    if not found: return '', []
    found[0]['length'] = found[0].get('duration')
    return label(found[0]), [found[0]['videoId']], found[0]

def signed_in():
    """Browser-signed-in YouTube Music if set up, else None."""
    try:
        import ytauth
        return ytauth.browser_client()
    except Exception as e:
        emit('skip', f'YouTube Music sign-in not usable, continuing signed out ({type(e).__name__})')

def add_history(me, video, title):
    try:
        import ytauth
        ytauth.mark_played(me, video); emit('history', title)
    except Exception as e: emit('skip', f'history not updated: {type(e).__name__}: {str(e)[:80]}')

def video_ids(tracks, count=8):
    """Ids of a few random tracks; YouTube Music often leaves the id out here, so search for those."""
    picked = random.sample(tracks, min(count, len(tracks)))
    def one(t):
        if t.get('videoId'): return t['videoId']
        try: return YTMusic().search(label(t).replace(' - ', ' '), filter='songs')[0]['videoId']
        except (YTMusicError, LookupError, requests.RequestException): return None
    with ThreadPoolExecutor(4) as pool: return list(dict.fromkeys(filter(None, pool.map(one, picked))))

def my_mix(me):
    if me:
        try:
            import ytauth
            ids = ytauth.home_seeds(me)
            if ids:
                top = ids[:20]; random.shuffle(top)
                return 'your YouTube Music home page', top
        except Exception as e: emit('skip', f'home page not available, using likes ({type(e).__name__})')
        for what, get in (('liked songs', lambda: me.get_liked_songs(limit=200)['tracks']), ('recent history', me.get_history)):
            try: ids = video_ids(get()[:200])
            except Exception: continue
            if ids: return f'your {what}', ids
    return my_likes()

def my_likes():
    import ytauth
    s = ytauth.session()
    if not s: sys.exit('Log in to YouTube Music to use My mix.')
    ids = ytauth.liked(s)
    if not ids: sys.exit('No liked songs found in this Google account.')
    return f'your {len(ids)} liked songs', random.sample(ids, len(ids))

def matched(tracks, country):
    for t in tracks:
        try: song = match(t, country)
        except requests.RequestException as e: emit('skip', f'search failed: {e}'); time.sleep(5); continue
        if song: yield {**song, 'videoId': t['videoId']}
        else: emit('skip', f'no exact match: {label(t)}')

def current_song(yt):
    """The song playing in Music and its YouTube Music twin -> (song, name, seeds)."""
    title, artist, length = osa('-e', '''tell application "Music"
return (name of current track) & tab & (artist of current track) & tab & ((duration of current track) as integer)
end tell''').split('\t')
    song = {'trackName': title, 'artistName': artist, 'trackTimeMillis': int(length) * 1000}
    found = yt.search(f'{title} {artist}', filter='songs')
    if not found: return song, '', []
    twin = best_match({'title': title, 'artists': [{'name': artist}], 'length': ''},
                      [{'trackName': f['title'], 'artistName': ' '.join(x['name'] for x in f['artists']), 'videoId': f['videoId']} for f in found[:5] if f.get('artists')])
    if twin: song['videoId'] = twin['videoId']     # only a sure match may go into the history
    return song, f'{title} - {artist}', [twin['videoId'] if twin else found[0]['videoId']]

def main():
    global JSON
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('song', nargs='?', help='song name, or a YouTube Music song/playlist link')
    p.add_argument('--current', action='store_true', help='start from the song playing in Music')
    p.add_argument('--likes', action='store_true', help='your mix: YouTube Music home page, or liked songs')
    p.add_argument('--pick', help=argparse.SUPPRESS)       # a suggestion chosen in the app (JSON)
    p.add_argument('--country', default='IN'); p.add_argument('--dry-run', action='store_true'); p.add_argument('--json', action='store_true')
    a = p.parse_args(); JSON = a.json
    if not (a.song or a.likes or a.current or a.pick): p.error('give a song, a link, --likes or --current')
    yt = YTMusic(); me = signed_in(); song, first, seen = None, [], set()
    if a.current:
        if now()[0] != 'playing': sys.exit('Nothing is playing in Music.')
        song, name, seeds = current_song(yt)
    elif a.pick: track = json.loads(a.pick); name, seeds, first = label(track), [track['videoId']], [track]
    else: name, seeds, *first = my_mix(me) if a.likes else find_seeds(yt, a.song, me)
    if not seeds: sys.exit('Nothing found on YouTube Music.')
    emit('seed', name)
    if song or first: seen.update(seeds)
    songs = matched(itertools.chain(first, radio(me or yt, seeds, seen)), a.country)
    if a.dry_run:
        for _, s in zip(range(8), songs): emit('match', f"{s['trackName']} - {s['artistName']}"); time.sleep(1)
        return
    playing, failures = song['trackName'] if song else '', 0
    with ThreadPoolExecutor(1) as finder, ThreadPoolExecutor(1) as history:
        song = song or next(songs, None)
        while song:
            upcoming = finder.submit(next, songs, None)        # look it up while this one starts
            how = 'OK already playing' if same(playing, song['trackName']) else play(song)
            emit('playing' if how.startswith('OK') else 'failed', f"{song['trackName']} - {song['artistName']}", how=how, at=round(time.time() - T0, 1), video=song.get('videoId', ''))
            if not how.startswith('OK'):
                failures += 1; playing = ''
                if failures == 3: sys.exit('Three songs in a row failed to start; stopping.')
                song = upcoming.result(); continue
            failures, video = 0, song.get('videoId')
            heard = (lambda v=video, n=song['trackName']: history.submit(add_history, me, v, n)) if me and video else None
            ear = Listening(song, heard); following = upcoming.result()
            ear.until_queue_time()
            if following and not ear.over:
                ok, why = queue(following)
                emit('next', f"{following['trackName']} - {following['artistName']}", how=why)
            ear.until_over(); playing = ear.title
            if ear.quit: emit('ended', 'Music was closed'); return
            if following and same(playing, following['trackName']) or ear.natural: song = following; continue
            if not playing: emit('ended', 'Music was stopped'); return
            # The user picked another song: it becomes the new start of the radio.
            song, name, seeds = current_song(yt); playing = song['trackName']
            if not seeds: sys.exit('That song was not found on YouTube Music.')
            seen.update(seeds); emit('seed', name)
            songs = matched(radio(me or yt, seeds, seen), a.country)

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: print('\nStopped.')
