@Echo off
chcp 1251
cls & color 0B

cd /d "%~dp0

cd Sorting_Rank
del /F /Q sorting_log.txt
cd ..
cd ..
cd Logs
del /F /Q duty_log.csv
del /F /Q others_log.csv
del /F /Q di_log.csv
cd ..
RD /s /q Повышение
mkdir Повышение

exit