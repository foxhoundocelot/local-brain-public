@echo off
rem Signs OpenAI Codex (in D:\Tools\agents) in on this PC, once. The Board Room seat @gpt uses it (your ChatGPT plan).
rem A browser page opens: sign in with your ChatGPT account. The window says when it is done.
set C=D:\Tools\agents\node_modules\.bin\codex.cmd
if not exist "%C%" (
  echo  Codex is not installed in D:\Tools\agents.
  pause & exit /b 1
)
echo.
echo  A browser page opens: sign in with your ChatGPT account.
echo.
call "%C%" login
echo.
call "%C%" login status
pause
