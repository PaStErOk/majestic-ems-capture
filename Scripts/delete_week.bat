@Echo off
chcp 1251
cls & color 0B

cd /d "%~dp0

cd Sorting
del /F /Q sorting_log.txt
cd ..
cd ..
cd Logs
del /F /Q duty_log_week.csv
del /F /Q others_log_week.csv
del /F /Q instructor_log_week.csv
del /F /Q di_log_week.csv
cd ..
RD /s /q Недельник
mkdir Недельник

exit