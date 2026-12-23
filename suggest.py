"""Song suggestions while typing. Reads one query per line, answers with one JSON line.
Stays open so each search is quick; only the newest query is answered."""
import json, queue, sys, threading
from ytmusicapi import YTMusic

lines = queue.Queue()
def read():
    for line in sys.stdin: lines.put(line.strip())
    lines.put(None)
threading.Thread(target=read, daemon=True).start()

yt = YTMusic()
while True:
    q = lines.get()
    while not lines.empty():
        if q is None: break
        q = lines.get()
    if q is None: break
    songs, seen = [], set()
    try:
        # Finish a half-typed word the way YouTube Music does ("naamch" -> "naamcheen").
        guesses = yt.get_search_suggestions(q)
        full = next((g for g in guesses if isinstance(g, str) and g.casefold().startswith(q.casefold())), q)
        for s in yt.search(full, filter='songs', limit=10):
            artists = [x['name'] for x in s.get('artists') or []]
            key = (s['title'].casefold(), tuple(artists[:1]))
            if not s.get('videoId') or not artists or key in seen: continue
            seen.add(key)
            songs.append({'title': s['title'], 'artist': ', '.join(artists), 'length': s.get('duration') or '',
                          'pick': json.dumps({'title': s['title'], 'artists': [{'name': artists[0]}], 'length': s.get('duration'), 'videoId': s['videoId']})})
    except Exception: pass                         # no suggestions is fine
    print(json.dumps({'q': q, 'songs': songs[:6]}), flush=True)
