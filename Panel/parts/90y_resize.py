# 90y_resize.py - drag-to-resize panel edges + a page list only as wide as its longest page name (Dec 4 2026). All of it is in
# ui\x_resize.js (handles on the dividing lines, CSS variables, widths remembered per window). No routes with logic.
ext_route('GET', '/x/resize.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_resize.js')))
ext_page_script('/x/resize.js')
