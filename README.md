# zeraphim.tech

Shows what the Town and Town2 chats are working on, and how far Vesper is.

- `index.html` is the progress page and `films.html` the finished films. They share `site.css` and `site.js`. GitHub Pages serves them from `main`.
- `publisher/publish.py` runs on each PC. It reads the local progress page and puts the steps and frame counts on the branch `status-town` or `status-town2`. The site reads those branches, so progress updates don't rebuild it.
- `publisher/vesper.py` does the same for Vesper on the branch `status-vesper`: only a percentage and the stages, read from one file.
- `publisher/film.py` puts the title, description and one picture of finished films on the branch `films-town` or `films-town2`, for `films.html`. No video is sent.

Everything is encrypted on the PC before it is uploaded: titles, descriptions, pictures, steps, frame counts, newest frame and the narrator's voice.
The page asks for the owner's username and password once and then stays logged in on that device. Logging in only works on https.
Never commit `key.json`.
