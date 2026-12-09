# Example plugin: one route, one tab, its own setting.
def setup(api):
    def hello(h, q):
        c = api.cfg(); c['opened'] = c.get('opened', 0) + 1; api.save_cfg()
        return {'hub': api.site('hub.name', 'this PC'), 'opened': c['opened']}
    api.route('GET', '/api/p/example-plugin/hello', hello)
    api.page_script('/p/example-plugin/page.js')
    api.nav_page('example', 'Example')
    api.log('example plugin ready')
