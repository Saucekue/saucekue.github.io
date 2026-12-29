# zeraphim.tech

Shows what the Town and Town2 chats are working on.

- `index.html` is the whole site. GitHub Pages serves it from `main`.
- `publisher/publish.py` runs on each PC. It reads the local progress page and puts the steps and frame counts on the branch `status-town` or `status-town2`. The site reads those branches, so progress updates don't rebuild it.

The title, steps and frame counts are public. The newest frame and the narrator's voice are encrypted on the PC before they
are uploaded, and the page opens them with the owner's password. Logging in only works on https. Never commit `key.json`.
