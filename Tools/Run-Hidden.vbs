' Run-Hidden.vbs - Dec 4. Runs a .bat / program with NO window (for scheduled tasks that would pop up a cmd window every few minutes).
'   wscript.exe "C:\LocalAI\Tools\Run-Hidden.vbs" "C:\path\to\thing.bat" [args...]     - waits for it and passes its exit code on.
Set a = WScript.Arguments
If a.Count = 0 Then WScript.Quit 1
cmd = """" & a(0) & """"
For i = 1 To a.Count - 1 : cmd = cmd & " """ & a(i) & """" : Next
Set sh = CreateObject("WScript.Shell")
WScript.Quit sh.Run("cmd.exe /c """ & cmd & """", 0, True)