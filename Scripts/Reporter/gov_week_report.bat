@Echo off
chcp 1251
cls & color 0B

cd /d "%~dp0

python gov_week_report.py

pause
exit