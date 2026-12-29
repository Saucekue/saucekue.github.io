# zeraphim.tech

Shows what the Town and Town2 chats are working on.

- `index.html` is the whole site. GitHub Pages serves it from `main`.
- `publisher/publish.py` runs on each PC. It reads the local progress page and puts the steps and frame counts on the branch `status-town` or `status-town2`. The site reads those branches, so progress updates don't rebuild it.

Everything here is public, including the progress. Pictures and file names are not sent.
