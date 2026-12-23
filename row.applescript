-- osascript row.applescript where "Title"  -> "x y" of the song on screen
-- osascript row.applescript next  "Title"  -> opens the row's More menu and picks Play Next
on run argv
	set mode to item 1 of argv
	set t to item 2 of argv
	tell application "Music" to activate
	repeat 10 times
		tell application "System Events" to tell process "Music"
			set els to entire contents of window 1
			set theRow to missing value
			repeat with e in els
				try
					if description of e is t and role of e is "AXGroup" and (name of actions of e) contains "AXPress" then
						set theRow to contents of e
						exit repeat
					end if
				end try
			end repeat
			if theRow is not missing value then
				try
					perform action "AXScrollToVisible" of theRow
					delay 0.5
				end try
				if mode is "where" then
					set {x, y} to position of theRow
					set {w, h} to size of theRow
					set {wx, wy} to position of window 1
					set {ww, wh} to size of window 1
					set cy to y + h / 2
					if cy < wy + 60 or cy > wy + wh - 90 then return "OFFSCREEN"
					return ((x + w / 2) as integer as text) & " " & (cy as integer as text)
				end if
				perform action "AXPress" of (first button of theRow whose description is "More")
				delay 1
				set names to {}
				set everything to entire contents of window 1
				try
					set everything to everything & (entire contents of theRow)
				end try
				repeat with e in everything
					try
						if role of e is "AXMenuItem" then
							set n to name of e as text
							set end of names to n
							if n is "Play Next" then
								perform action "AXPress" of e
								return "PICKED Play Next"
							end if
						end if
					end try
				end repeat
				key code 53
				set AppleScript's text item delimiters to ", "
				return "NO Play Next; menu: " & (names as text)
			end if
		end tell
		delay 1
	end repeat
	return "NOTFOUND"
end run
