import os, sys
WT = os.environ.get('LB_WT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
ns = lbtest.load(); a = ns['nui_allowed']
print('PASS' if not a('GET', '/api/g/browser/frame?since=1', None) and not a('GET', '/api/g/browser', None) and a('GET', '/api/state', None) else 'FAIL', 'A13: hub browser off the Neuron relay, state still on')
ns['CFG']['nui_browser'] = True
print('PASS' if a('GET', '/api/g/browser', None) else 'FAIL', 'A13: nui_browser brings it back')
