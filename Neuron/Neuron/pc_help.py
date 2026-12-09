# pc_help.py - "PC help" (Block G2): lets Local-Brain's local AI see and use apps on a PC, the way Claude's computer use does.
# Shipped in the Neuron folder (every Neuron 2.9 has it) and loaded by Local-Brain itself for the hub PC.
#
# The rules live HERE, in code, on the PC being controlled (not in a prompt, not on the hub):
#   * OFF by default. Only a person AT this PC switches it on (Neuron window > PC help, or Local-Brain's PC help tab opened on
#     the hub's own screen). Two modes:
#       watch - "help while I watch" for 5..240 minutes: any task from Local-Brain, risky actions ask on THIS screen first
#       away  - "approved tasks, even when I'm away": standing until switched off; only tasks from the owner's approved list,
#               and risky actions are refused (nobody is there to say yes)
#   * 1.2 (2026-11-19): ACCOUNT APPROVALS. The owner can approve a Local-Brain account once, on the Dell only, for 1 week,
#     1 month, 6 months or 1 year. Tasks from that account then run on any PC with PC help off (or on "approved tasks"),
#     with no one switching it on there. The approval travels inside Local-Brain's signed command (checked against
#     hub_pub.json), so nothing else can fake it. It works like "away": the red bar shows, risky steps are refused (nobody
#     said yes), moving the mouse pauses it for 10 minutes, and Pause/Break blocks approvals on this PC for 1 hour.
#     "Account approvals" can be switched off per PC (settings grants_ok).
#   * A red always-on-top bar says "Local-Brain is controlling this PC - press Pause/Break to stop" whenever it acts.
#     Pause/Break stops it at once. Moving the mouse yourself hands control back (watch: session ends; away: 10 min pause).
#   * Only apps on this PC's list (Blender, Unity, Fusion, VS Code, Notepad by default; add more on the PC help page).
#     Never: password managers, wallets, terminal windows (cmd, PowerShell, Windows Terminal), Registry Editor, Task Manager,
#     web browsers (the hub's own browser tool covers the web), UAC / sign-in prompts (secure desktop). Window titles about
#     banks, payments or passwords are refused.
#   * 1.3 (2026-11-22, audit A30/A31): VS Code, Blender and Fusion have their own terminal / Python console inside them. When
#     nobody is watching (away mode or an account approval), the AI may type or press keys in those apps ONLY while this PC's
#     "terminals while I'm away" permission is on (switched on at this PC for 1 day / 1 week / 1 month). Every line typed into
#     them is then written to help.log. Pause/Break always stops everything: it ends the session, switches that permission
#     off, and blocks account approvals here for an hour.
#   * Never types into password fields. Screenshots are of the app's own window only (not the whole screen), and the red
#     bar is excluded from them.
#   * Every action is logged (logs\help\help.log) with a picture before and after it (logs\help\shots).
# Files are not handled here: reading anywhere / writing only in one work folder is Neuron 2.7's file access (and on the hub,
# Local-Brain's own copy of the same rules).
import os, sys, json, time, re, subprocess, threading, zlib, struct, queue, glob
from collections import deque

VERSION = '1.3'
WIN = os.name == 'nt'
NOWIN = 0x08000000 if WIN else 0
J = os.path.join

DEFAULT_APPS = [{'name': 'Blender', 'exe': 'blender.exe'}, {'name': 'Unity', 'exe': 'unity.exe'}, {'name': 'Unity Hub', 'exe': 'unity hub.exe'},
                {'name': 'Fusion', 'exe': 'fusion360.exe'}, {'name': 'VS Code', 'exe': 'code.exe'}, {'name': 'Notepad', 'exe': 'notepad.exe'}]
# never, even if someone adds them to the list
DENY_EXE = {'consent.exe', 'credentialuibroker.exe', 'logonui.exe', 'lockapp.exe', 'regedit.exe', 'cmd.exe', 'powershell.exe', 'pwsh.exe',
            'powershell_ise.exe', 'windowsterminal.exe', 'wt.exe', 'conhost.exe', 'openconsole.exe', 'taskmgr.exe', 'mmc.exe', 'msiexec.exe',
            'keepass.exe', 'keepassxc.exe', '1password.exe', 'bitwarden.exe', 'lastpass.exe', 'dashlane.exe', 'nordpass.exe', 'enpass.exe',
            'exodus.exe', 'electrum.exe', 'ledger live.exe', 'trezor suite.exe', 'atomic wallet.exe', 'wasabi wallet.exe', 'bitcoin-qt.exe',
            'msedge.exe', 'chrome.exe', 'firefox.exe', 'brave.exe', 'opera.exe', 'vivaldi.exe', 'iexplore.exe', 'arc.exe',
            'mstsc.exe', 'anydesk.exe', 'teamviewer.exe', 'rustdesk.exe', 'secpol.msc', 'gpedit.msc'}
DENY_TITLE = re.compile(r'\b(bank|banking|paypal|venmo|cash ?app|zelle|stripe|coinbase|binance|kraken|crypto|wallet|password|passwort|'
                        r'sign[ -]?in|log[ -]?in|credit card|checkout|user account control|windows security|credential)\b', re.I)
RISKY_WORDS = re.compile(r'\b(send|submit|post|publish|delete|remove|erase|uninstall|install|buy|purchase|pay|checkout|order|format|wipe|'
                         r'discard|overwrite|replace all|don\'?t save|do not save|empty|sign ?out|log ?out|reset|transfer|upload|share|'
                         r'apply changes|factory|restore defaults|revert)\b', re.I)
_KEY_ALIAS = {'control': 'ctrl', 'del': 'delete', 'escape': 'esc', 'return': 'enter', 'lwin': 'win', 'rwin': 'win', 'super': 'win', 'meta': 'win',
              'option': 'alt', 'pgup': 'pageup', 'pgdn': 'pagedown'}
_MOD_ORDER = ('ctrl', 'shift', 'alt')
def norm_keys(keys):
    """audit A49: one spelling per key combo (aliases, modifiers in a fixed order), so f4+alt or shift+ctrl+esc can't skip a check"""
    parts = [_KEY_ALIAS.get(k, k) for k in re.sub(r'\s+', '', str(keys or '').lower()).split('+') if k]
    mods = [m for m in _MOD_ORDER if m in parts]
    rest = [k for k in parts if k not in _MOD_ORDER]
    return '+'.join(mods + rest)
RISKY_KEYS = {norm_keys(k) for k in ('alt+f4', 'delete', 'shift+delete', 'ctrl+w', 'ctrl+q', 'ctrl+shift+delete', 'ctrl+shift+w', 'ctrl+shift+q', 'ctrl+f4')}
def keys_denied(k):
    s = set(k.split('+'))
    return 'win' in s or {'ctrl', 'alt', 'delete'} <= s or {'ctrl', 'shift', 'esc'} <= s
DENY_KEYS = re.compile(r'(^|\+)(win|lwin|rwin|super|meta)(\+|$)|ctrl\+alt\+(del|delete)|ctrl\+shift\+esc', re.I)      # kept for anything that still imports it
# 1.3: apps that have a terminal or a Python console inside them (see the header)
CONSOLE_APPS = {'code.exe': 'VS Code', 'blender.exe': 'Blender', 'fusion360.exe': 'Fusion'}
NEVER_OPEN = re.compile(r'(password|passwd|\.kdbx$|\.pem$|\.key$|\.pfx$|\.p12$|\.jks$|\.keystore$|wallet|[\\/]\.ssh([\\/]|$)|id_rsa|id_ed25519|\.env$|credential|'
                        r'secret|token|neuron\.ini$|hub_pub\.json$|access\.json$|help-session\.json$|help-settings\.json$|panel-config\.json$|[\\/]Keys[\\/]|'
                        r'cookies|login data|web data)', re.I)
BAD_FIELD = re.compile(r'pass(word|code|phrase)?|\bpin\b|card ?number|cvv|cvc|security code|ssn|social security|routing|iban|one.?time|otp|2fa|secret|private key|seed phrase|recovery phrase', re.I)
CHAT_TITLE = re.compile(r'\b(mail|outlook|thunderbird|message|messenger|discord|teams|slack|whatsapp|telegram|signal|chat)\b', re.I)
VK = {'enter': 0x0D, 'return': 0x0D, 'esc': 0x1B, 'escape': 0x1B, 'tab': 0x09, 'backspace': 0x08, 'delete': 0x2E, 'del': 0x2E, 'insert': 0x2D,
      'space': 0x20, 'up': 0x26, 'down': 0x28, 'left': 0x25, 'right': 0x27, 'home': 0x24, 'end': 0x23, 'pageup': 0x21, 'pagedown': 0x22,
      'pgup': 0x21, 'pgdn': 0x22, 'ctrl': 0x11, 'control': 0x11, 'shift': 0x10, 'alt': 0x12, 'menu': 0x5D, 'apps': 0x5D,
      **{'f%d' % i: 0x6F + i for i in range(1, 13)}, **{'num%d' % i: 0x60 + i for i in range(10)}}
EXT_KEYS = {0x2E, 0x2D, 0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x5D}
OBSERVE_OPS = ('windows', 'tree', 'find', 'shot')
ACT_OPS = ('focus', 'click', 'type', 'key', 'scroll', 'open', 'wait')
ALL_OPS = ('status',) + OBSERVE_OPS + ACT_OPS


def png_bytes(w, h, rgb):
    """RGB bytes (w*h*3, top row first) -> a PNG file (standard library only)"""
    raw = bytearray()
    row = w * 3
    for y in range(h):
        raw.append(0); raw += rgb[y * row:(y + 1) * row]
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + chunk(b'IEND', b'')


# ----------------------------------------------------------------------------- the PowerShell side: Windows UI Automation
# One PowerShell process stays open while a session runs (no start-up cost per step). It reads one JSON request per line
# and answers one JSON line. Ops: tree (the controls of one window), invoke (press a control by its runtime id),
# focused (the control that has the keyboard), at (the control under a point).
UIA_PS = r'''
$ErrorActionPreference = 'Stop'
try { [Console]::InputEncoding = [Text.UTF8Encoding]::new($false); [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) } catch { }
Add-Type -Namespace LB -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr v);'
try { [void][LB.Dpi]::SetProcessDpiAwarenessContext([IntPtr]::new(-4)) } catch { }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase
$A = [System.Windows.Automation.AutomationElement]
$P = @{ inv = $A::IsInvokePatternAvailableProperty; val = $A::IsValuePatternAvailableProperty; tog = $A::IsTogglePatternAvailableProperty;
        exp = $A::IsExpandCollapsePatternAvailableProperty; sel = $A::IsSelectionItemPatternAvailableProperty }
function Short($s, $n) { if ($null -eq $s) { return '' }; $s = [string]$s; if ($s.Length -gt $n) { return $s.Substring(0, $n) + '...' }; return $s }
function Info($e) {
  $c = $e.Current; $r = $c.BoundingRectangle
  $pats = @(); foreach ($k in $P.Keys) { try { if ($e.GetCurrentPropertyValue($P[$k])) { $pats += $k } } catch { } }
  $v = ''
  if ($pats -contains 'val' -and -not $c.IsPassword) { try { $v = Short ($e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value) 80 } catch { } }
  if ($r.IsEmpty) { $rect = @(0, 0, 0, 0) } else { $rect = @([int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height) }
  return [ordered]@{ name = (Short $c.Name 120); type = ($c.ControlType.ProgrammaticName -replace '^ControlType\.', ''); aid = (Short $c.AutomationId 60);
    en = [bool]$c.IsEnabled; pw = [bool]$c.IsPassword; rect = $rect; rid = (($e.GetRuntimeId()) -join '.'); pat = $pats; val = $v; cls = (Short $c.ClassName 40) }
}
function Tree($hwnd, $max) {
  $root = $A::FromHandle([IntPtr]::new($hwnd)); $w = [System.Windows.Automation.TreeWalker]::ControlViewWalker
  $out = New-Object System.Collections.ArrayList; $q = New-Object System.Collections.Queue; $q.Enqueue(@($root, 0)); $seen = 0
  while ($q.Count -gt 0 -and $out.Count -lt $max -and $seen -lt ($max * 6)) {
    $it = $q.Dequeue(); $e = $it[0]; $d = $it[1]; $seen++
    try { if ($e.Current.IsOffscreen -and $d -gt 0) { continue } } catch { continue }
    if ($d -gt 0) { try { $i = Info $e; $i.depth = $d; [void]$out.Add($i) } catch { } }
    if ($d -lt 25) { try { $ch = $w.GetFirstChild($e); while ($null -ne $ch) { $q.Enqueue(@($ch, ($d + 1))); $ch = $w.GetNextSibling($ch) } } catch { } }
  }
  return $out
}
function FindRid($hwnd, $rid) {
  $root = $A::FromHandle([IntPtr]::new($hwnd))
  $ids = [int[]]($rid -split '\.' | ForEach-Object { [int]$_ })
  $cond = New-Object System.Windows.Automation.PropertyCondition($A::RuntimeIdProperty, $ids)
  return $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond)
}
while ($true) {
  $line = [Console]::In.ReadLine(); if ($null -eq $line) { break }
  $res = $null
  try {
    $req = $line | ConvertFrom-Json
    switch ($req.op) {
      'ping'    { $res = @{ ok = $true; ps = $PSVersionTable.PSVersion.ToString() } }
      'tree'    { $t = Tree ([long]$req.hwnd) ([int]$req.max); $res = @{ ok = $true; items = @($t) } }
      'focused' { $e = $A::FocusedElement; $res = @{ ok = $true; el = (Info $e) } }
      'focusedval' {
        $e = $A::FocusedElement; $v = $null
        if (-not $e.Current.IsPassword) {
          try { $v = $e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value } catch { }
          if ($null -eq $v) { try { $v = $e.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern).DocumentRange.GetText(20000) } catch { } }
        }
        $res = @{ ok = ($null -ne $v); value = (Short $v 20000) }
      }
      'at'      { $e = $A::FromPoint((New-Object System.Windows.Point ([double]$req.x), ([double]$req.y))); $res = @{ ok = $true; el = (Info $e) } }
      'invoke'  {
        $e = FindRid ([long]$req.hwnd) ([string]$req.rid)
        if ($null -eq $e) { $res = @{ ok = $false; error = 'that control is gone (read the window again)' } }
        else {
          $how = ''
          if ($e.GetCurrentPropertyValue($P.inv)) { $e.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); $how = 'invoke' }
          elseif ($e.GetCurrentPropertyValue($P.tog)) { $e.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle(); $how = 'toggle' }
          elseif ($e.GetCurrentPropertyValue($P.sel)) { $e.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select(); $how = 'select' }
          elseif ($e.GetCurrentPropertyValue($P.exp)) { $x = $e.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
            if ($x.Current.ExpandCollapseState -eq 'Collapsed') { $x.Expand() } else { $x.Collapse() }; $how = 'expand' }
          $res = @{ ok = ($how -ne ''); how = $how; el = (Info $e) }
        }
      }
      default   { $res = @{ ok = $false; error = 'unknown op' } }
    }
  } catch { $res = @{ ok = $false; error = ($_.Exception.Message -replace '\s+', ' ') } }
  [Console]::Out.WriteLine((ConvertTo-Json -InputObject $res -Compress -Depth 6)); [Console]::Out.Flush()
}
'''

# the red bar: its own small window (click-through, never takes the keyboard, left out of screenshots). It watches the
# Pause/Break key and writes the stop file when it is pressed; it closes when the ".on" file goes away or its parent dies.
BAR_PS = r'''
param([string]$Stop, [int]$ParentPid)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -ReferencedAssemblies System.Windows.Forms, System.Drawing -TypeDefinition @"
using System; using System.IO; using System.Drawing; using System.Windows.Forms; using System.Runtime.InteropServices;
public class LBHelpBar : Form {
  [DllImport("user32.dll")] static extern short GetAsyncKeyState(int k);
  [DllImport("user32.dll")] static extern bool SetWindowDisplayAffinity(IntPtr h, uint a);
  [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr v);
  string stop; int parent; Label lab; Timer t; int n;
  protected override bool ShowWithoutActivation { get { return true; } }
  protected override CreateParams CreateParams { get { CreateParams p = base.CreateParams; p.ExStyle |= 0x08000000 | 0x80 | 0x08 | 0x20 | 0x80000; return p; } }
  public LBHelpBar(string stop, int parent) {
    this.stop = stop; this.parent = parent;
    FormBorderStyle = FormBorderStyle.None; BackColor = Color.FromArgb(190, 18, 18); TopMost = true; ShowInTaskbar = false;
    StartPosition = FormStartPosition.Manual; Opacity = 0.93;
    Rectangle s = Screen.PrimaryScreen.Bounds; Width = Math.Min(640, s.Width); Height = 26; Left = s.Left + (s.Width - Width) / 2; Top = s.Top;
    lab = new Label(); lab.Dock = DockStyle.Fill; lab.ForeColor = Color.White; lab.Font = new Font("Segoe UI", 9.5f, FontStyle.Bold);
    lab.TextAlign = ContentAlignment.MiddleCenter; Controls.Add(lab); Msg();
    t = new Timer(); t.Interval = 100; t.Tick += Tick; t.Start();
  }
  protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); try { SetWindowDisplayAffinity(Handle, 0x11); } catch { } }
  void Msg() {
    string m = ""; try { if (File.Exists(stop + ".msg")) m = File.ReadAllText(stop + ".msg"); } catch { }
    lab.Text = "Local-Brain is controlling this PC  -  press Pause/Break to stop" + (m.Length > 0 ? "   |   " + m : "");
  }
  void Tick(object s, EventArgs e) {
    if ((GetAsyncKeyState(0x13) & 0x8000) != 0) { try { File.WriteAllText(stop, "Pause/Break pressed"); } catch { } Close(); return; }
    if (++n % 5 == 0) {
      if (!File.Exists(stop + ".on")) { Close(); return; }
      try { System.Diagnostics.Process.GetProcessById(parent); } catch { Close(); return; }
      Msg(); TopMost = true;
    }
  }
}
"@
[System.Windows.Forms.Application]::Run((New-Object LBHelpBar $Stop, $ParentPid))
'''


class Desktop:
    """the Windows side: windows, pictures, mouse and keyboard (ctypes; nothing to install)"""
    def __init__(self):
        import ctypes
        from ctypes import wintypes as W
        self.c, self.W = ctypes, W
        u = self.u = ctypes.WinDLL('user32', use_last_error=True); g = self.g = ctypes.WinDLL('gdi32'); k = self.k = ctypes.WinDLL('kernel32')
        try: self.dwm = ctypes.WinDLL('dwmapi')
        except OSError: self.dwm = None
        try: u.SetProcessDpiAwarenessContext.restype = W.BOOL; u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # physical pixels everywhere
        except Exception:
            try: ctypes.WinDLL('shcore').SetProcessDpiAwareness(2)
            except Exception: pass
        H, HDC, HBM, HGO = W.HWND, W.HDC, W.HBITMAP, W.HGDIOBJ
        sig = {
            (u, 'GetForegroundWindow'): (H, []), (u, 'GetWindowTextLengthW'): (ctypes.c_int, [H]), (u, 'GetWindowTextW'): (ctypes.c_int, [H, W.LPWSTR, ctypes.c_int]),
            (u, 'GetWindowThreadProcessId'): (W.DWORD, [H, ctypes.POINTER(W.DWORD)]), (u, 'GetWindowRect'): (W.BOOL, [H, ctypes.POINTER(W.RECT)]),
            (u, 'IsWindowVisible'): (W.BOOL, [H]), (u, 'IsIconic'): (W.BOOL, [H]), (u, 'IsWindow'): (W.BOOL, [H]), (u, 'GetWindow'): (H, [H, W.UINT]),
            (u, 'GetWindowLongW'): (W.LONG, [H, ctypes.c_int]), (u, 'ShowWindow'): (W.BOOL, [H, ctypes.c_int]), (u, 'SetForegroundWindow'): (W.BOOL, [H]),
            (u, 'BringWindowToTop'): (W.BOOL, [H]), (u, 'GetDC'): (HDC, [H]), (u, 'ReleaseDC'): (ctypes.c_int, [H, HDC]),
            (u, 'GetSystemMetrics'): (ctypes.c_int, [ctypes.c_int]), (u, 'SetCursorPos'): (W.BOOL, [ctypes.c_int, ctypes.c_int]),
            (u, 'GetCursorPos'): (W.BOOL, [ctypes.POINTER(W.POINT)]), (u, 'SendInput'): (W.UINT, [W.UINT, ctypes.c_void_p, ctypes.c_int]),
            (u, 'VkKeyScanW'): (ctypes.c_short, [W.WCHAR]), (u, 'MapVirtualKeyW'): (W.UINT, [W.UINT, W.UINT]),
            (u, 'OpenInputDesktop'): (W.HANDLE, [W.DWORD, W.BOOL, W.DWORD]), (u, 'CloseDesktop'): (W.BOOL, [W.HANDLE]),
            (u, 'GetUserObjectInformationW'): (W.BOOL, [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD)]),
            (u, 'MessageBoxTimeoutW'): (ctypes.c_int, [H, W.LPCWSTR, W.LPCWSTR, W.UINT, W.WORD, W.DWORD]),
            (u, 'GetAsyncKeyState'): (ctypes.c_short, [ctypes.c_int]),
            (g, 'CreateCompatibleDC'): (HDC, [HDC]), (g, 'CreateCompatibleBitmap'): (HBM, [HDC, ctypes.c_int, ctypes.c_int]),
            (g, 'SelectObject'): (HGO, [HDC, HGO]), (g, 'SetStretchBltMode'): (ctypes.c_int, [HDC, ctypes.c_int]),
            (g, 'StretchBlt'): (W.BOOL, [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.DWORD]),
            (g, 'GetDIBits'): (ctypes.c_int, [HDC, HBM, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]),
            (g, 'DeleteObject'): (W.BOOL, [HGO]), (g, 'DeleteDC'): (W.BOOL, [HDC]),
            (k, 'OpenProcess'): (W.HANDLE, [W.DWORD, W.BOOL, W.DWORD]), (k, 'CloseHandle'): (W.BOOL, [W.HANDLE]),
            (k, 'QueryFullProcessImageNameW'): (W.BOOL, [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]),
        }
        for (lib, name), (rt, at) in sig.items():
            try:
                f = getattr(lib, name); f.restype = rt; f.argtypes = at
            except AttributeError: pass
        if self.dwm:
            self.dwm.DwmGetWindowAttribute.restype = ctypes.c_long
            self.dwm.DwmGetWindowAttribute.argtypes = [H, W.DWORD, ctypes.c_void_p, W.DWORD]
        class KI(ctypes.Structure): _fields_ = [('wVk', W.WORD), ('wScan', W.WORD), ('dwFlags', W.DWORD), ('time', W.DWORD), ('dwExtraInfo', ctypes.c_size_t)]
        class MI(ctypes.Structure): _fields_ = [('dx', W.LONG), ('dy', W.LONG), ('mouseData', W.DWORD), ('dwFlags', W.DWORD), ('time', W.DWORD), ('dwExtraInfo', ctypes.c_size_t)]
        class HI(ctypes.Structure): _fields_ = [('uMsg', W.DWORD), ('wParamL', W.WORD), ('wParamH', W.WORD)]
        class U(ctypes.Union): _fields_ = [('mi', MI), ('ki', KI), ('hi', HI)]
        class INPUT(ctypes.Structure): _fields_ = [('type', W.DWORD), ('u', U)]
        self.KI, self.MI, self.INPUT = KI, MI, INPUT
        self.ENUM = ctypes.WINFUNCTYPE(W.BOOL, H, W.LPARAM)
        u.EnumWindows.argtypes = [self.ENUM, W.LPARAM]; u.EnumWindows.restype = W.BOOL

    # ---- windows
    def title(self, h):
        n = self.u.GetWindowTextLengthW(h)
        b = self.c.create_unicode_buffer(max(1, n + 1)); self.u.GetWindowTextW(h, b, n + 1); return b.value
    def exe(self, h):
        pid = self.W.DWORD(0); self.u.GetWindowThreadProcessId(h, self.c.byref(pid))
        hp = self.k.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not hp: return '', '', pid.value
        try:
            b = self.c.create_unicode_buffer(1024); n = self.W.DWORD(1024)
            if self.k.QueryFullProcessImageNameW(hp, 0, b, self.c.byref(n)): return os.path.basename(b.value).lower(), b.value, pid.value
            return '', '', pid.value
        finally: self.k.CloseHandle(hp)
    def rect(self, h):
        r = self.W.RECT()
        if self.dwm and self.dwm.DwmGetWindowAttribute(h, 9, self.c.byref(r), self.c.sizeof(r)) == 0 and r.right > r.left: pass   # the visible frame (no shadow)
        else: self.u.GetWindowRect(h, self.c.byref(r))
        vx, vy = self.u.GetSystemMetrics(76), self.u.GetSystemMetrics(77); vw, vh = self.u.GetSystemMetrics(78), self.u.GetSystemMetrics(79)
        x0, y0 = max(r.left, vx), max(r.top, vy); x1, y1 = min(r.right, vx + vw), min(r.bottom, vy + vh)
        return [x0, y0, max(0, x1 - x0), max(0, y1 - y0)]
    def cloaked(self, h):
        if not self.dwm: return False
        v = self.W.DWORD(0)
        return self.dwm.DwmGetWindowAttribute(h, 14, self.c.byref(v), 4) == 0 and v.value != 0
    def foreground(self):
        h = self.u.GetForegroundWindow()
        if not h: return None
        exe, path, pid = self.exe(h)
        return {'hwnd': int(h), 'title': self.title(h), 'exe': exe, 'path': path, 'pid': pid, 'rect': self.rect(h)}
    def windows(self):
        out = []
        def cb(h, _):
            try:
                if self.u.IsWindowVisible(h) and not self.u.GetWindow(h, 4) and not (self.u.GetWindowLongW(h, -20) & 0x80) and not self.cloaked(h):
                    t = self.title(h)
                    if t:
                        exe, path, pid = self.exe(h)
                        out.append({'hwnd': int(h), 'title': t, 'exe': exe, 'path': path, 'min': bool(self.u.IsIconic(h))})
            except Exception: pass
            return True
        self.u.EnumWindows(self.ENUM(cb), 0)
        return out
    def focus(self, hwnd):
        h = self.W.HWND(hwnd)
        if not self.u.IsWindow(h): raise RuntimeError('that window is gone')
        if self.u.IsIconic(h): self.u.ShowWindow(h, 9)
        self._keys([(0x12, False), (0x12, True)])                   # a tap of Alt lets this process bring a window forward
        self.u.BringWindowToTop(h); self.u.SetForegroundWindow(h); time.sleep(0.25)
        return int(self.u.GetForegroundWindow() or 0) == int(hwnd)
    def secure_desktop(self):
        """True when the input desktop is not the normal one (UAC prompt, lock screen, Ctrl+Alt+Del)"""
        d = self.u.OpenInputDesktop(0, False, 0x0001)
        if not d: return True
        try:
            b = self.c.create_unicode_buffer(64); n = self.W.DWORD(0)
            self.u.GetUserObjectInformationW(d, 2, b, self.c.sizeof(b), self.c.byref(n))
            return b.value.lower() != 'default'
        finally: self.u.CloseDesktop(d)

    # ---- pictures
    def capture(self, rect, max_w=1280):
        x, y, w, h = [int(v) for v in rect]
        if w < 8 or h < 8: raise RuntimeError('the window has no visible area (minimised or off screen)')
        s = min(1.0, float(max_w) / w); ow, oh = max(1, int(w * s)), max(1, int(h * s))
        u, g, c = self.u, self.g, self.c
        sdc = u.GetDC(None); mdc = g.CreateCompatibleDC(sdc); bm = g.CreateCompatibleBitmap(sdc, ow, oh); old = g.SelectObject(mdc, bm)
        try:
            g.SetStretchBltMode(mdc, 4)                             # HALFTONE: a clean scale-down
            if not g.StretchBlt(mdc, 0, 0, ow, oh, sdc, x, y, w, h, 0x00CC0020 | 0x40000000): raise RuntimeError('screen capture failed')
            class BIH(c.Structure): _fields_ = [('biSize', c.c_uint32), ('biWidth', c.c_int32), ('biHeight', c.c_int32), ('biPlanes', c.c_uint16), ('biBitCount', c.c_uint16),
                                                 ('biCompression', c.c_uint32), ('biSizeImage', c.c_uint32), ('biXPelsPerMeter', c.c_int32), ('biYPelsPerMeter', c.c_int32),
                                                 ('biClrUsed', c.c_uint32), ('biClrImportant', c.c_uint32)]
            bi = BIH(); bi.biSize = c.sizeof(BIH); bi.biWidth = ow; bi.biHeight = -oh; bi.biPlanes = 1; bi.biBitCount = 32
            buf = c.create_string_buffer(ow * oh * 4)
            g.SelectObject(mdc, old); old = None
            if g.GetDIBits(mdc, bm, 0, oh, buf, c.byref(bi), 0) != oh: raise RuntimeError('screen capture failed (GetDIBits)')
        finally:
            if old: g.SelectObject(mdc, old)
            g.DeleteObject(bm); g.DeleteDC(mdc); u.ReleaseDC(None, sdc)
        bgra = buf.raw; rgb = bytearray(ow * oh * 3)
        rgb[0::3] = bgra[2::4]; rgb[1::3] = bgra[1::4]; rgb[2::3] = bgra[0::4]
        return png_bytes(ow, oh, rgb), ow, oh, s

    # ---- mouse and keyboard
    def cursor(self):
        p = self.W.POINT(); self.u.GetCursorPos(self.c.byref(p)); return p.x, p.y
    def _send(self, items):
        arr = (self.INPUT * len(items))(*items)
        n = self.u.SendInput(len(items), self.c.cast(arr, self.c.c_void_p), self.c.sizeof(self.INPUT))
        if n != len(items): raise RuntimeError('Windows refused the input (a window running as admin cannot be controlled from a normal-user app)')
    def _mouse(self, flags, data=0):
        i = self.INPUT(); i.type = 0; i.u.mi = self.MI(0, 0, data & 0xffffffff, flags, 0, 0); return i
    def click(self, x, y, button='left', double=False):
        self.u.SetCursorPos(int(x), int(y)); time.sleep(0.05)
        dn, up = {'left': (0x2, 0x4), 'right': (0x8, 0x10), 'middle': (0x20, 0x40)}.get(button, (0x2, 0x4))
        for _ in range(2 if double else 1): self._send([self._mouse(dn), self._mouse(up)]); time.sleep(0.06)
    def scroll(self, x, y, clicks):
        self.u.SetCursorPos(int(x), int(y)); time.sleep(0.03)
        self._send([self._mouse(0x0800, int(-clicks * 120))])
    def _key(self, vk, up):
        i = self.INPUT(); i.type = 1
        i.u.ki = self.KI(vk, self.u.MapVirtualKeyW(vk, 0) & 0xff, (0x2 if up else 0) | (0x1 if vk in EXT_KEYS else 0), 0, 0); return i
    def _keys(self, seq): self._send([self._key(vk, up) for vk, up in seq])
    def combo(self, vks):
        self._keys([(v, False) for v in vks] + [(v, True) for v in reversed(vks)])
    def text(self, s, gap=0.012):
        """types text one character at a time. Big batches make some apps (Windows 11 Notepad) repeat and drop characters."""
        s = s.replace('\r\n', '\n').replace('\r', '\n')
        for ch in s:
            if ch == '\n': self._send([self._key(0x0D, False), self._key(0x0D, True)]); time.sleep(gap * 3); continue
            if ch == '\t': self._send([self._key(0x09, False), self._key(0x09, True)]); time.sleep(gap); continue
            b = ch.encode('utf-16-le'); units = [int.from_bytes(b[k:k + 2], 'little') for k in range(0, len(b), 2)]
            items = []
            for up in (False, True):
                for cu in units:
                    i = self.INPUT(); i.type = 1; i.u.ki = self.KI(0, cu, 0x4 | (0x2 if up else 0), 0, 0); items.append(i)
            self._send(items); time.sleep(gap)
    def vk_of(self, name):
        n = name.strip().lower()
        if n in VK: return VK[n]
        if len(n) == 1:
            if 'a' <= n <= 'z' or '0' <= n <= '9': return ord(n.upper())
            v = self.u.VkKeyScanW(n)
            if v != -1: return v & 0xff
        raise RuntimeError('unknown key "%s"' % name)
    def key_down(self, vk): return bool(self.u.GetAsyncKeyState(vk) & 0x8000)
    def ask(self, title, text, secs=60):
        """a Yes/No box on this PC's screen (on top, No is the default). True only for Yes."""
        r = self.u.MessageBoxTimeoutW(None, text, title, 0x4 | 0x30 | 0x100 | 0x10000 | 0x40000, 0, int(secs * 1000))
        return r == 6


class FakeDesktop:
    """--demo and the self-test on other systems: a pretend window with a few controls"""
    def __init__(self): self.pos = (100, 100); self.fg = {'hwnd': 1, 'title': 'Untitled - Notepad', 'exe': 'notepad.exe', 'path': r'C:\Windows\notepad.exe', 'pid': 1, 'rect': [0, 0, 1280, 720]}
    def foreground(self): return dict(self.fg)
    def windows(self): return [dict(self.fg, min=False), {'hwnd': 2, 'title': 'Blender', 'exe': 'blender.exe', 'path': 'blender.exe', 'min': False}]
    def focus(self, hwnd): return True
    def secure_desktop(self): return False
    def capture(self, rect, max_w=1280):
        w, h = 320, 180; rgb = bytearray()
        for y in range(h):
            for x in range(w): rgb += bytes(((x * 255) // w, (y * 255) // h, 160))
        return png_bytes(w, h, rgb), w, h, w / 1280.0
    def cursor(self): return self.pos
    def click(self, x, y, button='left', double=False): self.pos = (int(x), int(y))
    def scroll(self, x, y, clicks): self.pos = (int(x), int(y))
    def combo(self, vks): pass
    def text(self, s, gap=0): self.typed = getattr(self, 'typed', '') + s
    def vk_of(self, name):
        n = name.strip().lower()
        if n in VK or len(n) == 1: return VK.get(n, 0x41)
        raise RuntimeError('unknown key "%s"' % name)
    def ask(self, title, text, secs=60): return True
    def key_down(self, vk): return bool(getattr(self, 'pause', False)) and vk == 0x13


class Help:
    def __init__(self, data_dir, log=None, pc='', where='this PC', may_read=None):
        self.dir = data_dir; self.hd = J(data_dir, 'help'); self.shots = J(self.hd, 'shots')
        os.makedirs(self.shots, exist_ok=True)
        self.state_f, self.set_f = J(data_dir, 'help-session.json'), J(data_dir, 'help-settings.json')
        self.stop_f = J(self.hd, 'stop.flag'); self.log_f = J(self.hd, 'help.log')
        self.extlog = log or (lambda m: None); self.pc = pc or os.environ.get('COMPUTERNAME', '') or 'this PC'; self.where = where
        self.lock = threading.RLock(); self.refs = {}; self.ref_hwnd = 0; self.geo = None; self.last_pos = None
        self.lines = deque(maxlen=60); self.last_op = ''; self.last_at = 0.0; self.bar = None; self.ps = None; self.psq = None
        self.busy = False; self.err = ''; self.may_read = may_read          # 1.3: Neuron's / Local-Brain's own file-access rules for "open"
        self.grant_last = 0.0; self.grant_pause = 0.0; self.grant_block = 0.0       # 1.2: account approvals (memory only)
        try: self.desk = Desktop() if WIN else FakeDesktop()
        except Exception as e: self.desk = None; self.err = 'Windows controls could not load: %s' % e
        for f in (self.stop_f, self.stop_f + '.on', self.stop_f + '.msg'):        # a session never survives a restart
            try: os.remove(f)
            except OSError: pass
        s = self._load(self.state_f, {})
        if s.get('mode') == 'watch': self._save(self.state_f, {'mode': 'off', 'ended': 'Neuron / Local-Brain restarted'})
        threading.Thread(target=self._idle_loop, daemon=True).start()
        if WIN and self.desk: threading.Thread(target=self._pause_watch, daemon=True).start()

    # ---- small helpers
    def _load(self, f, d):
        try:
            with open(f, encoding='utf-8') as fh: v = json.load(fh)
            return v if isinstance(v, type(d)) else d
        except (OSError, ValueError): return d
    def _save(self, f, v):
        tmp = f + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh: json.dump(v, fh, indent=1)
        os.replace(tmp, f)
    def log(self, who, op, note=''):
        line = '%s  %-10s %-7s %s' % (time.strftime('%m-%d %H:%M:%S'), str(who)[:10], op, note)
        self.lines.appendleft(line.strip())
        try:
            with open(self.log_f, 'a', encoding='utf-8') as f: f.write(line.rstrip() + '\n')
        except OSError: pass
        self.extlog('PC help: %s %s %s' % (who, op, note[:200]))
    def settings(self):
        s = self._load(self.set_f, {})
        if not isinstance(s.get('apps'), list): s['apps'] = [dict(a) for a in DEFAULT_APPS]
        s.setdefault('keep_shots', True); s.setdefault('ask_secs', 60); s.setdefault('grants_ok', True); s.setdefault('consoles_until', 0)
        return s
    def consoles_on(self):
        """1.3: the "terminals while I'm away" permission, switched on at this PC, still running"""
        try: return float(self.settings().get('consoles_until') or 0) > time.time()
        except (TypeError, ValueError): return False
    def consoles_set(self, on, days=1, who='this PC', why=''):
        s = self.settings()
        s['consoles_until'] = time.time() + max(1, min(31, int(days or 1))) * 86400 if on else 0
        self.save_settings(s)
        self.log(who, 'setting', ('terminals in %s allowed while nobody is watching, for %d day(s)' % (', '.join(CONSOLE_APPS.values()), max(1, min(31, int(days or 1)))))
                 if on else 'terminals while nobody is watching: off%s' % (' (%s)' % why if why else ''))
        return {'message': ('Terminals while you are away: allowed for %d day(s).' % max(1, min(31, int(days or 1)))) if on else 'Terminals while you are away: off.'}
    def save_settings(self, s): self._save(self.set_f, s)
    def session(self): return self._load(self.state_f, {'mode': 'off'})

    # ---- the session (switched on only from this PC)
    def start(self, mode, minutes=15, who='this PC'):
        if mode not in ('watch', 'away'): raise RuntimeError('mode is watch or away')
        if not self.desk: raise RuntimeError(self.err or 'PC help cannot run here')
        minutes = max(5, min(240, int(minutes or 15)))
        s = {'mode': mode, 'started': time.time(), 'by': who, 'until': time.time() + minutes * 60 if mode == 'watch' else 0, 'paused_until': 0}
        with self.lock:
            self._save(self.state_f, s); self.last_pos = None
            for f in (self.stop_f,):
                try: os.remove(f)
                except OSError: pass
        self.log(who, 'start', 'help while I watch, %d min' % minutes if mode == 'watch' else 'approved tasks, even when nobody is here')
        if mode == 'watch': self.bar_on('waiting for Local-Brain')
        return self.status()
    def stop(self, why='switched off', who='this PC'):
        with self.lock:
            was = self.session().get('mode')
            self._save(self.state_f, {'mode': 'off', 'ended': why, 'at': time.time()}); self.bar_off(); self.ps_stop(); self.refs = {}
        if was and was != 'off': self.log(who, 'stop', why)
        return self.status()
    def take_stop(self):
        """1.3 (audit A30): Pause/Break, read in ONE place. It ends any session, switches the terminals permission off AND blocks
        account approvals here for an hour. (Before, whichever check read the flag first did only its own half, so an approved
        account kept working after Pause/Break when a watch/away session was on as well.)"""
        if not os.path.isfile(self.stop_f): return False
        try: why = open(self.stop_f, encoding='utf-8').read().strip() or 'Pause/Break pressed'
        except OSError: why = 'Pause/Break pressed'
        try: os.remove(self.stop_f)
        except OSError: pass
        self.grant_block = time.time() + 3600; self.grant_last = 0.0
        if self.session().get('mode') in ('watch', 'away'): self.stop(why)
        else: self.bar_off(); self.ps_stop(); self.refs = {}
        if self.consoles_on(): self.consoles_set(False, who='PC help', why=why)
        self.log('PC help', 'stop', '%s: stopped; account approvals blocked on this PC for 1 hour' % why)
        return True
    def active(self):
        """the session mode if PC help may act right now, else ''"""
        s = self.session(); m = s.get('mode')
        if m not in ('watch', 'away'): return ''
        if self.take_stop(): return ''
        if m == 'watch' and time.time() > float(s.get('until') or 0): self.stop('the time ran out'); return ''
        return m
    def status(self):
        s = self.session(); m = s.get('mode') or 'off'; st = self.settings()
        return {'version': VERSION, 'pc': self.pc, 'mode': m, 'active': bool(self.active()) if m != 'off' else False,
                'secs_left': max(0, int(float(s.get('until') or 0) - time.time())) if m == 'watch' else None,
                'paused_s': max(0, int(float(s.get('paused_until') or 0) - time.time())), 'ended': s.get('ended', ''), 'busy': self.busy,
                'apps': st['apps'], 'last_op': self.last_op, 'last_s': int(time.time() - self.last_at) if self.last_at else None,
                'ready': bool(self.desk), 'error': self.err, 'log': list(self.lines)[:30], 'win': WIN, 'keep_shots': st.get('keep_shots', True),
                'grants_ok': st.get('grants_ok', True), 'grant_block_s': max(0, int(self.grant_block - time.time())), 'granted_now': bool(self.grant_last and time.time() - self.grant_last < 90),
                'consoles_s': max(0, int(float(st.get('consoles_until') or 0) - time.time())), 'console_apps': list(CONSOLE_APPS.values())}

    # ---- the red bar
    def bar_on(self, msg=''):
        if not WIN: return
        try:
            with open(self.stop_f + '.on', 'w') as f: f.write('1')
            with open(self.stop_f + '.msg', 'w', encoding='utf-8') as f: f.write(msg[:90])
        except OSError: pass
        if self.bar and self.bar.poll() is None: return
        ps1 = J(self.hd, 'help_bar.ps1')
        try:
            with open(ps1, 'w', encoding='utf-8-sig') as f: f.write(BAR_PS)
            self.bar = subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', ps1,
                                         '-Stop', self.stop_f, '-ParentPid', str(os.getpid())], creationflags=NOWIN, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1.2)                                       # the bar compiles its little window first
        except OSError as e: self.log('PC help', 'bar', 'the red bar could not start: %s' % e)
    def bar_msg(self, msg):
        try:
            with open(self.stop_f + '.msg', 'w', encoding='utf-8') as f: f.write(msg[:90])
        except OSError: pass
    def bar_off(self):
        try: os.remove(self.stop_f + '.on')
        except OSError: pass
        b, self.bar = self.bar, None
        if b and b.poll() is None:
            try: b.wait(2)
            except Exception:
                try: b.kill()
                except Exception: pass
    def _idle_loop(self):
        while True:
            time.sleep(5)
            try:
                m = self.active()
                if self.last_at and time.time() - self.last_at > 300 and not self.busy: self.last_pos = None    # a new task later starts fresh
                if m == 'away' and self.bar and self.last_at and time.time() - self.last_at > 90 and not self.busy: self.bar_off(); self.ps_stop()
                g = self.grant_last and time.time() - self.grant_last < 90          # 1.2: an approved account worked here in the last 90 s
                if g: self.take_stop()
                elif not m and (self.bar or self.ps): self.bar_off(); self.ps_stop()
            except Exception: pass
    def _pause_watch(self):
        """1.3 (audit A49b): Pause/Break is also watched from here, not only inside the red bar's own process"""
        while True:
            time.sleep(0.15)
            try:
                if (self.busy or self.bar) and (self.desk.key_down(0x13)) and not os.path.isfile(self.stop_f):
                    with open(self.stop_f, 'w', encoding='utf-8') as f: f.write('Pause/Break pressed')
            except Exception: pass

    # ---- the PowerShell worker
    def ps_call(self, req, timeout=25):
        if not WIN: return self._fake_ps(req)
        with self.lock:
            if not (self.ps and self.ps.poll() is None):
                ps1 = J(self.hd, 'help_uia.ps1')
                with open(ps1, 'w', encoding='utf-8-sig') as f: f.write(UIA_PS)
                self.ps = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ps1], creationflags=NOWIN,
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
                self.psq = queue.Queue()
                def rd(p, q):
                    for line in iter(p.stdout.readline, b''): q.put(line)
                    q.put(None)
                threading.Thread(target=rd, args=(self.ps, self.psq), daemon=True).start()
                timeout = max(timeout, 40)                          # the first call loads UI Automation
            try:
                self.ps.stdin.write((json.dumps(req) + '\n').encode('utf-8')); self.ps.stdin.flush()
                line = self.psq.get(timeout=timeout)
            except queue.Empty:
                self.ps_stop(); raise RuntimeError('the window did not answer in %d s (the app may be busy or frozen)' % timeout)
            except OSError as e:
                self.ps_stop(); raise RuntimeError('UI Automation helper stopped: %s' % e)
            if line is None: self.ps_stop(); raise RuntimeError('UI Automation helper stopped')
        try: r = json.loads(line.decode('utf-8', 'replace'))
        except ValueError: raise RuntimeError('odd answer from UI Automation: %s' % line[:200])
        if not isinstance(r, dict): raise RuntimeError('odd answer from UI Automation')
        return r
    def ps_stop(self):
        p, self.ps = self.ps, None
        if p and p.poll() is None:
            try: p.stdin.close(); p.wait(2)
            except Exception:
                try: p.kill()
                except Exception: pass
    def _fake_ps(self, req):
        items = [{'name': 'File', 'type': 'MenuItem', 'aid': '', 'en': True, 'pw': False, 'rect': [10, 30, 40, 20], 'rid': '42.1', 'pat': ['exp'], 'val': '', 'cls': '', 'depth': 1},
                 {'name': 'Text editor', 'type': 'Document', 'aid': '15', 'en': True, 'pw': False, 'rect': [0, 60, 1280, 640], 'rid': '42.2', 'pat': ['val'], 'val': 'hello', 'cls': 'Edit', 'depth': 1},
                 {'name': 'Save', 'type': 'Button', 'aid': '', 'en': True, 'pw': False, 'rect': [60, 30, 40, 20], 'rid': '42.3', 'pat': ['inv'], 'val': '', 'cls': '', 'depth': 1}]
        if req.get('op') == 'tree': return {'ok': True, 'items': items}
        if req.get('op') in ('focused', 'at'): return {'ok': True, 'el': items[1]}
        if req.get('op') == 'focusedval': return {'ok': True, 'value': 'hello ' + getattr(self, '_fake_typed', '')}
        if req.get('op') == 'invoke': return {'ok': True, 'how': 'invoke', 'el': next((x for x in items if x['rid'] == req.get('rid')), items[0])}
        return {'ok': True}

    # ---- checks made before every step
    def app_ok(self, exe, title=''):
        exe = (exe or '').lower()
        if exe in DENY_EXE: return False, '%s is never controlled by PC help (terminals, browsers, password managers, wallets and system tools are off limits)' % exe
        if title and DENY_TITLE.search(title): return False, 'the window "%s" looks like a sign-in, payment or security window: PC help stays out of those' % title[:60]
        if exe and any(exe == (a.get('exe') or '').lower() for a in self.settings()['apps']): return True, ''
        return False, '%s is not on this PC\'s list of apps the AI may use (add it on the PC help page at the PC)' % (exe or 'that window')
    def grant_stop_check(self):
        """Pause/Break while an approved account is working: no approvals on this PC for an hour (1.3: same as take_stop)"""
        return self.take_stop()
    def grant_ok(self, ctx):
        """an account approval made on Local-Brain's Dell, carried inside its signed command, still valid and allowed here"""
        g = ctx.get('grant') if isinstance(ctx, dict) else None
        if not isinstance(g, dict) or not self.settings().get('grants_ok', True): return False
        try: until = float(g.get('until') or 0)
        except (TypeError, ValueError): return False
        if until <= time.time(): return False
        self.grant_stop_check()
        return time.time() >= self.grant_block
    def guard(self, op, ctx):
        self.take_stop()                                  # 1.3: Pause/Break first, before deciding which mode this step runs in
        mode = self.active()
        if (not mode or (mode == 'away' and not ctx.get('approved'))) and self.grant_ok(ctx): mode = 'granted'
        if not mode:
            if time.time() < self.grant_block: raise RuntimeError('Pause/Break was pressed on %s: PC help stopped there, and account approvals are blocked for %d more minutes.' % (self.pc, (self.grant_block - time.time()) // 60 + 1))
            raise RuntimeError('PC help is off on %s. Someone at that PC has to switch it on (Neuron window > PC help), or the account needs an approval on the Dell.' % self.pc)
        if mode == 'granted' and time.time() < self.grant_pause:
            raise RuntimeError('Paused for %d s more: someone at %s used the mouse.' % (self.grant_pause - time.time(), self.pc))
        s = self.session()
        if float(s.get('paused_until') or 0) > time.time():
            raise RuntimeError('Paused for %d s more: someone at %s used the mouse.' % (float(s['paused_until']) - time.time(), self.pc))
        if mode == 'away' and not ctx.get('approved'):
            raise RuntimeError('Nobody is watching %s, so it only runs tasks from the approved list (PC help tab on Local-Brain).' % self.pc)
        if self.desk.secure_desktop(): raise RuntimeError('a Windows security screen (UAC, lock screen) is up: PC help never touches those')
        if self.last_pos is not None and op in ACT_OPS + OBSERVE_OPS:
            x, y = self.desk.cursor()
            if abs(x - self.last_pos[0]) > 12 or abs(y - self.last_pos[1]) > 12:
                self.last_pos = None
                if mode == 'watch': self.stop('you moved the mouse, so Local-Brain handed control back'); raise RuntimeError('The person at %s moved the mouse: they have control now (PC help switched off).' % self.pc)
                if mode == 'granted': self.grant_pause = time.time() + 600
                else: s['paused_until'] = time.time() + 600; self._save(self.state_f, s)
                self.log('PC help', 'pause', 'someone moved the mouse: paused 10 minutes')
                raise RuntimeError('Someone at %s moved the mouse: PC help paused for 10 minutes.' % self.pc)
        return mode
    def fg_checked(self):
        fg = self.desk.foreground()
        if not fg: raise RuntimeError('no window is in front')
        ok, why = self.app_ok(fg['exe'], fg['title'])
        if not ok: raise RuntimeError(why)
        return fg
    def console_check(self, fg, mode, what):
        """1.3 (audit A31): typing / keys in an app with a terminal inside, while nobody is watching, needs this PC's permission"""
        app = CONSOLE_APPS.get((fg.get('exe') or '').lower())
        if not app or mode == 'watch': return ''
        if not self.consoles_on():
            raise RuntimeError('%s has a terminal / script console inside it, and nobody is watching %s. %s there needs the permission '
                               '"Let the AI use terminals in these apps while I\'m away" (PC help page at that PC).' % (app, self.pc, what))
        return app
    def confirm(self, mode, summary, ctx):
        """risky steps: a Yes/No box on this PC when someone is watching; refused when nobody is"""
        if mode != 'watch':
            raise RuntimeError('"%s" looks like it sends, deletes, installs, buys or closes something. Nobody is watching %s, so it was not done. Do it by hand, or ask while you watch.' % (summary, self.pc))
        self.bar_msg('waiting for your Yes / No')
        ok = self.desk.ask('Local-Brain wants to do this on %s' % self.pc,
                           '%s\n\nAsked by: %s\n\nYes = do it.  No (or no answer in %d s) = skip it.' % (summary, ctx.get('who') or 'Local-Brain', self.settings()['ask_secs']),
                           self.settings()['ask_secs'])
        if not ok: raise RuntimeError('The person at %s said no (or did not answer): "%s" was not done.' % (self.pc, summary))
        return True
    def snap(self, tag, fg=None):
        if not self.settings().get('keep_shots'): return ''
        try:
            fg = fg or self.desk.foreground()
            png, w, h, s = self.desk.capture(fg['rect'], 960)
            f = J(self.shots, '%s-%s.png' % (time.strftime('%Y%m%d-%H%M%S'), tag)); open(f, 'wb').write(png)
            old = sorted(glob.glob(J(self.shots, '*.png')))
            for x in old[:-400]:
                try: os.remove(x)
                except OSError: pass
            return f
        except Exception: return ''

    # ---- the steps
    def do(self, op, args=None, ctx=None):
        a = args if isinstance(args, dict) else {}; ctx = ctx if isinstance(ctx, dict) else {}
        if op not in ALL_OPS: raise RuntimeError('unknown PC help step %s' % op)
        if op == 'status': return self.status()
        if not self.desk: raise RuntimeError(self.err or 'PC help cannot run here')
        with self.lock:
            mode = self.guard(op, ctx); self.busy = True
            try:
                if WIN and (op in ACT_OPS or mode == 'watch'):
                    self.bar_on(self._say(op, a))
                    if op in ACT_OPS and op != 'wait' and not (self.bar and self.bar.poll() is None):     # 1.3 (audit A49b): no bar, no Pause/Break
                        self.bar = None
                        raise RuntimeError('the red "Local-Brain is controlling this PC" bar did not start on %s (antivirus or a PowerShell '
                                           'lock-down?), so PC help does not act there' % self.pc)
                if mode == 'granted':
                    self.grant_last = time.time()
                    if op in ACT_OPS: self.log(str((ctx.get('grant') or {}).get('name') or ctx.get('who') or 'account')[:10], 'approved', '%s (account approval from the Dell)' % op)
                r = getattr(self, 'op_' + op)(a, ctx, mode)
                self.last_op, self.last_at = op, time.time()
                if WIN and op in ACT_OPS: self.last_pos = self.desk.cursor()
                return r
            finally:
                self.busy = False
                if WIN: self.bar_msg('')
    def _say(self, op, a):
        return {'click': 'clicking %s' % (a.get('ref') or '(%s, %s)' % (a.get('x'), a.get('y'))), 'type': 'typing', 'key': 'pressing %s' % a.get('keys', ''),
                'open': 'opening %s' % a.get('app', ''), 'focus': 'switching window', 'scroll': 'scrolling', 'tree': 'reading the window',
                'shot': 'looking at the window', 'windows': 'listing windows', 'find': 'looking for a control', 'wait': 'waiting'}.get(op, op)

    def op_windows(self, a, ctx, mode):
        out, other = [], 0
        for w in self.desk.windows():
            ok, _ = self.app_ok(w['exe'], w['title'])
            if ok: out.append({'window': w['hwnd'], 'title': w['title'][:100], 'app': w['exe'], 'minimised': w.get('min', False)})
            else: other += 1
        fg = self.desk.foreground() or {}
        return {'windows': out, 'other_windows_hidden': other, 'in_front': fg.get('title', '')[:100] if self.app_ok(fg.get('exe'), fg.get('title', ''))[0] else '(an app the AI may not use)',
                'apps_allowed': [x['name'] for x in self.settings()['apps']]}
    def op_tree(self, a, ctx, mode):
        fg = self.fg_checked()
        r = self.ps_call({'op': 'tree', 'hwnd': fg['hwnd'], 'max': max(20, min(250, int(a.get('max') or 150)))})
        if not r.get('ok'): raise RuntimeError(r.get('error') or 'could not read the window')
        self.refs, self.ref_hwnd = {}, fg['hwnd']; lines = []
        for n, it in enumerate(r.get('items') or [], 1):
            ref = 'r%d' % n; self.refs[ref] = it
            if BAD_FIELD.search(it.get('name') or '') or it.get('pw'): it['val'] = ''
            bits = ['%s %s "%s"' % (ref, it.get('type', ''), it.get('name', ''))]
            if it.get('val'): bits.append('value="%s"' % it['val'])
            if not it.get('en', True): bits.append('(disabled)')
            if it.get('pw'): bits.append('(password field: never typed into)')
            if it.get('pat'): bits.append('[%s]' % ','.join({'inv': 'press', 'val': 'text', 'tog': 'toggle', 'exp': 'expand', 'sel': 'select'}.get(p, p) for p in it['pat']))
            lines.append('  ' * max(0, int(it.get('depth') or 1) - 1) + ' '.join(bits))
        note = '' if lines else 'This app shows no readable controls (Blender, Unity\'s scene view, games and canvas apps draw their own). Use a screenshot (look) instead, or keyboard shortcuts.'
        return {'window': fg['title'][:100], 'app': fg['exe'], 'controls': len(lines), 'tree': '\n'.join(lines)[:11000], 'note': note}
    def op_find(self, a, ctx, mode):
        if not self.refs or self.ref_hwnd != (self.desk.foreground() or {}).get('hwnd'): self.op_tree({}, ctx, mode)
        q = str(a.get('text') or '').strip().lower()
        if not q: raise RuntimeError('say what to look for')
        hits = ['%s %s "%s"' % (k, v.get('type'), v.get('name')) for k, v in self.refs.items() if q in (v.get('name') or '').lower() or q in (v.get('aid') or '').lower()]
        return {'matches': hits[:40], 'note': '' if hits else 'nothing with those words; read the window again or use a screenshot'}
    def op_shot(self, a, ctx, mode):
        fg = self.fg_checked()
        png, w, h, s = self.desk.capture(fg['rect'], max(320, min(1600, int(a.get('max_w') or 1280))))
        self.geo = (fg['rect'][0], fg['rect'][1], s, fg['hwnd'])
        return {'png': png, 'w': w, 'h': h, 'window': fg['title'][:100], 'app': fg['exe'],
                'note': 'x, y for a click are pixels in this picture (0,0 = its top-left corner)'}
    def _target(self, a):
        """-> (screen x, screen y, element info or None)"""
        ref = str(a.get('ref') or '').strip()
        if ref:
            it = self.refs.get(ref)
            fg = self.desk.foreground() or {}
            if not it or self.ref_hwnd != fg.get('hwnd'): raise RuntimeError('%s is not from the window in front now: read the window again (tree)' % ref)
            x, y, w, h = it['rect']
            if w <= 0 or h <= 0: raise RuntimeError('%s has no place on the screen' % ref)
            return x + w // 2, y + h // 2, it
        if a.get('x') is None or a.get('y') is None: raise RuntimeError('give ref (from tree) or x and y (pixels in the last screenshot)')
        if not self.geo: raise RuntimeError('take a screenshot first: x and y are pixels in it')
        ox, oy, s, hw = self.geo
        if (self.desk.foreground() or {}).get('hwnd') != hw: raise RuntimeError('a different window is in front since the screenshot: take a new one')
        sx, sy = ox + float(a['x']) / s, oy + float(a['y']) / s
        it = None
        if WIN:
            try:
                r = self.ps_call({'op': 'at', 'x': sx, 'y': sy}, 15)
                if r.get('ok'): it = r.get('el')
            except Exception: pass
        return sx, sy, it
    def op_click(self, a, ctx, mode):
        fg = self.fg_checked()
        x, y, it = self._target(a)
        rx, ry, rw, rh = fg['rect']
        if not (rx <= x < rx + rw and ry <= y < ry + rh): raise RuntimeError('that point is outside the window in front')
        name = (it or {}).get('name') or ''
        summary = 'Click "%s" in %s' % (name or '(%d, %d)' % (x, y), fg['title'][:60])
        if a.get('risky') or RISKY_WORDS.search(name) or RISKY_WORDS.search(str(a.get('why') or '')): self.confirm(mode, summary, ctx)
        before = self.snap('before-click', fg)
        how = 'mouse'
        if it and a.get('ref') and 'inv' in (it.get('pat') or []) and (a.get('button') or 'left') == 'left' and not a.get('double'):
            r = self.ps_call({'op': 'invoke', 'hwnd': fg['hwnd'], 'rid': it['rid']}, 20)
            if r.get('ok'): how = 'pressed (UI Automation)'
        if how == 'mouse': self.desk.click(x, y, a.get('button') or 'left', bool(a.get('double')))
        time.sleep(0.4); after = self.snap('after-click')
        self.log(ctx.get('who') or 'hub', 'click', '%s via %s' % (summary, how)); self.refs = {}
        return {'ok': True, 'clicked': name or [int(x), int(y)], 'how': how, 'note': 'the window may have changed: read it again before the next click', 'shots': [before, after]}
    def op_type(self, a, ctx, mode):
        fg = self.fg_checked()
        text = str(a.get('text') or '')
        if not text: raise RuntimeError('nothing to type')
        if len(text) > 4000: raise RuntimeError('more than 4000 characters: type it in parts, or write a file instead')
        foc = None
        try:
            r = self.ps_call({'op': 'focused'}, 15)
            if r.get('ok'): foc = r.get('el')
        except Exception: pass
        if foc and (foc.get('pw') or BAD_FIELD.search(foc.get('name') or '') or BAD_FIELD.search(foc.get('aid') or '')):
            raise RuntimeError('the field with the cursor is a password / PIN / card field: PC help never types into those')
        enter = bool(a.get('enter'))
        console = self.console_check(fg, mode, 'Typing')
        summary = 'Type %d characters%s into %s' % (len(text), ' and press Enter' if enter else '', fg['title'][:60])
        if enter and (CHAT_TITLE.search(fg['title']) or RISKY_WORDS.search((foc or {}).get('name') or '')): self.confirm(mode, summary + ' (this may send it)', ctx)
        before = self.snap('before-type', fg)
        if not WIN: self._fake_typed = text
        self.desk.text(text)
        if enter: time.sleep(0.05); self.desk.combo([0x0D])
        time.sleep(0.4); after = self.snap('after-type')
        check = self.type_check(text)
        self.log(ctx.get('who') or 'hub', 'type', summary + ' - ' + check)
        if console:                                       # 1.3: what the AI typed into an app with a terminal, word for word, while nobody watched
            self.log(ctx.get('who') or 'hub', 'typed', '[%s, %s] %s%s' % (console, mode, text[:1500].replace('\r', ' ').replace('\n', ' | '), ' [Enter]' if enter else ''))
        self.refs = {}
        return {'ok': True, 'typed': len(text), 'into': (foc or {}).get('name') or fg['title'][:60], 'check': check, 'shots': [before, after]}
    def type_check(self, text):
        """reads back the field and says whether the typed text is really in it (the model must not claim success blindly)"""
        try: r = self.ps_call({'op': 'focusedval'}, 15)
        except Exception: r = {}
        if not r.get('ok'): return 'could not read the field back (this app does not expose its text): look at it to check'
        norm = lambda x: re.sub(r'\s+', ' ', str(x or '')).strip()
        want, got = norm(text), norm(r.get('value'))
        if not want or want in got: return 'checked: the text is in the field exactly as typed'
        probe = want[:40]
        if probe and probe in got: return 'WARNING: only the start of the text arrived correctly; the field shows: "%s"' % got[-200:]
        return 'WARNING: the field does not contain what was typed (characters were lost or repeated). The field shows: "%s"' % got[-200:]
    def op_key(self, a, ctx, mode):
        fg = self.fg_checked()
        keys = norm_keys(a.get('keys'))
        if not keys: raise RuntimeError('say which keys, e.g. ctrl+s, enter, f5, alt+f')
        if keys_denied(keys): raise RuntimeError('%s is never pressed by PC help (Windows key shortcuts, Ctrl+Alt+Del and Task Manager are off limits)' % keys)
        console = self.console_check(fg, mode, 'Pressing keys')
        if console: self.log(ctx.get('who') or 'hub', 'typed', '[%s, %s] keys %s' % (console, mode, keys))
        vks = [self.desk.vk_of(k) for k in keys.split('+') if k]
        if len(vks) > 4: raise RuntimeError('at most 4 keys at once')
        summary = 'Press %s in %s' % (keys, fg['title'][:60])
        if keys in RISKY_KEYS or a.get('risky'): self.confirm(mode, summary, ctx)
        before = self.snap('before-key', fg)
        n = max(1, min(20, int(a.get('times') or 1)))
        for _ in range(n): self.desk.combo(vks); time.sleep(0.08)
        time.sleep(0.3); after = self.snap('after-key')
        self.log(ctx.get('who') or 'hub', 'key', summary + (' x%d' % n if n > 1 else '')); self.refs = {}
        return {'ok': True, 'pressed': keys, 'times': n, 'shots': [before, after]}
    def op_scroll(self, a, ctx, mode):
        fg = self.fg_checked()
        if a.get('ref') or (a.get('x') is not None and a.get('y') is not None): x, y, _ = self._target(a)
        else: x, y = fg['rect'][0] + fg['rect'][2] // 2, fg['rect'][1] + fg['rect'][3] // 2
        n = max(-30, min(30, int(a.get('amount') or 3)))
        self.desk.scroll(x, y, n); time.sleep(0.25); self.refs = {}
        self.log(ctx.get('who') or 'hub', 'scroll', '%+d in %s' % (n, fg['title'][:60]))
        return {'ok': True, 'scrolled': n}
    def op_focus(self, a, ctx, mode):
        want = str(a.get('window') or '').strip()
        if not want: raise RuntimeError('give the window number or a few words of its title (from windows)')
        cands = []
        for w in self.desk.windows():
            if not self.app_ok(w['exe'], w['title'])[0]: continue
            if want == str(w['hwnd']) or want.lower() in w['title'].lower(): cands.append(w)
        if not cands: raise RuntimeError('no allowed window matches "%s" (list them with windows)' % want)
        w = cands[0]; ok = self.desk.focus(w['hwnd']); self.refs = {}
        self.log(ctx.get('who') or 'hub', 'focus', w['title'][:80])
        return {'ok': ok, 'window': w['title'][:100], 'note': '' if ok else 'Windows did not let it come to the front; ask the person at the PC to click it once'}
    def app_path(self, app):
        for x in self.settings()['apps']:
            if app.lower() in ((x.get('name') or '').lower(), (x.get('exe') or '').lower()):
                if x.get('path') and os.path.isfile(x['path']): return x, x['path']
                exe = (x.get('exe') or '').lower(); pf = os.environ.get('ProgramFiles', r'C:\Program Files'); la = os.environ.get('LOCALAPPDATA', '')
                cands = {'blender.exe': glob.glob(J(pf, 'Blender Foundation', '*', 'blender.exe')),
                         'unity hub.exe': [J(pf, 'Unity Hub', 'Unity Hub.exe')],
                         'unity.exe': glob.glob(J(pf, 'Unity', 'Hub', 'Editor', '*', 'Editor', 'Unity.exe')),
                         'fusion360.exe': glob.glob(J(la, 'Autodesk', 'webdeploy', 'production', '*', 'Fusion360.exe')),
                         'code.exe': [J(la, 'Programs', 'Microsoft VS Code', 'Code.exe'), J(pf, 'Microsoft VS Code', 'Code.exe')],
                         'notepad.exe': [J(os.environ.get('WINDIR', r'C:\Windows'), 'System32', 'notepad.exe')]}.get(exe, [])
                cands = sorted([c for c in cands if os.path.isfile(c)], key=lambda c: os.path.getmtime(c))
                if cands: return x, cands[-1]
                raise RuntimeError('%s is on the list but was not found on %s (set its path on the PC help page)' % (x.get('name'), self.pc))
        raise RuntimeError('%s is not on this PC\'s app list: %s' % (app, ', '.join(x['name'] for x in self.settings()['apps'])))
    def op_open(self, a, ctx, mode):
        app = str(a.get('app') or '').strip()
        if not app: raise RuntimeError('say which app to open')
        x, path = self.app_path(app)
        if os.path.basename(path).lower() in DENY_EXE: raise RuntimeError('that program is off limits')
        args = [path]; f = str(a.get('file') or '').strip().strip('"')
        if f:
            if not os.path.isfile(f): raise RuntimeError('no such file on %s: %s' % (self.pc, f))
            real = os.path.realpath(f)                       # 1.3 (audit A39): the same never-open list for the name as typed and the real path,
            if NEVER_OPEN.search(f) or NEVER_OPEN.search(real): raise RuntimeError('that file is on the never-open list')
            if self.may_read is not None:                    # and this PC's own file-access rules (Neuron 2.7 read places / the hub's list)
                try: allowed = bool(self.may_read(real))
                except Exception: allowed = False
                if not allowed: raise RuntimeError('that file is outside the places the AI may read on %s (file access settings)' % self.pc)
            args.append(f)
        subprocess.Popen(args, cwd=os.path.dirname(path), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        self.log(ctx.get('who') or 'hub', 'open', '%s %s' % (x.get('name'), f)); self.refs = {}
        time.sleep(float(min(20, max(1, int(a.get('wait') or 4)))))
        fg = self.desk.foreground() or {}
        return {'ok': True, 'opened': x.get('name'), 'file': f, 'in_front_now': fg.get('title', '')[:100] if self.app_ok(fg.get('exe'), fg.get('title', ''))[0] else '(another app)',
                'note': 'big apps (Unity, Fusion) take a while to start: wait, then list the windows'}
    def op_wait(self, a, ctx, mode):
        s = max(1, min(60, int(a.get('seconds') or 3)))
        t0 = time.time()
        while time.time() - t0 < s:
            time.sleep(0.5)
            if not self.active(): raise RuntimeError('PC help was switched off while waiting')
        return {'ok': True, 'waited': s}

    # ---- the PC help page at this PC
    def add_app(self, exe='', name='', path=''):
        exe = os.path.basename(exe or path or '').strip().lower()
        if not exe.endswith('.exe'): raise RuntimeError('pick a program (.exe)')
        if exe in DENY_EXE: raise RuntimeError('%s can never be added (terminals, browsers, password managers, wallets and system tools stay off limits)' % exe)
        s = self.settings()
        if any(exe == (x.get('exe') or '').lower() for x in s['apps']): raise RuntimeError('already on the list')
        s['apps'].append({'name': (name or os.path.splitext(exe)[0]).strip()[:40], 'exe': exe, 'path': path if path and os.path.isfile(path) else ''})
        self.save_settings(s); self.log('this PC', 'apps', 'added %s' % exe)
        return {'message': '%s added.' % exe}
    def remove_app(self, exe):
        s = self.settings(); exe = str(exe or '').lower()
        s['apps'] = [x for x in s['apps'] if (x.get('exe') or '').lower() != exe]; self.save_settings(s); self.log('this PC', 'apps', 'removed %s' % exe)
        return {'message': '%s removed.' % exe}
    def running_apps(self):
        """programs with a window right now (names only), for "add a program" """
        seen = {}
        for w in (self.desk.windows() if self.desk else []):
            if w['exe'] and w['exe'] not in DENY_EXE and w['exe'] not in seen: seen[w['exe']] = w.get('path', '')
        have = {(x.get('exe') or '').lower() for x in self.settings()['apps']}
        return [{'exe': k, 'path': v} for k, v in sorted(seen.items()) if k not in have]
    def page(self, b, who='this PC'):
        act = (b or {}).get('action')
        if act == 'start': return self.start(b.get('mode'), b.get('minutes'), who)
        if act == 'stop': return self.stop('switched off at the PC', who)
        if act == 'add_app': return self.add_app(b.get('exe'), b.get('name'), b.get('path'))
        if act == 'remove_app': return self.remove_app(b.get('exe'))
        if act == 'grants_ok':                       # 1.2: this PC takes (or refuses) account approvals from the Dell
            s = self.settings(); s['grants_ok'] = bool(b.get('on')); self.save_settings(s)
            self.log(who, 'setting', 'account approvals %s on this PC' % ('allowed' if s['grants_ok'] else 'refused'))
            return {'message': 'Account approvals from the Dell are %s on this PC.' % ('allowed' if s['grants_ok'] else 'refused')}
        if act == 'consoles':                        # 1.3: "Let the AI use terminals in these apps while I'm away"
            return self.consoles_set(bool(b.get('on')), b.get('days') or 1, who)
        if act == 'keep_shots':
            s = self.settings(); s['keep_shots'] = bool(b.get('on')); self.save_settings(s); return {'message': 'Pictures of each step: %s.' % ('kept' if s['keep_shots'] else 'not kept')}
        raise RuntimeError('unknown action')

    def selfcheck(self):
        """what works on this PC, without looking at anybody's screen content"""
        out = {'version': VERSION, 'windows_api': bool(self.desk), 'error': self.err}
        if not self.desk: return out
        try: fg = self.desk.foreground() or {}; out['foreground_app'] = fg.get('exe', ''); out['secure_desktop'] = self.desk.secure_desktop()
        except Exception as e: out['foreground_error'] = str(e)[:200]
        try:
            t0 = time.time(); png, w, h, s = self.desk.capture([0, 0, 640, 360], 320); out['capture'] = '%dx%d PNG, %d bytes, %.2f s' % (w, h, len(png), time.time() - t0)
        except Exception as e: out['capture_error'] = str(e)[:200]
        try:
            t0 = time.time(); r = self.ps_call({'op': 'ping'}, 40); out['uia'] = 'PowerShell %s, %.1f s to start' % (r.get('ps'), time.time() - t0)
            t0 = time.time(); r = self.ps_call({'op': 'focused'}, 20); out['uia_focused'] = '%s (%.2f s)' % ((r.get('el') or {}).get('type') if r.get('ok') else r.get('error'), time.time() - t0)
        except Exception as e: out['uia_error'] = str(e)[:200]
        finally:
            if not self.active(): self.ps_stop()
        try: out['cursor'] = list(self.desk.cursor())
        except Exception as e: out['cursor_error'] = str(e)[:200]
        out['windows_listed'] = len(self.desk.windows())
        return out
