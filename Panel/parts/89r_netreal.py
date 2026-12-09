# ----------------------------------------------------------------------------- real network speed on the Network card (2026-11-17)
# The owner saw "435 MB/s down" on a 1 Gbps link: read_net() used `netstat -e`, which adds up EVERY interface, including the
# PC talking to itself (loopback: panel <-> ComfyUI <-> llama <-> Neuron door) and Tailscale. Now: only real network cards
# (wired + Wi-Fi hardware, connected), straight from Windows (GetIfTable2), so it matches Task Manager. Falls back to the old
# netstat way if this ever fails.
import ctypes

class _IfRow2(ctypes.Structure):
    _fields_ = [('Luid', ctypes.c_uint64), ('Index', ctypes.c_uint32), ('Guid', ctypes.c_ubyte * 16),
                ('Alias', ctypes.c_uint16 * 257), ('Description', ctypes.c_uint16 * 257),
                ('PhysLen', ctypes.c_uint32), ('Phys', ctypes.c_ubyte * 32), ('PermPhys', ctypes.c_ubyte * 32),
                ('Mtu', ctypes.c_uint32), ('Type', ctypes.c_uint32), ('TunnelType', ctypes.c_uint32), ('MediaType', ctypes.c_uint32),
                ('PhysicalMediumType', ctypes.c_uint32), ('AccessType', ctypes.c_uint32), ('DirectionType', ctypes.c_uint32),
                ('Flags', ctypes.c_ubyte), ('OperStatus', ctypes.c_uint32), ('AdminStatus', ctypes.c_uint32),
                ('MediaConnectState', ctypes.c_uint32), ('NetworkGuid', ctypes.c_ubyte * 16), ('ConnectionType', ctypes.c_uint32),
                ('TxSpeed', ctypes.c_uint64), ('RxSpeed', ctypes.c_uint64),
                ('InOctets', ctypes.c_uint64), ('InUcastPkts', ctypes.c_uint64), ('InNUcastPkts', ctypes.c_uint64),
                ('InDiscards', ctypes.c_uint64), ('InErrors', ctypes.c_uint64), ('InUnknownProtos', ctypes.c_uint64),
                ('InUcastOctets', ctypes.c_uint64), ('InMulticastOctets', ctypes.c_uint64), ('InBroadcastOctets', ctypes.c_uint64),
                ('OutOctets', ctypes.c_uint64), ('OutUcastPkts', ctypes.c_uint64), ('OutNUcastPkts', ctypes.c_uint64),
                ('OutDiscards', ctypes.c_uint64), ('OutErrors', ctypes.c_uint64),
                ('OutUcastOctets', ctypes.c_uint64), ('OutMulticastOctets', ctypes.c_uint64), ('OutBroadcastOctets', ctypes.c_uint64),
                ('OutQLen', ctypes.c_uint64)]

NETREAL = {'prev': None, 'off': False, 'links': []}      # links: the cards counted, for the tooltip / checks

def _net_real_counts():
    """(down bytes, up bytes) summed over connected hardware Ethernet / Wi-Fi cards, or None"""
    if ctypes.sizeof(_IfRow2) != 1352: return None        # layout check: MIB_IF_ROW2 is 1352 bytes on 64-bit Windows
    ip = ctypes.WinDLL('iphlpapi')
    tbl = ctypes.c_void_p()
    if ip.GetIfTable2(ctypes.byref(tbl)) != 0: return None
    try:
        n = ctypes.c_uint32.from_address(tbl.value).value
        rows = ctypes.cast(tbl.value + 8, ctypes.POINTER(_IfRow2))           # NumEntries (4) + padding (4), then the rows
        down = up = 0; links = []
        for i in range(n):
            r = rows[i]
            hardware, filt = bool(r.Flags & 1), bool(r.Flags & 2)
            if r.Type not in (6, 71) or not hardware or filt or r.OperStatus != 1: continue   # 6 Ethernet, 71 Wi-Fi; skip loopback/tunnels/filters
            down += r.InOctets; up += r.OutOctets
            links.append({'name': ctypes.wstring_at(ctypes.addressof(r) + _IfRow2.Alias.offset), 'speed_mbps': int(r.RxSpeed // 1000000)})
        NETREAL['links'] = links
        return (down, up) if links else None
    finally:
        ip.FreeMibTable(tbl)


_read_net_before_netreal = read_net
def read_net():
    if not WIN or DEMO or NETREAL['off']: return _read_net_before_netreal()
    try: c = _net_real_counts()
    except Exception as e:
        NETREAL['off'] = True; plog('network card: real-adapter counters failed (%s); back to netstat' % str(e)[:80])
        return _read_net_before_netreal()
    if c is None: return _read_net_before_netreal()
    cur = (c[0], c[1], time.time()); prev, NETREAL['prev'] = NETREAL['prev'], cur
    if not prev or cur[2] <= prev[2]: return None, None
    d, u, dt = cur[0] - prev[0], cur[1] - prev[1], cur[2] - prev[2]
    if d < 0 or u < 0: return None, None                   # a card went away / counters reset
    return d / dt, u / dt
