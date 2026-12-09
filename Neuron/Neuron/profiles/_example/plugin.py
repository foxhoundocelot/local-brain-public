# Example Neuron plug-in. Rename the folder (drop the _) and edit. Every function is optional.
# A plug-in that throws is logged and skipped; it can never take Neuron down.

def setup(neuron):
    """runs once when the profile loads. neuron.log(text), neuron.profile (the profile.json dict), neuron.run([cmd, args...])"""
    neuron.log('example plug-in ready')

def status():
    """extra fields shown on this node's card in Neuron and in Local-Brain (keep it small)"""
    return {'example': 'hello'}

def say_hi(args):
    """an action: a button in Neuron's window. Local-Brain may call it too if it is listed in hub_actions."""
    return 'hi from the plug-in'

ACTIONS = {'say_hi': say_hi}

# Reserved for later (not called in v1): before_work(role), after_work(role) - e.g. pause Magma encoding on the Z440.
