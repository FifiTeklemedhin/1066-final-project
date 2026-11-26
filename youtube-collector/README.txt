YouTube Collector
=================
1. Unzip this folder anywhere.
2. You need two things on your computer, once:
     - Python 3.10 or newer (https://www.python.org/downloads/). The launcher checks, and tells you if not.
     - Node.js (https://nodejs.org, the LTS installer). YouTube now needs a JavaScript runtime; the app
       warns you at the top of its page if it can't find one.
   Everything else (the downloader, and ffmpeg for joining video and audio) is installed for you from
   requirements.txt the first time you start it. No Homebrew needed.
3. Mac: double-click start.command   (if macOS blocks it: right-click > Open > Open;
   if it says "no appropriate access privileges", run  chmod +x start.command  once)
   Windows: double-click start.bat
4. A page opens in your browser. Paste YouTube links or type search keywords, press Start collecting.

Where things are saved (every video gets its own folder, named by when it was posted, in UTC):
  downloads/<channel handle>/<posted date and time>/video.mp4
                                                    details.json    everything YouTube gave us
                                                    captions.en.vtt and transcript.txt (clean text)
                                                    comments.csv    (when you collect comments)
  metadata.csv   one row per video (open in Excel / Sheets); the "folder" column says where it is
  comments.csv   every comment from every video together

Links that work: a video, a Short, a channel (https://www.youtube.com/@name), a channel's Shorts or
Streams tab, a playlist, or a youtu.be short link. You can also search by keyword.

Notes:
  * Comments need no login. "Top" gives the most popular comments first; replies are optional.
    YouTube only gives approximate comment times ("3 days ago"), so those times are estimates.
  * Videos longer than the limit you set (default 60 minutes) are skipped; livestreams are skipped.
  * Safety: it only listens on your own computer, only accepts youtube.com links, and runs
    no logins of its own. Close the terminal window to stop it.
  * Please check your school's and YouTube's rules on collecting data before large pulls.
  * To code these videos, open Coding Desk and set "Videos folder" in Settings to this
    folder's downloads folder.
