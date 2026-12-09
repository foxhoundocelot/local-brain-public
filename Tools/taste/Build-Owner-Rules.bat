@echo off
rem Build-Owner-Rules.bat - Local-Brain reads your own feedback in past chats (Claude and Gemini history) and writes
rem down how you want things done: Library\Taste\owner-rules.md. Local models only (your chats never leave the house).
rem First run reads the last 30 days and can take an hour on the local chat AI; later runs only read new chats.
rem Wrong rule? Put its words in Library\Taste\not-rules.txt and it is never kept again.
python "%~dp0build_taste.py" --days 30
if exist "%~dp0..\..\Library\Taste\owner-rules.md" start "" notepad "%~dp0..\..\Library\Taste\owner-rules.md"
pause
