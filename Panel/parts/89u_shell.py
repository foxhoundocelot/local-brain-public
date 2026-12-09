# ----------------------------------------------------------------------------- the new look (H1): a shell around panel.html
# panel.html is not edited. Three scripts restyle the page and move its own elements (same ids, same handlers):
#   ui\h_agents.js   the little agents (SVG mascots drawn in code)
#   ui\h_shell.js    cluster rail, grouped page list (sort by use inside each group), counters, mode switch; loads the two style sheets
#   ui\h_chat.js     the Chat page as: who answers | conversation | side panel (Details / Library / Computer, find, cost estimate)
# Classic look: the link at the bottom of the page list, or http://127.0.0.1:8190/?classic=1  (kept per window).
# No new routes with logic and no new names: the Computer tab uses /api/g/pchelp and /api/g/browser as they are.
ext_route('GET', '/h/agents.js', lambda h, q: ('FILE', J(HERE, 'ui', 'h_agents.js')))
ext_route('GET', '/h/shell.js', lambda h, q: ('FILE', J(HERE, 'ui', 'h_shell.js')))
ext_route('GET', '/h/chat.js', lambda h, q: ('FILE', J(HERE, 'ui', 'h_chat.js')))
ext_route('GET', '/h/shell.css', lambda h, q: ('FILE', J(HERE, 'ui', 'h_shell.css')))
ext_route('GET', '/h/chat.css', lambda h, q: ('FILE', J(HERE, 'ui', 'h_chat.css')))
ext_page_script('/h/agents.js')
ext_page_script('/h/shell.js')
ext_page_script('/h/chat.js')
