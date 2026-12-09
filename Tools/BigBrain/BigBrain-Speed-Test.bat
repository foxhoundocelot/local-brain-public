@echo off
rem Thoth speed test: does speculative decoding make gpt-oss-120b faster? (see spec_test.py)
rem Takes 30-60 minutes and holds the P40. Thoth must be stopped first. Results: Logs\bigbrain-spec-test-*.txt in the Local-Brain folder
rem Add --quick for a shorter test (today vs ngram-mod only).
python "%~dp0spec_test.py" %*
pause
