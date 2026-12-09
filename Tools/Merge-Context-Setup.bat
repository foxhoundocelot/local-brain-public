@echo off
rem Merges branch claude/context-setup (CLAUDE.md, AGENTS.md, .claude\skills) into the live checkout. Safe to run again.
cd /d C:\LocalAI
rem An old AGENTS.md that git doesn't track yet blocks the merge: move it to Old\ (only then).
git ls-files --error-unmatch AGENTS.md >nul 2>&1
if errorlevel 1 if exist AGENTS.md (
  if not exist Old mkdir Old
  move /y AGENTS.md Old\AGENTS-before-context-setup.md
)
git merge --ff-only claude/context-setup
if errorlevel 1 (
  echo.
  echo Merge did not finish. Nothing was pushed.
) else (
  echo.
  echo Done. New Claude Code sessions in C:\LocalAI load CLAUDE.md and the skills.
)
pause
