# YT Radio

A macOS menu bar app that takes **YouTube Music's recommendations** and plays them in the **Apple Music app**, using your own Apple Music subscription (including Lossless, if you have it turned on).

Pick a song, and YouTube Music decides what comes next. Each recommendation is matched to the Apple Music catalogue and added to Music's own queue.

> Unofficial personal project. Not affiliated with or endorsed by Apple, Google or YouTube. See [Limitations and risks](#limitations-and-risks).

## Features

- **Start a radio** from a song name, a YouTube Music song or playlist link, or the song playing in Music
- **Suggestions while you type**: click one, or use the arrow keys and Return
- **My mix**, built from your YouTube Music home page (needs the optional login)
- **Follows what you do in Music**: pausing pauses the radio, and playing another song makes it the new starting point
- **Always route songs through the radio** (optional): any song you play in Music starts a radio
- **Opens with Apple Music** (optional, on by default; adds a login item)
- **Updates your YouTube Music history** after you have heard half a song, or 4 minutes of a long one (needs the login)
- **Like button**, account display and an alert when your login has expired
- No audio is downloaded and no DRM is touched: Apple Music plays every song

## Requirements

- macOS 14 or later
- The Music app, signed in with an active Apple Music subscription
- Xcode Command Line Tools: `xcode-select --install`
- Python 3.10 or later, for example `brew install python@3.13`

The app looks for the English labels "More" and "Play Next" in Music, so **Music must be in English**.

## Build and install

```sh
git clone https://github.com/Kitteshwar/yt-radio.git
cd yt-radio
./build_app.sh
```

The first run creates `.venv` and installs the Python packages. If your default `python3` is too old, choose another one (delete `.venv` first if it was already created):

```sh
PYTHON=python3.13 ./build_app.sh
```

Then install it:

```sh
./install.sh
```

The app is built for your Mac and uses the Python it was built with. If you remove or upgrade that Python, build again.

### Permissions

1. Click the menu bar icon, enter a song and click **Start**.
2. Turn on **YT Radio** in **System Settings → Privacy & Security → Accessibility**, then click **Start** again.
3. Allow it to control **Music** and **System Events** if macOS asks.

The app is ad-hoc signed, so **macOS treats every rebuild as a new app**. After updating, remove the old YT Radio entry from the Accessibility list with **–** and add it again.

### Recommended Music settings

- **Settings → Playback → Lossless audio**, if you want lossless
- Keep the Music window open. It can be behind other windows, but not minimised.

### Country

Songs are matched against the Indian Apple Music store by default. To use another store, set its two-letter code and restart the app:

```sh
defaults write local.ytradio country US
```

## Logging in to YouTube Music (optional)

Without a login, recommendations are based only on the song you choose. Logging in adds My mix, personalised radios, history, likes and private playlists.

1. Open a Chrome **Incognito window** and log in at <https://music.youtube.com>.
2. Press **Cmd+Option+I**, open **Network**, filter for `browse`, then click **Library** on the page.
3. Right-click the `browse` request and choose **Copy → Copy as cURL**.
4. In YT Radio click **Log in again…**, then **Save login**. (In a terminal: `./ytauth.sh browser`.)
5. Close the Incognito window **without logging out**.

**The copied text gives access to your Google account. Never paste it into a chat, an issue or a file.** YT Radio keeps only the headers it needs, stores them in the macOS Keychain and clears the clipboard. A clipboard manager may still have a copy.

To remove it, use **Log out** in the app or `./ytauth.sh browser-logout`, then end the session in your [Google account's device list](https://myaccount.google.com/device-activity).

### Google OAuth (optional fallback)

You don't need this. It is only tried when the browser login is missing or fails, and it covers likes, liked songs and private playlists. YouTube Music does not accept OAuth for the home page or history.

1. Create a project in [Google Cloud](https://console.cloud.google.com) and enable **YouTube Data API v3**.
2. Set up the consent screen as **External** and publish it. In Testing mode the login expires after 7 days.
3. Create an OAuth client of type **TVs and Limited Input devices**.
4. Run `./ytauth.sh login` and enter the client ID and secret.

Check it with `./ytauth.sh check`. `./ytauth.sh logout` revokes and deletes it.

## Command line

After the first build you can run the radio without the app. Your terminal then needs the Accessibility permission, and the helper has to be compiled once:

```sh
swiftc -O app/musicctl.swift -o musicctl
./radio.sh "Back In Black AC/DC"
./radio.sh "https://music.youtube.com/playlist?list=..."
./radio.sh --current                    # from the song playing in Music
./radio.sh --likes                      # My mix
./radio.sh --dry-run "Bones"            # only show the matches
./radio.sh --country US "Bones"
```

## How it works

1. [`ytmusicapi`](https://github.com/sigma67/ytmusicapi) gets the radio queue from YouTube Music.
2. Each song is matched by title, artist, length and version (live, remix and so on) using Apple's public iTunes Search API. If the search misses it, the artist's own catalogue is checked.
3. A small Swift helper opens the song's page in Music and picks **Play Next** through the macOS Accessibility API. Music only loads the page when it comes to the front, so it does that for a fraction of a second.
4. The app follows playback and queues the next song. It waits while you are using the Music window, because queuing changes the page.

| File | Purpose |
|---|---|
| `app/main.swift` | Menu bar app and window |
| `app/musicctl.swift` | Queues a song in Music |
| `radio.py` | Recommendations, matching and the playback loop |
| `suggest.py` | Song suggestions while typing |
| `ytauth.py` | Login, history and likes |
| `row.applescript`, `dblclick.js` | Backup way to start a song |
| `build_app.sh` | Builds `dist/YT Radio.app` |
| `tests/simulate.py` | Runs the playback loop against a simulated Music app |

Run the simulation with `.venv/bin/python tests/simulate.py`. It prints what happened in each situation for you to read; it needs no account and does not touch Music.

## Troubleshooting

| Problem | Try |
|---|---|
| Nothing starts, or it keeps asking for Accessibility | Remove YT Radio from the Accessibility list and add it again |
| Music comes to the front for several seconds | Make sure its window is open and not minimised |
| Songs are skipped | They have no close match in your store; check the country setting |
| "Search failed: 429" | Apple is limiting searches; wait a minute |
| "You've been logged out of YouTube Music" | Repeat the login steps |
| History is not updated | Check that you are logged in and heard at least half the song |

## Limitations and risks

- `ytmusicapi` uses YouTube Music's private API. This is probably against YouTube's terms, and logging in means an unofficial tool acts on your account. Consider a separate Google account.
- Songs outside your library can't be played by script, so the app operates Music's interface. A Music update can break it.
- Queuing needs an unlocked screen, and there is a brief flicker for each song.
- With **Always route** on, albums turn into a radio after the first song.

## Uninstall

Turn off **Open with Apple Music**, log out in the app, quit it and delete it from `/Applications`. Then remove it from the Accessibility list and run `defaults delete local.ytradio`.

## License

[MIT](LICENSE)
