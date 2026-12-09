# setup_antigravity_mcp.py - adds Local-Brain's MCP server (Tools\localbrain_mcp.py) to Google Antigravity, so Antigravity's
# agent gets the same Local-Brain tools as Claude Code (queue, assets, cluster status, Glia jobs, test_and_check...).
# Started by Tools\Setup-Antigravity-MCP.bat. Run it again any time; it only touches the "local-brain" entry.
#
# Antigravity reads %USERPROFILE%\.gemini\config\mcp_config.json. It cannot read a file that starts with a UTF-8 BOM
# (its cli.log said so on Nov 30), so this also rewrites the file without one; the other servers (blender...) stay as they are.
#   python setup_antigravity_mcp.py            add / update local-brain
#   python setup_antigravity_mcp.py --remove   take it out again
#   AG_MCP_CONFIG=<path>                       use another file (tests)
import json, os, shutil, sys, time

CFG = os.environ.get('AG_MCP_CONFIG') or os.path.join(os.path.expanduser('~'), '.gemini', 'config', 'mcp_config.json')
PY = r'C:\Program Files\Python311\python.exe'
if not os.path.isfile(PY): PY = sys.executable
SERVER = r'C:\LocalAI\Tools\localbrain_mcp.py'
ENTRY = {'command': PY, 'args': [SERVER], 'env': {'LB_MCP_CLIENT': 'claude'}}   # same tools as Claude Code (Glia submit too)


def main():
    remove = '--remove' in sys.argv
    data = {}
    if os.path.isfile(CFG):
        raw = open(CFG, 'rb').read()
        if raw.strip():
            try: data = json.loads(raw.decode('utf-8-sig'))
            except ValueError as e:
                print('Could not read %s (%s). Nothing changed.' % (CFG, e)); return 1
        bak = CFG + '.bak-' + time.strftime('%Y%m%d-%H%M%S')
        shutil.copy2(CFG, bak)
        print('Backup: ' + bak)
    if not isinstance(data, dict): data = {}
    servers = data.setdefault('mcpServers', {})
    if remove:
        print('Removed local-brain.' if servers.pop('local-brain', None) else 'local-brain was not there.')
    else:
        servers['local-brain'] = ENTRY
        print('Added local-brain: "%s" "%s"' % (PY, SERVER))
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    tmp = CFG + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:     # plain UTF-8, no BOM
        json.dump(data, f, indent=2); f.write('\n')
    os.replace(tmp, CFG)
    print('Servers in %s: %s' % (CFG, ', '.join(servers) or '(none)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
