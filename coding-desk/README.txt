Coding Desk
===========
Watch a video, pause, type a note, and it is coded into a spreadsheet.

1. Unzip this folder next to your tiktok-collector and/or youtube-collector folders.
   It looks for their "downloads" folders on its own (TikTok first, then YouTube).
   Otherwise open Settings and type the videos folder.
2. Mac: double-click coding.command   (if it says "no appropriate access privileges",
   run  chmod +x coding.command  once; if macOS blocks it: right-click > Open > Open)
   Windows: double-click coding.bat
   Nothing to install beyond Python 3.

Coding:
  N, or just start typing   pause the video and capture the time
  Alt+C                     find or create a code (type: Humor > Dark humor to make a sub-code)
  Enter                     save the note (Shift+Enter = new line, Esc = cancel)
  Alt+1 ... Alt+9           toggle the codes you gave a hotkey
  Space, left/right arrows  play/pause, jump
  Codebook button           build your codes as a tree (colors, hotkeys, levels like Humor > Dark humor),
                            add typed note fields, and video properties (uses music? AI? tone?)
  Settings                  your name, and what an empty box is saved as (0 / FALSE / no / blank, NA ...)

Your work autosaves to coding_data/ (with a backup copy). It always keeps three spreadsheets up to date there:
  videos.csv       one row per video: its metadata, your video properties, memo, progress
  coded_notes.csv  one row per coded moment: timestamp, note and your codes
  codebook.csv     what every column means
Join coded_notes.csv to videos.csv on the video_folder column. In coded_notes.csv a 'codes' column lists
exactly what you picked, and each code has a 1/0 column (a sub-code also marks its parent unless you turn
that off in Settings). The Download button in the app gets any of
them, or all three in one zip. (Settings can also copy each video's info onto every note row if you want
one flat sheet.) Coding Desk reads one videos folder at a time. It runs only on your own computer.
